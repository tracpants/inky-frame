"""Party cards: a guest's photo as a Polaroid with their handwritten note."""

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

import imaging

FONTS = Path(__file__).parent / 'static' / 'fonts'
SIZE = imaging.canvas_size('portrait')
MARGIN = 18
INK = (20, 24, 60)
# Joiners and skin tones: the emoji font is one colour, so the plain emoji stands in
SKIP = {0x200D, 0xFE0E, 0xFE0F, *range(0x1F3FB, 0x1F400)}
PARTY_LOOK = {'brightness': 106, 'contrast': 112, 'saturation': 130}   # dim rooms, muted inks


@lru_cache(maxsize=64)
def _font(name, size):
    font = ImageFont.truetype(str(FONTS / name), size)
    font.set_variation_by_axes([700])
    return font


@lru_cache(maxsize=4096)
def _font_name(char):
    """Which font has this character, or None."""
    for name in ('Caveat.ttf', 'NotoEmoji.ttf'):
        font = _font(name, 32)
        if char == ' ' or bytes(font.getmask(char)) != bytes(font.getmask('\U0010ffff')):
            return name
    return None


def clean_text(text, limit):
    """Collapse whitespace and drop invisible characters the fonts can't use."""
    text = ' '.join(str(text or '').split())
    return ''.join(c for c in text if ord(c) not in SKIP and c.isprintable())[:limit].strip()


def unprintable(text):
    return ''.join(dict.fromkeys(c for c in text if _font_name(c) is None))


def _runs(text, size):
    """Split text into (piece, font) runs; emoji are drawn a little smaller."""
    runs = []
    for char in text:
        name = _font_name(char) or 'Caveat.ttf'
        if runs and runs[-1][1] == name:
            runs[-1][0] += char
        else:
            runs.append([char, name])
    return [(piece, _font(name, size if name == 'Caveat.ttf' else round(size * .72)))
            for piece, name in runs]


def _width(text, size):
    return sum(font.getlength(piece) for piece, font in _runs(text, size))


def _wrap(text, size, width):
    """Lines that fit `width`, or None if a single word is too long."""
    lines, line = [], ''
    for word in text.split():
        longer = f'{line} {word}'.strip()
        if _width(longer, size) <= width:
            line = longer
            continue
        if line:
            lines.append(line)
        line = word
        if _width(word, size) > width:
            return None
    return lines + [line] if line else lines


def _chop(text, size, width):
    """Break words that are too long for a line on their own."""
    words = []
    for word in text.split():
        piece = ''
        for char in word:
            if _width(piece + char, size) > width:
                words.append(piece)
                piece = ''
            piece += char
        words.append(piece)
    return ' '.join(words)


def _fit(text, width, height, largest, smallest=24):
    for size in range(largest, smallest, -2):
        lines = _wrap(text, size, width)
        if lines is not None and len(lines) * size * .95 <= height:
            return lines, size
    lines = _wrap(_chop(text, smallest, width), smallest, width)
    return lines[:max(1, int(height / (smallest * .95)))], smallest


def _write(draw, line, size, x, baseline):
    for piece, font in _runs(line, size):
        draw.text((x, baseline), piece, fill=INK, font=font, anchor='ls')
        x += font.getlength(piece)


def render_card(source, target, note='', name=''):
    width = SIZE[0] - 2 * MARGIN
    with Image.open(source) as img:
        shrink = min(img.size) / 700
        if shrink > 1:
            img.draft('RGB', (int(img.width / shrink), int(img.height / shrink)))
        img = ImageOps.exif_transpose(img).convert('RGB')
    # Keep the guest's own shape between 4:3 and tall portrait, so group shots aren't cropped
    tallest = 590 if note or name else SIZE[1] - 2 * MARGIN - 60
    height = max(round(width * .75), min(tallest, round(width * img.height / img.width)))
    img = ImageOps.fit(img, (width, height), Image.Resampling.LANCZOS, centering=(.5, .4))
    img = ImageOps.autocontrast(img, cutoff=.5, preserve_tone=True)
    img = imaging.apply_look(img, PARTY_LOOK)

    card = Image.new('RGB', SIZE, 'white')
    space = SIZE[1] - height - MARGIN
    top = MARGIN if note or name else (SIZE[1] - height) // 2
    card.paste(img, (MARGIN, top))
    draw = ImageDraw.Draw(card)
    name_size = 38 if name else 0
    if note:
        room = space - name_size - 34
        lines, size = _fit(note, width - 12, room, 76)
        step = size * .95
        y = MARGIN + height + 12 + (room - len(lines) * step) / 2 + size * .74
        for line in lines:
            _write(draw, line, size, (SIZE[0] - _width(line, size)) / 2, y)
            y += step
    if name:
        text = f'– {name}' if note else name
        lines, size = _fit(text, width - 12, name_size if note else 90, 40 if note else 84)
        line = lines[0]
        x = SIZE[0] - MARGIN - 8 - _width(line, size) if note else (SIZE[0] - _width(line, size)) / 2
        _write(draw, line, size, x, SIZE[1] - 22 if note else MARGIN + height + space / 2 + size * .2)
    imaging.save_atomic(card, target, 'PNG')
