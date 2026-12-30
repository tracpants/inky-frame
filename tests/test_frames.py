"""Party frames: artwork, guest choice and the change at midnight."""

import io
from datetime import datetime

import pytest
from PIL import Image, ImageChops

import cards
import eink
import frames
import imaging
from conftest import make_image
from frame import Frame
from test_party import GUEST, guest, host  # noqa: F401  (fixtures)


def at(*when):
    return datetime(*when).timestamp()


def test_label_follows_the_clock():
    assert frames.label(at(2026, 12, 30, 12)) == frames.label(at(2026, 12, 31, 23, 59)) == 'NYE'
    assert frames.label(at(2027, 1, 1, 0, 0)) == '2027'
    assert frames.label(at(2026, 12, 25)) is None and frames.label(at(2027, 6, 1)) is None


@pytest.mark.parametrize('frame_id', frames.FRAMES)
@pytest.mark.parametrize('label', ['NYE', '2027'])
def test_cards_reach_the_panel_in_pure_inks(tmp_path, frame_id, label):
    """Any other colour would be dithered again by the driver and speckle the artwork."""
    (tmp_path / 'in.jpg').write_bytes(make_image(3000, 2000, (180, 120, 90), 'JPEG'))
    cards.render_framed(tmp_path / 'in.jpg', tmp_path / 'c.png', 'Happy New Year! 🎉', 'Sam', frame_id, label)
    panel = imaging.panel_image(tmp_path / 'c.png', {})
    assert panel.size == (800, 480)
    assert {c for _, c in panel.getcolors(1000)} <= set(eink.QUANTISE)


@pytest.mark.parametrize('frame_id', frames.FRAMES)
@pytest.mark.parametrize('note, name', [('', ''), ('', 'Sam'), ('W' * 80, 'M' * 24), ('word ' * 16, 'Sam')])
def test_writing_stays_in_its_box(tmp_path, frame_id, note, name):
    (tmp_path / 'in.png').write_bytes(make_image(480, 800))
    cards.render_framed(tmp_path / 'in.png', tmp_path / 'blank.png', '', '', frame_id, 'NYE')
    cards.render_framed(tmp_path / 'in.png', tmp_path / 'c.png', cards.clean_text(note, 80), name, frame_id, 'NYE')
    changed = ImageChops.difference(Image.open(tmp_path / 'c.png'), Image.open(tmp_path / 'blank.png')).getbbox()
    assert (changed is None) == (not note and not name)
    if changed:
        x, y, w, h = frames.FRAMES[frame_id]['note']
        spare = 14 if 'turn' in frames.FRAMES[frame_id] else 6
        assert changed[0] >= x - spare and changed[1] >= y - spare
        assert changed[2] <= x + w + spare and changed[3] <= y + h + spare


def test_card_changes_to_the_year_when_shown_after_midnight(tmp_path, clock, drawn):
    f = Frame(tmp_path, draw=drawn.append, now=clock)
    clock.t = at(2026, 12, 31, 23, 50)
    f.update(party={'enabled': True, 'minutes': 3})
    first, second = (f.album.add(make_image(300, 400), '.png', 'Sam', 'hi', GUEST, 'cutouts')['id'] for _ in 'ab')
    f.album.thumb(second)
    f.tick()
    before = f.album.card(second).read_bytes()
    clock.t = at(2027, 1, 1, 0, 1)
    assert f.tick() == f'party:{second}'
    assert f.album.card(second).read_bytes() != before
    assert {p['id']: p['v'] for p in f.status()['party']['photos']} == {first: 'NYE', second: '2027'}
    assert Frame(tmp_path, draw=drawn.append, now=clock).album.items[second]['label'] == '2027'
    clock.t = at(2027, 2, 1)            # out of season: keep the card as it was
    f.album.freshen(second)
    assert f.album.items[second]['label'] == '2027'


def test_guest_picks_a_frame(guest, app_module, monkeypatch):  # noqa: F811
    def send(frame_id):
        return guest.post('/party/photos', headers={'X-Guest': GUEST}, content_type='multipart/form-data', data={
            'file': (io.BytesIO(make_image()), 'p.png'), 'note': 'hi', 'name': 'Sam', 'frame': frame_id})
    season = {'label': 'NYE'}
    monkeypatch.setattr(frames, 'label', lambda now: season['label'])
    assert b'data-frame="deco"' in guest.get('/party').data
    assert send('sheep').status_code == 400
    assert send('deco').status_code == 201
    assert [i['frame'] for i in app_module.frame.album.items.values()] == ['deco']
    assert send('').status_code == 201          # no choice: a random one
    assert {i['frame'] for i in app_module.frame.album.items.values()} <= set(frames.FRAMES)
    assert b'Surprise me' in guest.get('/party').data
    season['label'] = None
    assert b'data-frame' not in guest.get('/party').data
    assert send('deco').status_code == 201      # a page left open past the season still works
