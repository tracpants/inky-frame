"""Shared fixtures: the app against a temporary data directory, with a fake panel and clock."""

import importlib
import io
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from frame import Frame  # noqa: E402


def make_image(width=800, height=480, color=(30, 120, 200), fmt='PNG', **options):
    buf = io.BytesIO()
    Image.new('RGB', (width, height), color).save(buf, fmt, **options)
    return buf.getvalue()


@pytest.fixture
def app_module(tmp_path, monkeypatch):
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    monkeypatch.setenv('INKY_NO_THREAD', '1')
    sys.modules.pop('app', None)
    module = importlib.import_module('app')
    yield module
    sys.modules.pop('app', None)


@pytest.fixture
def client(app_module):
    return app_module.app.test_client()


@pytest.fixture
def add(client):
    def _add(name='holiday.png', data=None, edit=None):
        form = {'file': (io.BytesIO(data or make_image(480, 800)), name)}
        if edit is not None:
            form['edit'] = json.dumps(edit)
        return client.post('/api/photos', data=form, content_type='multipart/form-data')
    return _add


class Clock:
    def __init__(self):
        self.t = datetime(2026, 1, 5, 12, 0).timestamp()

    def __call__(self):
        return self.t

    def at(self, day, hour, minute=0):
        self.t = datetime(2026, 1, day, hour, minute).timestamp()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def drawn():
    return []


@pytest.fixture
def frame(tmp_path, clock, drawn):
    """A frame with photos a, b, c in that order and nothing shown yet."""
    f = Frame(tmp_path, draw=drawn.append, now=clock)
    for n in 'abc':
        (f.photos_dir / f'{n}.png').write_bytes(make_image(480, 800))
    f.update(photo_order=['a.png', 'b.png', 'c.png'])
    return f
