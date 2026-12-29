"""Adding, editing, deleting and serving photos."""

import io

from PIL import Image

from conftest import make_image


def split_image(width, height, fmt='PNG', **options):
    """Left half red, right half blue."""
    img = Image.new('RGB', (width, height), (220, 0, 0))
    img.paste((0, 0, 220), (width // 2, 0, width, height))
    buf = io.BytesIO()
    img.save(buf, fmt, **options)
    return buf.getvalue()


def stored(app_module, name):
    return Image.open(app_module.frame.photos_dir / name).convert('RGB')


def test_pages_and_status(client, add):
    assert client.get('/').status_code == 200
    assert client.get('/api/health').get_json()['ok'] is True
    assert client.get('/api/status').get_json()['photos'] == []


def test_add_keeps_original_and_makes_panel_size(client, app_module, add):
    data = make_image(1200, 1600, fmt='JPEG')
    resp = add('Beach day.JPG', data)
    assert resp.status_code == 201
    name = resp.get_json()['name']
    assert name.startswith('Beach_day_') and name.endswith('.png')
    assert stored(app_module, name).size == (480, 800)
    assert client.get(f'/api/photos/{name}/source').data == data


def test_new_photo_is_next(client, app_module, add):
    first, second = add('a.png').get_json()['name'], add('b.png').get_json()['name']
    app_module.frame.show(first)
    app_module.frame.tick()
    third = add('c.png').get_json()['name']
    assert client.get('/api/status').get_json()['next'] == third
    assert {first, second, third} == set(app_module.frame.names())


def test_same_name_same_second_does_not_overwrite(app_module, add):
    names = {add('IMG.png').get_json()['name'] for _ in range(3)}
    assert len(names) == 3


def test_crop_is_applied(app_module, add):
    edit = {'orientation': 'landscape', 'crop': {'x': 1000, 'y': 0, 'width': 1000, 'height': 600}}
    name = add('s.png', split_image(2000, 1200), edit).get_json()['name']
    img = stored(app_module, name)
    assert img.size == (800, 480)
    assert img.getpixel((5, 5)) == img.getpixel((790, 470)) == (0, 0, 220)


def test_crop_on_large_rotated_jpeg(app_module, add):
    """Phone photos: stored sideways, decoded at reduced scale."""
    exif = Image.Exif()
    exif[0x0112] = 6                    # rotate 90 clockwise to view
    data = split_image(4000, 3000, 'JPEG', exif=exif, quality=95)
    # Upright it is 3000x4000, red on top and blue below
    edit = {'orientation': 'portrait', 'crop': {'x': 0, 'y': 2100, 'width': 1080, 'height': 1800}}
    r, g, b = stored(app_module, add('p.jpg', data, edit).get_json()['name']).getpixel((240, 10))
    assert b > 200 and r < 20


def test_look_matches_css_filters(app_module, add):
    look = {'brightness': 100, 'contrast': 180, 'saturation': 0}
    name = add('l.png', make_image(480, 800, (200, 60, 60)), {'look': look}).get_json()['name']
    r, g, b = stored(app_module, name).getpixel((9, 9))
    assert r == g == b                  # no colour left
    # contrast first: 200 -> 255, 60 -> 6; then 0.213 / 0.715 / 0.072 weights
    assert abs(r - (255 * .213 + 6 * .787)) < 2


def test_bad_uploads(client, app_module, add):
    assert client.post('/api/photos', data={}).status_code == 400
    assert add('tool.exe', b'MZ').status_code == 400
    assert add('fake.png', b'not a png').status_code == 400
    assert add('a.png', edit={'orientation': 'diagonal'}).status_code == 400
    assert add('a.png', edit={'crop': {'x': 1}}).status_code == 400
    assert add('a.png', edit={'crop': {'x': 9999, 'y': 0, 'width': 5, 'height': 5}}).status_code == 400
    assert add('a.png', edit=[1]).status_code == 400
    assert not list(app_module.frame.photos_dir.iterdir())
    assert not list(app_module.frame.originals_dir.iterdir())


def test_edit_restarts_from_the_original(client, app_module, add):
    name = add('s.png', split_image(2000, 1200)).get_json()['name']
    left = {'orientation': 'landscape', 'crop': {'x': 0, 'y': 0, 'width': 1000, 'height': 600},
            'look': {'brightness': 100, 'contrast': 100, 'saturation': 100}}
    assert client.post(f'/api/photos/{name}/edit', json=left).status_code == 200
    assert stored(app_module, name).getpixel((790, 5)) == (220, 0, 0)
    info = client.get(f'/api/photos/{name}/edit').get_json()
    assert info == {'has_original': True, 'edit': left}
    right = {**left, 'crop': {**left['crop'], 'x': 1000}}
    client.post(f'/api/photos/{name}/edit', json=right)
    assert stored(app_module, name).getpixel((5, 5)) == (0, 0, 220)


def test_edit_early_photo_without_original(client, app_module):
    f = app_module.frame
    before = make_image(480, 800)
    (f.photos_dir / 'old.png').write_bytes(before)
    (f.photos_dir / 'other.png').write_bytes(before)
    order = f.names()
    assert client.get('/api/photos/old.png/edit').get_json()['has_original'] is False
    resp = client.post('/api/photos/old.png/edit', json={'look': {'saturation': 0}})
    assert resp.status_code == 200
    assert (f.originals_dir / 'old.png').read_bytes() == before
    assert f.names() == order           # editing does not move it


def test_delete_removes_every_file(client, app_module, add):
    name = add('gone.jpg', make_image(fmt='JPEG')).get_json()['name']
    client.get(f'/thumbs/{name}')
    assert client.delete(f'/api/photos/{name}').status_code == 200
    f = app_module.frame
    for d in (f.photos_dir, f.originals_dir, f.edits_dir, f.thumbs_dir):
        assert not list(d.iterdir())
    assert client.delete(f'/api/photos/{name}').status_code == 404


def test_thumbnail_is_small_and_follows_edits(client, add):
    name = add().get_json()['name']
    first = client.get(f'/thumbs/{name}')
    assert Image.open(io.BytesIO(first.data)).size == (300, 500)
    client.post(f'/api/photos/{name}/edit', json={'orientation': 'landscape'})
    assert Image.open(io.BytesIO(client.get(f'/thumbs/{name}').data)).size == (300, 180)


def test_unknown_photos_are_404(client, app_module):
    (app_module.frame.config_file).write_text('{}')
    for path in ('/thumbs/x.png', '/photos/x.png', '/photos/x.png/on-frame', '/api/photos/x.png/edit',
                 '/api/photos/x.png/source', '/photos/..%2fconfig.json', '/api/photos/..%2fconfig.json/source'):
        assert client.get(path).status_code == 404, path
    assert client.post('/api/photos/x.png/show').status_code == 404
    assert client.post('/api/photos/x.png/play-next').status_code == 404


def test_show_returns_before_drawing(client, app_module, add):
    name = add().get_json()['name']
    resp = client.post(f'/api/photos/{name}/show')
    assert resp.status_code == 202 and resp.get_json()['drawing'] == name
    app_module.frame.tick()
    assert client.get('/api/status').get_json()['current'] == name
    assert client.post('/api/step/next').status_code in (202, 400)
    assert client.post('/api/step/sideways').status_code == 400
