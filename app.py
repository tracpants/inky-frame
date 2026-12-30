"""Inky Frame: web controller for an Inky Impression 7.3" photo frame."""

import base64
import io
import json
import math
import os
import random
import re
import secrets
import threading
import time
from datetime import timedelta
from pathlib import Path

from flask import (Flask, jsonify, redirect, render_template, request, send_file,
                   send_from_directory, session)
from PIL import Image, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

import cards
import eink
import frames
import imaging
from frame import PARTY, PHOTO_EXTENSIONS, Frame
from party import PartyFull
from widgets import get_widget

VERSION = os.environ.get('INKY_VERSION') or 'dev'
LOOK_LIMITS = {'brightness': (50, 150), 'contrast': (50, 200), 'saturation': (0, 200)}
WEEK = 7 * 24 * 3600

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 40 * 1024 * 1024

frame = Frame(Path(os.environ.get('DATA_DIR', '/app/data')))


def secret_key():
    path = frame.config_file.with_name('secret_key')
    if not path.exists():
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(32))
    return path.read_text()


app.secret_key = secret_key()
app.config.update(SESSION_COOKIE_SAMESITE='Lax', PERMANENT_SESSION_LIFETIME=timedelta(days=365))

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


# ---- host PIN ----
# Without a PIN the app is open to everyone on the network. With one, only the
# guest page is.

GUEST_ENDPOINTS = {'static', 'api_health', 'login', 'party_page', 'party_status',
                   'party_add', 'party_remove', 'party_card'}
MAX_PIN_TRIES, PIN_LOCK_SECONDS = 5, 60
pin_failures = []
pin_lock = threading.Lock()


def sign_in(pin_hash):
    session.permanent = True
    session['host'] = pin_hash[-16:]      # changing the PIN signs everyone else out


@app.before_request
def require_host():
    if request.endpoint in GUEST_ENDPOINTS:
        return None
    pin_hash = frame.config()['pin_hash']
    if not pin_hash or session.get('host') == pin_hash[-16:]:
        return None
    if request.endpoint == 'index':
        return redirect('/login')
    return jsonify(error='Enter the host PIN first'), 401


@app.route('/login', methods=['GET', 'POST'])
def login():
    config, error = frame.config(), None
    if not config['pin_hash']:
        return redirect('/')
    if request.method == 'POST':
        with pin_lock:
            now = time.monotonic()
            pin_failures[:] = [t for t in pin_failures if now - t < PIN_LOCK_SECONDS]
            if len(pin_failures) >= MAX_PIN_TRIES:
                error = 'Too many tries. Wait a minute, then try again.'
            elif check_password_hash(config['pin_hash'], request.form.get('pin', '')):
                pin_failures.clear()
                sign_in(config['pin_hash'])
                return redirect('/')
            else:
                pin_failures.append(now)
                error = "That PIN isn't right"
    return render_template('login.html', error=error, party=config['party']['enabled'],
                           version=VERSION), 401 if error else 200


@app.post('/api/pin')
def api_pin():
    """Set, change or (with an empty PIN) remove the host PIN."""
    pin = json_body().get('pin')
    if pin == '':
        if frame.config()['party']['enabled']:
            raise BadRequest('Turn party mode off before removing the PIN')
        frame.update(pin_hash=None)
    elif isinstance(pin, str) and re.fullmatch(r'[0-9]{4,12}', pin):
        pin_hash = generate_password_hash(pin)
        frame.update(pin_hash=pin_hash)
        sign_in(pin_hash)
    else:
        raise BadRequest('Use a PIN of 4 to 12 digits')
    return status()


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
    if 'party' in data:
        party = data['party']
        minutes = party.get('minutes') if isinstance(party, dict) else None
        if type(minutes) is not int or not 1 <= minutes <= 60:
            raise BadRequest('Party photos stay up for 1 to 60 minutes')
        if party.get('enabled') and not frame.config()['pin_hash']:
            raise BadRequest('Set a host PIN first, so guests can only add photos')
        changes['party'] = {'enabled': bool(party.get('enabled')), 'minutes': minutes}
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


def uploaded_photo():
    """(name stem, extension, bytes) of the posted `file`, checked."""
    file = request.files.get('file')
    if not file or not file.filename:
        raise BadRequest('No photo was sent')
    stem, ext = os.path.splitext(file.filename)
    if ext.lower() not in PHOTO_EXTENSIONS:
        raise BadRequest('Use a JPG, PNG, WebP, GIF or BMP photo')
    data = file.read()
    if not imaging.is_valid_image(data):
        raise BadRequest('That file is not a photo the frame can read')
    return stem, ext.lower(), data


@app.post('/api/photos')
def api_add_photo():
    """Multipart: `file`, plus optional `edit` JSON from the crop editor."""
    stem, ext, data = uploaded_photo()
    try:
        edit = parse_edit(json.loads(request.form.get('edit') or '{}'))
    except json.JSONDecodeError:
        raise BadRequest('The edit details are not valid')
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


def check_result(img, look=None, crop_width=None):
    result, preview = eink.check(img, look, crop_width)
    out = io.BytesIO()
    preview.save(out, 'PNG')
    return jsonify(**result, preview='data:image/png;base64,' + base64.b64encode(out.getvalue()).decode())


@app.post('/api/check')
def api_check():
    """Will this crop suit the panel? `file` is the crop before its look is applied."""
    _, _, data = uploaded_photo()
    try:
        details = json.loads(request.form.get('edit') or '{}')
        edit = parse_edit(details)
        crop_width = float(details.get('crop_width') or 0)
    except (json.JSONDecodeError, TypeError, ValueError):
        raise BadRequest('The edit details are not valid')
    with Image.open(io.BytesIO(data)) as img:
        if img.width * img.height > 4_000_000:
            raise BadRequest('Send the cropped photo at panel size')
        img = img.convert('RGB').resize(imaging.canvas_size(edit['orientation']))
    return check_result(img, edit['look'], crop_width)


@app.get('/api/photos/<name>/check')
def api_check_photo(name):
    try:
        with Image.open(frame.photos_dir / existing(name)) as img:
            return check_result(img)
    except (UnidentifiedImageError, OSError):
        raise BadRequest('That photo cannot be read')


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


# ---- party: host ----

def party_item(item_id):
    item = frame.album.items.get(item_id)
    if not item:
        raise NotFound()
    return item


@app.post('/api/party/<item_id>/show')
def api_party_show(item_id):
    if not frame.config()['party']['enabled']:
        raise BadRequest('Turn party mode on to show party photos')
    frame.show(PARTY + party_item(item_id)['id'])
    return status(), 202


@app.delete('/api/party/<item_id>')
def api_party_delete(item_id):
    frame.album.remove(party_item(item_id)['id'])
    return status()


@app.get('/api/party/<item_id>/thumb')
def api_party_thumb(item_id):
    return send_file(frame.album.thumb(party_item(item_id)['id']).resolve(), max_age=WEEK)


# ---- party: guests ----

def guest_id():
    guest = request.headers.get('X-Guest', '')
    if not re.fullmatch(r'[0-9a-f]{32}', guest):
        raise BadRequest('Reload the page and try again')
    return guest


def guest_view(guest):
    config, mine = frame.config(), []
    for item in sorted(frame.album.waiting() + frame.album.shown(), key=lambda i: -i['added']):
        if item['guest'] != guest:
            continue
        view = {'id': item['id'], 'state': 'shown', 'v': item.get('label') or ''}
        if frame.drawing == PARTY + item['id']:
            view['state'] = 'drawing'
        elif config['party_current'] == item['id']:
            view['state'] = 'on'
        elif not item['shown']:
            view['state'] = 'waiting'
            view['ahead'], view['seconds'] = frame.party_wait(item['id'])
        mine.append(view)
    return {'open': config['party']['enabled'], 'mine': mine}


@app.get('/party')
def party_page():
    label = frames.label(time.time())
    return render_template('party.html', open=frame.config()['party']['enabled'], version=VERSION,
                           frames=frames.FRAMES if label else {}, label=label)


@app.get('/party/status')
def party_status():
    return jsonify(guest_view(guest_id()))


@app.post('/party/photos')
def party_add():
    guest = guest_id()
    if not frame.config()['party']['enabled']:
        return jsonify(error='The party has finished, so the frame is not taking photos'), 403
    name = cards.clean_text(request.form.get('name'), 24)
    note = cards.clean_text(request.form.get('note'), 80)
    bad = cards.unprintable(name + note)
    if bad:
        raise BadRequest(f"The frame can't write {' '.join(bad[:5])} Try it without.")
    choice = request.form.get('frame') or None
    if choice and choice not in frames.FRAMES:
        raise BadRequest('Choose one of the frames')
    choice = choice or random.choice(list(frames.FRAMES))
    _, ext, data = uploaded_photo()
    try:
        frame.album.add(data, ext, name, note, guest, choice)
    except PartyFull as e:
        raise BadRequest(str(e))
    except (OSError, ValueError, Image.DecompressionBombError):
        raise BadRequest('The frame could not read that photo. Try another one.')
    frame.update()          # wakes the frame if it is free
    return jsonify(guest_view(guest)), 201


@app.delete('/party/photos/<item_id>')
def party_remove(item_id):
    item = party_item(item_id)
    if not secrets.compare_digest(item['guest'], guest_id()):
        raise NotFound()
    frame.album.remove(item_id)
    return jsonify(guest_view(item['guest']))


@app.get('/party/photos/<item_id>')
def party_card(item_id):
    # Ids can't be guessed, and only the guest who added it and the host get them
    return send_file(frame.album.card(party_item(item_id)['id']).resolve(), max_age=WEEK)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
