"""Party frames: where the photo and note sit in each piece of artwork.

The artwork is in static/frames, drawn by tools/make_frames.py. Sizes are panel
pixels on the 480x800 card. The guest page uses the same numbers, so what guests
see while typing is what the frame shows.
"""

from datetime import datetime
from pathlib import Path

ART = Path(__file__).parent / 'static' / 'frames'
YEAR = '2027'
FIRST, MIDNIGHT, LAST = datetime(2026, 12, 26), datetime(2027, 1, 1), datetime(2027, 1, 4)

BLACK, WHITE = 0, 1      # ink numbers, as in eink.QUANTISE

# photo and note are x, y, width, height. `turn` is degrees clockwise about `pivot`.
FRAMES = {
    'cutouts': {'title': 'Cut-outs', 'photo': (14, 180, 452, 436), 'note': (60, 622, 360, 166), 'ink': BLACK, 'size': 56},
    'harbour': {'title': 'Harbour', 'photo': (58, 63, 364, 410), 'note': (62, 476, 356, 112), 'ink': BLACK, 'size': 46,
                'turn': 3, 'pivot': (240, 326)},
    'deco': {'title': 'Deco', 'photo': (58, 150, 364, 440), 'note': (84, 640, 312, 152), 'ink': WHITE, 'size': 50,
             'shape': 'arch'},
    'countdown': {'title': 'Countdown', 'photo': (68, 90, 344, 344), 'note': (34, 528, 412, 210), 'ink': WHITE, 'size': 62,
                  'shape': 'circle'},
}


def label(now):
    """'NYE' until midnight, then the year. None outside the New Year season: plain Polaroids then."""
    when = datetime.fromtimestamp(now)
    if not FIRST <= when < LAST:
        return None
    return 'NYE' if when < MIDNIGHT else YEAR
