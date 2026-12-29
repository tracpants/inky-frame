"""The frame's state: photo library, settings and what is on the panel.

One background thread does all drawing, so a tap on "Next" can never collide
with a scheduled change. State lives in config.json and survives restarts.
"""

import copy
import json
import os
import random
import shutil
import threading
import time
from datetime import datetime

import imaging

PHOTO_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'}
HISTORY_LENGTH = 50

DEFAULTS = {
    'cycle_enabled': False,
    'cycle_interval': 3600,
    'shuffle': False,
    'quiet_hours': {'enabled': False, 'start': '22:00', 'end': '07:00'},
    'photo_order': [],
    'widgets': {'date': {'enabled': False, 'position': {'preset': 'bottom_right'},
                         'style': {'style': 'classic'}}},
    # Playback state
    'current_photo': None,
    'last_change': None,     # epoch seconds of the last photo change
    'drawn_day': None,       # date shown by the date widget, if any
    'up_next': None,         # one-off "play next" choice
    'shuffle_queue': [],
    'history': [],
}


class NoDisplay(Exception):
    """The Inky library is not installed (development machine)."""


def draw_on_panel(image):
    try:
        from inky.auto import auto
    except ImportError:
        raise NoDisplay()
    panel = auto()
    if image.size != (panel.width, panel.height):
        image = image.resize((panel.width, panel.height))
    panel.set_image(image)
    panel.show()


def in_quiet_hours(quiet, now):
    if not quiet.get('enabled'):
        return False
    clock = datetime.fromtimestamp(now).strftime('%H:%M')
    start, end = quiet['start'], quiet['end']
    if start <= end:
        return start <= clock < end
    return clock >= start or clock < end


class Frame:
    def __init__(self, data_dir, draw=draw_on_panel, now=time.time):
        self.config_file = data_dir / 'config.json'
        self.photos_dir = data_dir / 'photos'
        self.originals_dir = data_dir / 'originals'
        self.edits_dir = data_dir / 'edits'
        self.thumbs_dir = data_dir / 'thumbs'
        for d in (self.photos_dir, self.originals_dir, self.edits_dir, self.thumbs_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._draw, self._now = draw, now
        self.lock = threading.RLock()
        self._wake, self._stop = threading.Event(), threading.Event()
        self._pending = None        # (photo name, is a step backwards)
        self.drawing = None
        self.error = None
        self.has_display = True

    # ---- settings ----

    def config(self):
        config = copy.deepcopy(DEFAULTS)
        with self.lock:
            try:
                stored = json.loads(self.config_file.read_text())
                config.update({k: v for k, v in stored.items() if k in DEFAULTS})
            except FileNotFoundError:
                pass
            except (OSError, ValueError, AttributeError) as e:
                print(f'Error loading config, using defaults: {e}')
        return config

    def update(self, **changes):
        with self.lock:
            config = self.config()
            config.update(changes)
            tmp = self.config_file.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(config, indent=2))
            os.replace(tmp, self.config_file)
        self._wake.set()
        return config

    # ---- library ----

    def names(self, config=None):
        """Photo names in rotation order; photos not ordered yet go last, newest first."""
        files = {p.name: p.stat().st_mtime for p in self.photos_dir.iterdir()
                 if p.suffix.lower() in PHOTO_EXTENSIONS}
        order = [n for n in dict.fromkeys((config or self.config())['photo_order']) if n in files]
        rest = sorted(set(files) - set(order), key=lambda n: (-files[n], n))
        return order + rest

    def has(self, name):
        return name in self.names()

    def original(self, name):
        """The untouched upload for a photo, or None if it was never kept."""
        stem = os.path.splitext(name)[0]
        for path in self.originals_dir.iterdir():
            if path.stem == stem and path.suffix.lower() in PHOTO_EXTENSIONS:
                return path
        return None

    def edit_of(self, name):
        try:
            return json.loads((self.edits_dir / f'{name}.json').read_text())
        except (OSError, ValueError):
            return None

    def _save_edit(self, name, edit):
        (self.edits_dir / f'{name}.json').write_text(json.dumps(edit))

    def _render(self, source, name, edit):
        imaging.render_photo(source, self.photos_dir / name, **edit)
        self._save_edit(name, edit)

    def add(self, stem, ext, data, edit):
        """Store a new photo so that it is the next one shown."""
        with self.lock:
            config = self.config()
            order = self.names(config)
            stamp = datetime.fromtimestamp(self._now()).strftime('%Y%m%d_%H%M%S')
            name, n = f'{stem}_{stamp}.png', 1
            while (self.photos_dir / name).exists():
                n += 1
                name = f'{stem}_{stamp}_{n}.png'
            original = self.originals_dir / (os.path.splitext(name)[0] + ext)
            original.write_bytes(data)
            try:
                self._render(original, name, edit)
            except Exception:
                original.unlink()
                raise
            current = config['current_photo']
            order.insert(order.index(current) + 1 if current in order else 0, name)
            self.update(photo_order=order, shuffle_queue=[name] + config['shuffle_queue'])
        return name

    def edit(self, name, edit):
        with self.lock:
            order = self.names()        # pin the order before the file time changes
            source = self.original(name)
            if source is None:
                # Early uploads kept only the cropped copy. Preserve it, so
                # repeated edits always start from the same pixels.
                source = self.originals_dir / name
                shutil.copy2(self.photos_dir / name, source)
            self._render(source, name, edit)
            self.update(photo_order=order)

    def delete(self, name):
        with self.lock:
            config = self.config()
            order = self.names(config)
            changes = {}
            if name == config['current_photo'] and len(order) > 1 and not config['up_next']:
                changes['up_next'] = self._next(config, order, name)
            original = self.original(name)
            for path in (self.photos_dir / name, original, self.edits_dir / f'{name}.json',
                         self.thumbs_dir / f'{name}.jpg'):
                if path:
                    path.unlink(missing_ok=True)
            order.remove(name)
            self.update(photo_order=order, **changes)

    def thumb(self, name):
        source, thumb = self.photos_dir / name, self.thumbs_dir / f'{name}.jpg'
        if not thumb.exists() or thumb.stat().st_mtime < source.stat().st_mtime:
            imaging.make_thumb(source, thumb)
        return thumb

    # ---- playback ----

    def _next(self, config, names, base):
        if not names:
            return None
        if config['up_next'] in names and config['up_next'] != base:
            return config['up_next']
        if config['shuffle']:
            queue = [n for n in config['shuffle_queue'] if n in names and n != base]
            if not queue:
                queue = [n for n in names if n != base] or names[:]
                random.shuffle(queue)
                self.update(shuffle_queue=queue)
            return queue[0]
        return names[(names.index(base) + 1) % len(names)] if base in names else names[0]

    def show(self, name, back=False):
        with self.lock:
            self._pending = (name, back)
            self.error = None
        self._wake.set()

    def step(self, direction):
        """Queue the next or previous photo; returns its name or None."""
        with self.lock:
            config = self.config()
            names = self.names(config)
            base = self._pending[0] if self._pending else self.drawing or config['current_photo']
            if direction == 'next':
                name = self._next(config, names, base)
            else:
                seen = [n for n in config['history'] if n in names and n != base]
                if seen:
                    name = seen[-1]
                else:
                    name = names[names.index(base) - 1] if base in names else None
            if name:
                self.show(name, back=direction != 'next')
            return name

    def due_at(self, config):
        """When the next automatic change is due, ignoring quiet hours."""
        if not config['cycle_enabled']:
            return None
        return (config['last_change'] or self._now()) + config['cycle_interval']

    def tick(self):
        """Draw if something is asked for or due. Returns the name drawn."""
        with self.lock:
            now, config = self._now(), self.config()
            names = self.names(config)
            today = datetime.fromtimestamp(now).strftime('%Y-%m-%d')
            current = config['current_photo']
            has_date = config['widgets'].get('date', {}).get('enabled')
            target, back, refresh = None, False, False
            if self._pending:
                (target, back), self._pending = self._pending, None
            elif names and not in_quiet_hours(config['quiet_hours'], now):
                if config['cycle_enabled'] and current not in names:
                    target = self._next(config, names, current)
                elif config['cycle_enabled'] and config['last_change'] is None:
                    self.update(last_change=now)
                elif config['cycle_enabled'] and now >= self.due_at(config):
                    target = self._next(config, names, current)
                elif has_date and current in names and config['drawn_day'] not in (None, today):
                    target, refresh = current, True     # the date on the wall is stale
            if target not in names:
                return None
            self.drawing = target
        error = None
        try:
            self._draw(imaging.panel_image(self.photos_dir / target, config['widgets']))
            self.has_display = True
        except NoDisplay:
            self.has_display = False
        except Exception as e:
            error = str(e) or type(e).__name__
            print(f'Error drawing {target}: {error}')
        with self.lock:
            config = self.config()
            changes = {'drawn_day': today}
            if not refresh:
                # Set even on failure, so a broken panel is retried at the
                # next interval rather than every second.
                changes['last_change'] = self._now()
            if not refresh and not error:
                old, history = config['current_photo'], config['history']
                if back:
                    history = history[:len(history) - 1 - history[::-1].index(target)] \
                        if target in history else history
                elif old and old != target:
                    history = history + [old]
                changes.update(
                    current_photo=target, history=history[-HISTORY_LENGTH:],
                    shuffle_queue=[n for n in config['shuffle_queue'] if n != target],
                    up_next=None if config['up_next'] == target else config['up_next'])
            self.update(**changes)
            self.drawing, self.error = None, error
        return target

    def status(self):
        with self.lock:
            config = self.config()
            names = self.names(config)
            busy = self._pending[0] if self._pending else self.drawing
            due = self.due_at(config)
            return {
                'current': config['current_photo'] if config['current_photo'] in names else None,
                'drawing': busy,
                'next': self._next(config, names, busy or config['current_photo'])
                if len(names) > 1 else None,
                'next_change': due,
                'quiet_now': in_quiet_hours(config['quiet_hours'], self._now()),
                'error': self.error,
                'has_display': self.has_display,
                'settings': {k: config[k] for k in
                             ('cycle_enabled', 'cycle_interval', 'shuffle', 'quiet_hours', 'widgets')},
                'photos': [{'name': n, 'v': self._version(n)} for n in names],
            }

    def _version(self, name):
        return (self.photos_dir / name).stat().st_mtime_ns // 1_000_000

    def run(self):
        while not self._stop.is_set():
            self._wake.clear()
            try:
                self.tick()
            except Exception as e:      # the frame must keep going
                print(f'Error in frame loop: {e}')
            self._wake.wait(1)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self._stop.set()
        self._wake.set()
