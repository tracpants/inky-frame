"""The party album: guest photos, their notes and whether they have been shown."""

import json
import os
import secrets
import shutil
import threading
import time

import cards
import frames
import imaging

MAX_WAITING_EACH = 3
MAX_PHOTOS = 500
MIN_FREE_BYTES = 1_000_000_000


class PartyFull(Exception):
    pass


class Album:
    def __init__(self, directory, now=time.time):
        self.dir = directory
        self.dir.mkdir(parents=True, exist_ok=True)
        self._now = now
        self.lock = threading.RLock()
        self._rendering = threading.Lock()   # one big photo in memory at a time
        self.items = {}
        for path in sorted(self.dir.glob('*.json')):
            try:
                item = json.loads(path.read_text())
                if self.card(item['id']).exists():
                    self.items[item['id']] = item
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f'Skipping party photo {path.name}: {e}')

    def card(self, item_id):
        return self.dir / f'{item_id}.png'

    def _save(self, item):
        path = self.dir / f"{item['id']}.json"
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(item))
        os.replace(tmp, path)

    def _check_room(self, guest):
        if len([i for i in self.waiting() if i['guest'] == guest]) >= MAX_WAITING_EACH:
            raise PartyFull(f'You have {MAX_WAITING_EACH} photos waiting. Add more once one has been on the frame.')
        if len(self.items) >= MAX_PHOTOS or shutil.disk_usage(self.dir).free < MIN_FREE_BYTES:
            raise PartyFull('The frame is out of room for new photos. Tell the host.')

    def _render(self, item):
        """Draw the card, with NYE or the year depending on the time."""
        original = next(self.dir.glob(f"{item['id']}.original.*"))
        label = frames.label(self._now())
        if item.get('frame') in frames.FRAMES and label:
            cards.render_framed(original, self.card(item['id']), item['note'], item['name'], item['frame'], label)
            item['label'] = label
        else:
            cards.render_card(original, self.card(item['id']), item['note'], item['name'])

    def freshen(self, item_id):
        """Before a card goes up: past midnight, NYE becomes the new year."""
        item = self.items.get(item_id)
        label = frames.label(self._now())
        if item and item.get('label') and label and item['label'] != label:
            with self._rendering:
                self._render(item)
                (self.dir / f'{item_id}.thumb.jpg').unlink(missing_ok=True)
            with self.lock:
                if item_id in self.items:
                    self._save(item)

    def add(self, data, ext, name, note, guest, frame=None):
        with self._rendering:
            self._check_room(guest)
            now = self._now()
            item_id = f'{int(now * 1000):013d}-{secrets.token_hex(8)}'
            original = self.dir / f'{item_id}.original{ext}'
            original.write_bytes(data)
            item = {'id': item_id, 'name': name, 'note': note, 'guest': guest, 'added': now, 'shown': None,
                    'frame': frame}
            try:
                self._render(item)
            except Exception:
                original.unlink()
                raise
            with self.lock:
                self._save(item)
                self.items[item_id] = item
        return item

    def remove(self, item_id):
        with self.lock:
            self.items.pop(item_id, None)
            for path in self.dir.glob(f'{item_id}.*'):
                path.unlink(missing_ok=True)

    def mark_shown(self, item_id):
        with self.lock:
            item = self.items.get(item_id)      # may have been deleted while drawing
            if item:
                item['shown'] = self._now()
                self._save(item)

    def waiting(self):
        with self.lock:
            return sorted((i for i in self.items.values() if not i['shown']), key=lambda i: i['added'])

    def shown(self):
        """Longest since shown first."""
        with self.lock:
            return sorted((i for i in self.items.values() if i['shown']), key=lambda i: i['shown'])

    def thumb(self, item_id):
        thumb = self.dir / f'{item_id}.thumb.jpg'
        if not thumb.exists():
            imaging.make_thumb(self.card(item_id), thumb)
        return thumb
