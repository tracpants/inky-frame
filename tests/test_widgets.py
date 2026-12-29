"""Widget rendering, orientation handling and widget API endpoints."""

import io

from PIL import Image, ImageChops

import imaging
from conftest import make_image


BLUE = (30, 120, 200)


def _bbox_of_difference(base, composed):
    """Bounding box of pixels that differ between two RGB images."""
    return ImageChops.difference(base, composed).getbbox()


def test_date_widget_font_scales_to_display():
    from widgets.date_widget import DateWidget
    widget = DateWidget({'enabled': True, 'position': {'preset': 'bottom_right'},
                         'style': {'style': 'classic'}})
    img = widget.render(800, 480)
    # Pillow's unscaled bitmap fallback yields ~28px tall widgets; a real
    # ~32px font with padding is comfortably taller and wider than that.
    assert img.height >= 40
    assert img.width >= 120


def test_widget_config_validation_and_persistence(client):
    assert client.post('/api/widgets/nope', json={'enabled': True}).status_code == 404
    assert client.post('/api/widgets/date', json={'position': {'preset': 'middle'}}).status_code == 400
    assert client.post('/api/widgets/date', json={'style': {'style': 'neon'}}).status_code == 400
    assert client.post('/api/widgets/date', data='x', content_type='text/plain').status_code == 400
    client.post('/api/config', json={'shuffle': True})
    resp = client.post('/api/widgets/date', json={
        'enabled': 1, 'position': {'preset': 'top_left'}, 'style': {'style': 'clean'}, 'junk': 'ignored'})
    settings = resp.get_json()['settings']
    assert settings['widgets']['date'] == {
        'enabled': True, 'position': {'preset': 'top_left'}, 'style': {'style': 'clean'}}
    assert settings['shuffle'] is True


DATE_ON = {'date': {'enabled': True, 'position': {'preset': 'bottom_right'}, 'style': {'style': 'classic'}}}


def test_landscape_photo_gets_widget_bottom_right(tmp_path):
    (tmp_path / 'land.png').write_bytes(make_image(800, 480, BLUE))
    img = imaging.panel_image(tmp_path / 'land.png', DATE_ON)
    left, top, right, bottom = _bbox_of_difference(Image.new('RGB', (800, 480), BLUE), img)
    assert right - left > bottom - top          # text runs horizontally
    assert left > 400 and top > 240


def test_portrait_photo_widget_is_rotated_with_photo(tmp_path):
    (tmp_path / 'port.png').write_bytes(make_image(480, 800, BLUE))
    assert imaging.compose(tmp_path / 'port.png', DATE_ON).size == (480, 800)
    img = imaging.panel_image(tmp_path / 'port.png', DATE_ON)
    assert img.size == (800, 480)
    left, top, right, bottom = _bbox_of_difference(Image.new('RGB', (800, 480), BLUE), img)
    # Upright bottom-right lands top-right after the 90 degree CCW turn
    assert bottom - top > right - left
    assert left > 400 and bottom < 240


def test_disabled_widget_leaves_photo_untouched(tmp_path):
    (tmp_path / 'land.png').write_bytes(make_image(800, 480, BLUE))
    img = imaging.panel_image(tmp_path / 'land.png', {'date': {'enabled': False}})
    assert _bbox_of_difference(Image.new('RGB', (800, 480), BLUE), img) is None


def test_on_frame_view_has_widgets(client, add):
    name = add('w.png', make_image(480, 800, BLUE)).get_json()['name']
    plain = client.get(f'/photos/{name}/on-frame').data
    client.post('/api/widgets/date', json=DATE_ON['date'])
    dated = client.get(f'/photos/{name}/on-frame').data
    assert Image.open(io.BytesIO(dated)).size == (480, 800) and dated != plain
