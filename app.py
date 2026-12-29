"""Inky Frame: web controller for an Inky Impression 7.3" photo frame."""

import io
import json
import math
import os
import re
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

import imaging
from frame import PHOTO_EXTENSIONS, Frame
from widgets import get_widget

VERSION = os.environ.get('INKY_VERSION') or 'dev'
LOOK_LIMITS = {'brightness': (50, 150), 'contrast': (50, 200), 'saturation': (0, 200)}
WEEK = 7 * 24 * 3600

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 40 * 1024 * 1024

frame = Frame(Path(os.environ.get('DATA_DIR', '/app/data')))
if os.environ.get('INKY_NO_THREAD') != '1':
    frame.start()


class BadRequest(Exception):
    pass


class NotFound(Exception):
    pass


@app.errorhandler(BadRequest)
def bad_request(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(NotFound)
def not_found(e):
    return jsonify(error='That photo is no longer on the frame'), 404


@app.errorhandler(413)
def too_large(e):
    return jsonify(error='That photo is over 40 MB'), 413


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadRequest('Expected a JSON object')
    return data


def existing(name):
    if not frame.has(name):
        raise NotFound()
    return name


def parse_edit(data):
    """Validate the editor's output: orientation, crop box and look."""
    if not isinstance(data, dict):
        raise BadRequest('Expected edit details')
    orientation = data.get('orientation', 'portrait')
    if orientation not in ('portrait', 'landscape'):
        raise BadRequest("orientation must be 'portrait' or 'landscape'")
    try:
        crop = data.get('crop')
        if crop is not None:
            crop = {k: float(crop[k]) for k in ('x', 'y', 'width', 'height')}
            if not all(map(math.isfinite, crop.values())) or min(crop['width'], crop['height']) < 1:
                raise ValueError
        look = {k: max(lo, min(hi, int((data.get('look') or {}).get(k, 100))))
                for k, (lo, hi) in LOOK_LIMITS.items()}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise BadRequest('The crop or adjustments are not valid')
    return {'orientation': orientation, 'crop': crop, 'look': look}


def status():
    return jsonify({**frame.status(), 'version': VERSION})


@app.get('/')
def index():
    return render_template('index.html', version=VERSION)


@app.get('/api/status')
def api_status():
    return status()


@app.get('/api/health')
def api_health():
    return jsonify(ok=True, version=VERSION)


@app.post('/api/config')
def api_config():
    data, changes = json_body(), {}
    for key in ('cycle_enabled', 'shuffle'):
        if key in data:
            changes[key] = bool(data[key])
    if 'cycle_interval' in data:
        try:
            changes['cycle_interval'] = max(60, min(WEEK, int(data['cycle_interval'])))
        except (TypeError, ValueError, OverflowError):
            raise BadRequest('cycle_interval must be a number of seconds')
    if 'quiet_hours' in data:
        quiet = data['quiet_hours']
        if not isinstance(quiet, dict) or not all(
                re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', str(quiet.get(k))) for k in ('start', 'end')):
            raise BadRequest('Quiet hours need a start and end time')
        changes['quiet_hours'] = {'enabled': bool(quiet.get('enabled')),
                                  'start': quiet['start'], 'end': quiet['end']}
    if 'photo_order' in data:
        if not isinstance(data['photo_order'], list):
            raise BadRequest('photo_order must be a list of photo names')
        changes['photo_order'] = [n for n in data['photo_order'] if isinstance(n, str) and frame.has(n)]
    frame.update(**changes)
    return status()


@app.post('/api/widgets/<widget_type>')
def api_widget(widget_type):
    widget_class = get_widget(widget_type)
    if not widget_class:
        return jsonify(error=f'Unknown widget: {widget_type}'), 404
    try:
        config = widget_class.normalize_config(json_body())
    except ValueError as e:
        raise BadRequest(str(e))
    with frame.lock:
        frame.update(widgets={**frame.config()['widgets'], widget_type: config})
    return status()


@app.post('/api/photos')
def api_add_photo():
    """Multipart: `file`, plus optional `edit` JSON from the crop editor."""
    file = request.files.get('file')
    if not file or not file.filename:
        raise BadRequest('No photo was sent')
    stem, ext = os.path.splitext(file.filename)
    ext = ext.lower()
    if ext not in PHOTO_EXTENSIONS:
        raise BadRequest('Use a JPG, PNG, WebP, GIF or BMP photo')
    try:
        edit = parse_edit(json.loads(request.form.get('edit') or '{}'))
    except json.JSONDecodeError:
        raise BadRequest('The edit details are not valid')
    data = file.read()
    if not imaging.is_valid_image(data):
        raise BadRequest('That file is not a photo the frame can read')
    try:
        name = frame.add(secure_filename(stem)[:80] or 'photo', ext, data, edit)
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise BadRequest(f'Could not process that photo: {e}')
    return jsonify(name=name), 201


@app.get('/api/photos/<name>/edit')
def api_get_edit(name):
    existing(name)
    original = frame.original(name)
    return jsonify(has_original=original is not None, edit=frame.edit_of(name) if original else None)


@app.post('/api/photos/<name>/edit')
def api_edit_photo(name):
    existing(name)
    edit = parse_edit(json_body())
    try:
        frame.edit(name, edit)
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise BadRequest(f'Could not process that photo: {e}')
    return status()


@app.get('/api/photos/<name>/source')
def api_photo_source(name):
    """What the editor opens: the original, or the cropped copy if that is all we have."""
    return send_file((frame.original(existing(name)) or frame.photos_dir / name).resolve())


@app.delete('/api/photos/<name>')
def api_delete_photo(name):
    with frame.lock:
        frame.delete(existing(name))
    return status()


@app.post('/api/photos/<name>/show')
def api_show(name):
    frame.show(existing(name))
    return status(), 202


@app.post('/api/photos/<name>/play-next')
def api_play_next(name):
    frame.update(up_next=existing(name))
    return status()


@app.post('/api/step/<direction>')
def api_step(direction):
    if direction not in ('next', 'previous'):
        raise BadRequest('Step next or previous')
    if not frame.step(direction):
        raise BadRequest('There is no other photo to show')
    return status(), 202


@app.get('/photos/<name>')
def photo(name):
    return send_from_directory(frame.photos_dir.resolve(), name)


@app.get('/photos/<name>/on-frame')
def photo_on_frame(name):
    """The photo with widgets, as it looks on the wall."""
    try:
        img = imaging.compose(frame.photos_dir / existing(name), frame.config()['widgets'])
    except (UnidentifiedImageError, OSError):
        raise BadRequest('That photo cannot be read')
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=90)
    out.seek(0)
    return send_file(out, mimetype='image/jpeg')


@app.get('/thumbs/<name>')
def thumb(name):
    try:
        path = frame.thumb(existing(name))
    except (UnidentifiedImageError, OSError):
        raise BadRequest('That photo cannot be read')
    # URLs carry the photo's version, so a changed photo gets a new URL
    return send_file(path.resolve(), max_age=WEEK)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
