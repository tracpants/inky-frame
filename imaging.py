"""Image work: crop, colour adjustments, thumbnails and the final composition."""

import io
import os

from PIL import Image, ImageOps, UnidentifiedImageError

from widgets import get_widget

PANEL = (800, 480)          # native landscape size of the Inky Impression 7.3"
THUMB_WIDTH = 300
IDENTITY_LOOK = {'brightness': 100, 'contrast': 100, 'saturation': 100}


def canvas_size(orientation):
    return PANEL[::-1] if orientation == 'portrait' else PANEL


def is_valid_image(data):
    """Return True if the bytes decode as an image Pillow can open."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
        return True
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError,
            Image.DecompressionBombError):
        return False


def save_atomic(img, path, fmt, **options):
    """Write next to the target, then swap, so readers never see half a file."""
    tmp = path.with_name(path.name + '.tmp')
    img.save(tmp, fmt, **options)
    os.replace(tmp, path)


def tone(level, brightness, contrast):
    level = min(255, level * brightness)
    return max(0, min(255, round((level - 127.5) * contrast + 127.5)))


def apply_look(img, look):
    """Same maths as the CSS brightness/contrast/saturate filters in the editor.

    Done here because iOS Safari ignores canvas filters, so adjustments made
    on an iPhone would otherwise be previewed but not saved.
    """
    b, c, s = (look[k] / 100 for k in ('brightness', 'contrast', 'saturation'))
    if b != 1 or c != 1:
        img = img.point([tone(v, b, c) for v in range(256)] * 3)
    if s != 1:
        r, g, bl = 0.213, 0.715, 0.072
        img = img.convert('RGB', (
            r + (1 - r) * s, g - g * s, bl - bl * s, 0,
            r - r * s, g + (1 - g) * s, bl - bl * s, 0,
            r - r * s, g - g * s, bl + (1 - bl) * s, 0))
    return img


def render_photo(source, target, orientation, crop=None, look=None):
    """Crop, resize and adjust `source` into a panel-sized PNG at `target`.

    `crop` is x/y/width/height in pixels of the upright (EXIF-rotated) image.
    Without it the photo is centre-cropped, never stretched.
    """
    size = canvas_size(orientation)
    with Image.open(source) as img:
        sideways = img.getexif().get(0x0112, 1) in (5, 6, 7, 8)
        full = img.size[::-1] if sideways else img.size
        if crop:
            # Decode big JPEGs at reduced scale: a 48 MP photo would
            # otherwise need ~150 MB on a Pi with 1 GB.
            shrink = min(crop['width'] / size[0], crop['height'] / size[1])
        else:
            shrink = min(full[0] / size[0], full[1] / size[1])
        if shrink > 1:
            img.draft('RGB', (int(img.width / shrink), int(img.height / shrink)))
        img = ImageOps.exif_transpose(img)
        if img.mode in ('RGBA', 'LA', 'P'):
            img = img.convert('RGBA')
            img = Image.alpha_composite(Image.new('RGBA', img.size, 'white'), img)
        img = img.convert('RGB')
    if crop:
        scale_x, scale_y = img.width / full[0], img.height / full[1]
        left = max(0, crop['x'] * scale_x)
        top = max(0, crop['y'] * scale_y)
        right = min(img.width, (crop['x'] + crop['width']) * scale_x)
        bottom = min(img.height, (crop['y'] + crop['height']) * scale_y)
        if right - left < 1 or bottom - top < 1:
            raise ValueError('The crop is outside the photo')
        img = img.crop((round(left), round(top), max(round(right), round(left) + 1),
                        max(round(bottom), round(top) + 1)))
    img = ImageOps.fit(img, size, Image.Resampling.LANCZOS)
    save_atomic(apply_look(img, look or IDENTITY_LOOK), target, 'PNG')


def make_thumb(source, target):
    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img).convert('RGB')
        img.thumbnail((THUMB_WIDTH, THUMB_WIDTH * 2), Image.Resampling.LANCZOS)
        save_atomic(img, target, 'JPEG', quality=82)


def overlay_widgets(img, orientation, widgets_config):
    img = img.convert('RGBA')
    for widget_type, config in widgets_config.items():
        widget_class = get_widget(widget_type)
        if not widget_class or not isinstance(config, dict) or not config.get('enabled'):
            continue
        try:
            widget = widget_class({**config, 'orientation': orientation})
            layer = widget.render(*img.size)
            if layer:
                x, y = widget.get_position_pixels(*img.size)
                x = max(0, min(x, img.width - layer.width))
                y = max(0, min(y, img.height - layer.height))
                img.paste(layer, (x, y), layer)
        except Exception as e:  # a broken widget must not stop the photo
            print(f"Error rendering widget '{widget_type}': {e}")
    return img.convert('RGB')


def compose(path, widgets_config):
    """The photo as it looks on the wall: upright, with widgets."""
    with Image.open(path) as src:
        img = ImageOps.exif_transpose(src).convert('RGB')
    orientation = 'portrait' if img.height > img.width else 'landscape'
    img = ImageOps.fit(img, canvas_size(orientation), Image.Resampling.LANCZOS)
    return overlay_widgets(img, orientation, widgets_config)


def panel_image(path, widgets_config):
    """`compose`, rotated to the panel's native landscape if needed."""
    img = compose(path, widgets_config)
    return img.rotate(90, expand=True) if img.height > img.width else img
