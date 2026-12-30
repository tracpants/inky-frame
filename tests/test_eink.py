"""The 7-ink preview and the suitability check."""

import io
import json
import random

import pytest
from PIL import Image

import eink
from conftest import make_image


def scene(low, high, size=(480, 800)):
    """A detailed test photo with tones between low and high."""
    rng = random.Random(1)
    small = Image.new('L', (size[0] // 4, size[1] // 4))
    small.putdata([rng.randint(low, high) for _ in range(small.width * small.height)])
    return small.resize(size, Image.Resampling.NEAREST).convert('RGB')


def test_preview_uses_only_the_inks():
    out = eink.preview(scene(0, 255)).convert('RGB')
    assert {c for _, c in out.getcolors(100)} <= set(eink.INKS)


def test_good_photo_has_no_notes():
    result, _ = eink.check(scene(10, 245), crop_width=1200)
    assert result == {'notes': [], 'fix': None}


@pytest.mark.parametrize('low, high, word', [(0, 115, 'dark'), (90, 180, 'contrast')])
def test_tone_problems_are_named_and_the_fix_clears_them(low, high, word):
    img = scene(low, high)
    result, _ = eink.check(img)
    assert word in result['notes'][0]
    fixed, _ = eink.check(img, result['fix'])
    assert fixed == {'notes': [], 'fix': None}


def test_snow_scene_is_toned_down():
    img = scene(215, 255)
    img.paste(scene(0, 120, (480, 80)), (0, 720))       # a dark strip of trees
    result, _ = eink.check(img)
    assert 'bright' in result['notes'][0] and result['fix']['brightness'] < 100
    assert eink.check(img, result['fix'])[0] == {'notes': [], 'fix': None}


@pytest.mark.parametrize('low, high', [(0, 40), (165, 255), (235, 255), (110, 140)])
def test_extreme_photos_get_a_fix_that_is_closer(low, high):
    img = scene(low, high)
    result, _ = eink.check(img)

    def miss(look=None):
        final = eink.imaging.apply_look(img, look or eink.imaging.IDENTITY_LOOK)
        return sum(eink._misses(eink._tones(final.convert('L').histogram())).values())
    assert miss(result['fix']) < miss()


def test_hopeless_photos_do_not_loop():
    for shade in (0, 128, 255):
        result, _ = eink.check(Image.new('RGB', (480, 800), (shade,) * 3))
        assert result['notes']


def test_small_crop_and_blur_are_noted_without_a_fix():
    result, _ = eink.check(scene(10, 245), crop_width=200)
    assert 'resolution' in result['notes'][0] and result['fix'] is None
    gradient = Image.linear_gradient('L').resize((480, 800)).convert('RGB')
    assert 'blurry' in eink.check(gradient)[0]['notes'][0]


def test_endpoints(client, app_module, add):
    name = add().get_json()['name']
    body = client.get(f'/api/photos/{name}/check').get_json()
    assert body['notes'] and body['preview'].startswith('data:image/png;base64,')
    assert client.get('/api/photos/nope.png/check').status_code == 404
    before = sorted(app_module.frame.photos_dir.iterdir())

    def post(edit, data=None):
        return client.post('/api/check', content_type='multipart/form-data', data={
            'file': (io.BytesIO(data or make_image(480, 800, fmt='JPEG')), 'crop.jpg'), 'edit': edit})
    assert post(json.dumps({'orientation': 'portrait', 'crop_width': 900})).status_code == 200
    assert post('{').status_code == 400
    assert post(json.dumps({'crop_width': 'wide'})).status_code == 400
    assert post('{}', make_image(3000, 3000)).status_code == 400
    assert sorted(app_module.frame.photos_dir.iterdir()) == before      # checking stores nothing
