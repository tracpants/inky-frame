"""How a photo will look on the panel: a 7-ink preview and a suitability check."""

from PIL import Image, ImageFilter, ImageStat

import imaging

# From inky's AC073TC1A driver. QUANTISE is what it dithers with (saturation 0.5);
# INKS is how the inks really look, which is duller than a phone screen.
QUANTISE = [(0, 0, 0), (236, 248, 255), (1, 189, 38), (13, 23, 226), (250, 40, 17), (255, 255, 34), (247, 130, 22)]
INKS = [(0, 0, 0), (217, 242, 255), (3, 124, 76), (27, 46, 198), (245, 80, 34), (255, 255, 68), (239, 121, 44)]

# Set against the photos on the frame in December 2026
DARK_MEAN, DARK_SHARE = 78, .48
BRIGHT_MEAN = 205
FLAT_SPREAD = 125
SOFT_DETAIL = 45
MIN_CROP_WIDTH = 360


def _flat(colours):
    values = [v for colour in colours for v in colour]
    return values + list(colours[0]) * (256 - len(colours))


def dither(img):
    """`img` in the exact colours the driver uses, so the panel shows it dot for dot."""
    palette = Image.new('P', (1, 1))
    palette.putpalette(_flat(QUANTISE))
    return img.convert('RGB').quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)


def preview(img):
    """`img` as the inks really look, as a small palette image."""
    out = dither(img)
    out.putpalette(_flat(INKS))
    return out


def _tones(histogram):
    """Average level, share of near-black, and the 5-95% range of a grey histogram."""
    total, seen, low, high = sum(histogram), 0, None, 255
    for level, count in enumerate(histogram):
        seen += count
        if low is None and seen >= total * .05:
            low = level
        if seen >= total * .95:
            high = level
            break
    return {'mean': sum(i * n for i, n in enumerate(histogram)) / total,
            'dark': sum(histogram[:50]) / total, 'spread': high - low}


def _misses(t, margin=0):
    """How far each tone is past its limit; all zero is good. `margin` asks for a bit to spare."""
    return {
        'dark': max(0, DARK_MEAN + margin - t['mean']) / 50 + max(0, t['dark'] - DARK_SHARE + margin / 200) * 2,
        'bright': max(0, t['mean'] - BRIGHT_MEAN + margin) / 50,
        'flat': max(0, FLAT_SPREAD + margin - t['spread']) / 50,
    }


def _detail(img):
    edges = img.convert('L').filter(ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), 1, 128))
    return ImageStat.Stat(edges.crop((2, 2, img.width - 2, img.height - 2))).var[0]


def _suggest(img, look):
    """The smallest brightness and contrast change that clears the tone problems, or gets closest."""
    # Work on the grey histogram: trying a few hundred looks on pixels is too slow on a Pi
    histogram = imaging.apply_look(img, {**imaging.IDENTITY_LOOK, 'saturation': look['saturation']}).convert('L').histogram()
    best = None
    for brightness in range(60, 151, 5):
        for contrast in range(100, 201, 10):
            shifted = [0] * 256
            for level, count in enumerate(histogram):
                if count:
                    shifted[imaging.tone(level, brightness / 100, contrast / 100)] += count
            miss = sum(_misses(_tones(shifted), margin=5).values())
            change = abs(brightness - look['brightness']) + abs(contrast - look['contrast']) / 2
            if best is None or (miss, change) < best[0]:
                best = (miss, change), brightness, contrast
    return {**look, 'brightness': best[1], 'contrast': best[2]}


def check(img, look=None, crop_width=None):
    """Notes on how `img` (cropped, before `look`) will come out, and a better look if there is one."""
    look = look or imaging.IDENTITY_LOOK
    img = img.convert('RGB')
    final = imaging.apply_look(img, look)
    misses, notes, tone_problem = _misses(_tones(final.convert('L').histogram())), [], True
    if misses['dark']:
        notes.append('Quite dark. Shadows will turn into solid black.')
    elif misses['bright']:
        notes.append('Very bright. Pale areas will wash out to white.')
    elif misses['flat']:
        notes.append('Low contrast. It may look flat and grainy.')
    else:
        tone_problem = False
    if crop_width and crop_width < MIN_CROP_WIDTH:
        notes.append('Low resolution. Use a bigger photo or crop less.')
    elif _detail(img) < SOFT_DETAIL:
        notes.append('Soft or blurry. Fine for a mood shot, but faces may be hard to make out.')
    fix = _suggest(img, look) if tone_problem else None
    return {'notes': notes, 'fix': fix if fix != look else None}, preview(final)
