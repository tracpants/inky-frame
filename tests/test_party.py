"""Party mode: the queue, what guests may do, and the host PIN."""

import io

import pytest
from PIL import Image

import cards
from conftest import make_image
from frame import Frame

GUEST, OTHER = 'a' * 32, 'b' * 32
MIN = 60


@pytest.fixture
def party(frame, clock):
    """Party on, one ordinary photo already on the wall."""
    frame.update(cycle_enabled=True, cycle_interval=3600, party={'enabled': True, 'minutes': 3})
    frame.tick()
    clock.t += MIN

    def add(note='hi', guest=GUEST):
        clock.t += 1
        return frame.album.add(make_image(300, 400), '.png', 'Sam', note, guest)['id']
    return add


def test_first_card_goes_straight_up_then_they_take_turns(frame, clock, party):
    a, b = party(), party(guest=OTHER)
    assert frame.tick() == f'party:{a}'
    assert frame.tick() is None
    clock.t += 3 * MIN
    assert frame.tick() == f'party:{b}'


def test_cards_replay_when_nobody_is_waiting(frame, clock, party):
    a, b = party(), party(guest=OTHER)
    frame.tick()
    clock.t += 3 * MIN
    frame.tick()
    clock.t += 5 * MIN
    assert frame.tick() is None
    clock.t += 5 * MIN
    assert frame.tick() == f'party:{a}'
    c = party()
    clock.t += 3 * MIN
    assert frame.tick() == f'party:{c}'     # new ones jump ahead of replays
    assert b in frame.album.items


def test_party_ignores_quiet_hours(frame, clock, party):
    frame.update(quiet_hours={'enabled': True, 'start': '00:00', 'end': '23:59'})
    a = party()
    assert frame.tick() == f'party:{a}'


def test_ordinary_rotation_until_the_first_card(frame, clock, party):
    clock.t += 3600
    assert frame.tick() == 'b.png'


def test_turning_it_off_brings_the_old_photo_back(frame, clock, party):
    party()
    frame.tick()
    frame.update(party={'enabled': False, 'minutes': 3})
    assert frame.tick() == 'a.png'
    config = frame.config()
    assert config['party_current'] is None and config['history'] == []
    clock.t += 3600
    assert frame.tick() == 'b.png'
    assert len(frame.album.items) == 1      # the album is kept


def test_removed_card_comes_off_the_wall(frame, clock, party):
    a, b = party(), party(guest=OTHER)
    frame.tick()
    frame.album.remove(a)
    assert frame.tick() == f'party:{b}'
    frame.album.remove(b)
    assert frame.tick() == 'a.png'


def test_card_removed_while_drawing_is_replaced(frame, party):
    a = party()
    frame._draw = lambda _: frame.album.remove(a)
    frame.tick()
    assert frame.tick() == 'a.png'


def test_failed_draw_does_not_spin(frame, clock, party):
    a = party()
    frame._draw = lambda _: 1 / 0
    assert frame.tick() == f'party:{a}'
    assert frame.tick() is None
    clock.t += MIN
    assert frame.tick() == f'party:{a}'


def test_next_skips_ahead(frame, party):
    a, b = party(), party(guest=OTHER)
    frame.tick()
    assert frame.step('next') == f'party:{b}'
    assert frame.tick() == f'party:{b}' and a in frame.album.items


def test_album_survives_a_restart(frame, clock, drawn, party, tmp_path):
    a, b = party(), party(guest=OTHER)
    frame.tick()
    again = Frame(tmp_path, draw=drawn.append, now=clock)
    assert [i['id'] for i in again.album.waiting()] == [b]
    assert [i['id'] for i in again.album.shown()] == [a]
    assert again.tick() is None


def test_party_with_no_ordinary_photos(frame, party):
    for n in 'abc':
        frame.delete(f'{n}.png')
    party()
    frame.tick()
    frame.update(party={'enabled': False, 'minutes': 3})
    assert frame.tick() is None
    assert frame.config()['party_current'] is None


# ---- cards ----

@pytest.mark.parametrize('size', [(4000, 3000), (3000, 4000), (900, 2000), (2000, 500), (60, 60)])
@pytest.mark.parametrize('note', ['', 'Happy New Year! 🎉🥂', 'word ' * 16, 'W' * 80])
def test_cards_render_at_panel_size(tmp_path, size, note):
    (tmp_path / 'in.jpg').write_bytes(make_image(*size, fmt='JPEG'))
    cards.render_card(tmp_path / 'in.jpg', tmp_path / 'out.png', cards.clean_text(note, 80), 'Alex & Sam')
    card = Image.open(tmp_path / 'out.png')
    assert card.size == (480, 800)
    # Nothing touches the edges
    edges = [card.getpixel((x, y)) for x in (0, 479) for y in range(800)]
    assert set(edges) == {(255, 255, 255)}


def test_text_cleaning():
    assert cards.clean_text(' a\n\n b\u200d👍🏽 ', 80) == 'a b👍'
    assert cards.unprintable('Kia ora, Māori é 🎆') == ''
    assert cards.unprintable('hi 新年') == '新年'


# ---- guests and the PIN ----

@pytest.fixture
def host(client):
    client.post('/api/pin', json={'pin': '4821'})
    assert client.post('/api/config', json={'party': {'enabled': True, 'minutes': 3}}).status_code == 200
    return client


@pytest.fixture
def guest(host, app_module):
    return app_module.app.test_client()


def send(client, guest=GUEST, note='Hello', data=None, filename='p.jpg'):
    return client.post('/party/photos', headers={'X-Guest': guest}, content_type='multipart/form-data', data={
        'file': (io.BytesIO(data or make_image(300, 400, fmt='JPEG')), filename), 'note': note, 'name': 'Sam'})


def test_party_needs_a_pin(client):
    resp = client.post('/api/config', json={'party': {'enabled': True, 'minutes': 3}})
    assert resp.status_code == 400 and 'PIN' in resp.get_json()['error']


def test_guest_can_only_reach_the_guest_page(guest, app_module):
    allowed = {'/static/<path:filename>', '/api/health', '/login', '/party', '/party/status',
               '/party/photos', '/party/photos/<item_id>'}
    for rule in app_module.app.url_map.iter_rules():
        if rule.rule in allowed:
            continue
        path = rule.rule
        for arg in rule.arguments:
            path = path.replace(f'<{arg}>', 'x')
        for method in rule.methods - {'OPTIONS', 'HEAD'}:
            assert guest.open(path, method=method).status_code == (302 if path == '/' else 401), rule.rule
    assert guest.get('/party').status_code == 200


def test_guest_adds_and_takes_back(host, guest):
    resp = send(guest)
    assert resp.status_code == 201
    mine = resp.get_json()['mine']
    assert mine[0]['state'] == 'waiting' and mine[0]['ahead'] == 0
    assert guest.get('/party/status', headers={'X-Guest': OTHER}).get_json()['mine'] == []
    path = f"/party/photos/{mine[0]['id']}"
    assert guest.get(path).status_code == 200
    assert guest.delete(path, headers={'X-Guest': OTHER}).status_code == 404
    assert guest.delete(path, headers={'X-Guest': GUEST}).get_json()['mine'] == []


def test_host_sees_and_deletes_and_secrets_stay_private(host, guest):
    send(guest)
    status = host.get('/api/status').get_json()
    assert GUEST not in str(status) and 'pin_hash' not in str(status)
    item = status['party']['photos'][0]
    assert item['note'] == 'Hello' and item['waiting']
    assert host.get(f"/api/party/{item['id']}/thumb").status_code == 200
    assert host.delete(f"/api/party/{item['id']}").get_json()['party']['photos'] == []


def test_guest_limits(guest):
    for _ in range(3):
        assert send(guest).status_code == 201
    assert send(guest).status_code == 400
    assert send(guest, guest=OTHER).status_code == 201


def test_guest_bad_input(guest, app_module):
    assert send(guest, guest='nope').status_code == 400
    assert send(guest, data=b'junk').status_code == 400
    assert send(guest, filename='x.exe').status_code == 400
    assert send(guest, note='新年').status_code == 400
    assert not list(app_module.frame.album.dir.iterdir())


def test_closed_party_takes_no_photos(host, guest):
    host.post('/api/config', json={'party': {'enabled': False, 'minutes': 3}})
    assert send(guest).status_code == 403
    assert b'has finished' in guest.get('/party').data


def test_pin_sign_in_and_lockout(host, guest, app_module):
    assert guest.post('/login', data={'pin': '4821'}).status_code == 302
    assert guest.get('/api/status').status_code == 200
    host.post('/api/pin', json={'pin': '9999'})
    assert guest.get('/api/status').status_code == 401      # changing it signs others out
    assert host.get('/api/status').status_code == 200
    for _ in range(5):
        assert guest.post('/login', data={'pin': '0000'}).status_code == 401
    assert b'Too many tries' in guest.post('/login', data={'pin': '9999'}).data


def test_pin_rules(host):
    assert host.post('/api/pin', json={'pin': 'abcd'}).status_code == 400
    assert host.post('/api/pin', json={'pin': '12'}).status_code == 400
    assert host.post('/api/pin', json={'pin': ''}).status_code == 400       # party is on
    host.post('/api/config', json={'party': {'enabled': False, 'minutes': 3}})
    assert host.post('/api/pin', json={'pin': ''}).get_json()['pin_set'] is False
