"""What gets drawn, and when."""

import json
import threading

from conftest import make_image
from frame import Frame, NoDisplay

HOUR = 3600


def start(frame, **settings):
    frame.update(cycle_enabled=True, cycle_interval=HOUR, **settings)
    return frame.tick()


def test_changes_on_schedule_and_wraps(frame, clock):
    assert start(frame) == 'a.png'
    assert frame.tick() is None
    seen = []
    for _ in range(3):
        clock.t += HOUR
        seen.append(frame.tick())
    assert seen == ['b.png', 'c.png', 'a.png']


def test_nothing_changes_when_cycling_is_off(frame, clock):
    clock.t += 100 * HOUR
    assert frame.tick() is None


def test_restart_resumes_where_it_was(frame, clock, drawn, tmp_path):
    start(frame)
    clock.t += HOUR
    frame.tick()
    again = Frame(tmp_path, draw=drawn.append, now=clock)
    assert again.tick() is None         # no pointless redraw
    clock.t += HOUR
    assert again.tick() == 'c.png'


def test_config_from_the_old_version_is_kept(tmp_path, clock, drawn, frame):
    frame.config_file.write_text(json.dumps({
        'current_photo': 'b.png', 'cycle_enabled': True, 'cycle_interval': 10800,
        'orientation': 'portrait', 'photo_order': [],
        'widgets': {'date': {'enabled': False, 'position': {'preset': 'center_bottom', 'x': 39},
                             'style': {'style': 'clean', 'font_size': 37}}}}))
    f = Frame(tmp_path, draw=drawn.append, now=clock)
    assert f.tick() is None
    assert f.status()['settings']['cycle_interval'] == 10800
    clock.t += 10800
    assert f.tick() in ('a.png', 'c.png')


def test_quiet_hours_hold_changes_but_not_taps(frame, clock):
    clock.at(5, 21, 30)
    start(frame, quiet_hours={'enabled': True, 'start': '22:00', 'end': '07:00'})
    clock.at(5, 23)
    assert frame.tick() is None and frame.status()['quiet_now']
    clock.at(6, 6, 59)
    assert frame.tick() is None
    frame.step('next')
    assert frame.tick() == 'b.png'
    clock.at(6, 8)
    assert frame.tick() == 'c.png'


def test_next_and_previous(frame):
    start(frame)
    assert frame.step('next') == 'b.png'
    frame.tick()
    frame.step('next')
    frame.tick()
    assert frame.step('previous') == 'b.png'
    frame.tick()
    assert frame.step('previous') == 'a.png'
    frame.tick()
    assert frame.step('next') == 'b.png'


def test_tap_restarts_the_interval(frame, clock):
    start(frame)
    clock.t += HOUR - 10
    frame.show('c.png')
    assert frame.tick() == 'c.png'
    clock.t += 20
    assert frame.tick() is None


def test_play_next_is_used_once(frame, clock):
    start(frame)
    frame.update(up_next='c.png')
    assert frame.status()['next'] == 'c.png'
    clock.t += HOUR
    assert frame.tick() == 'c.png'
    assert frame.config()['up_next'] is None


def test_shuffle_shows_everything_once_and_matches_next(frame, clock):
    seen = [start(frame, shuffle=True)]
    for _ in range(2):
        promised = frame.status()['next']
        clock.t += HOUR
        seen.append(frame.tick())
        assert seen[-1] == promised
    assert sorted(seen) == ['a.png', 'b.png', 'c.png']


def test_failed_draw_is_reported_and_not_retried_at_once(frame, clock):
    def broken(_):
        raise RuntimeError('No EEPROM detected')
    frame._draw = broken
    start(frame)
    status = frame.status()
    assert status['error'] == 'No EEPROM detected'
    assert status['current'] is None and status['drawing'] is None


def test_failed_change_keeps_current_and_waits(frame, clock):
    start(frame)
    frame._draw = lambda _: 1 / 0
    clock.t += HOUR
    frame.tick()
    assert frame.status()['current'] == 'a.png'
    assert frame.tick() is None


def test_no_display_library(frame):
    def missing(_):
        raise NoDisplay()
    frame._draw = missing
    assert start(frame) == 'a.png'
    assert frame.status()['has_display'] is False


def test_date_is_refreshed_after_midnight(frame, clock, drawn):
    clock.at(5, 23, 50)
    frame.update(widgets={'date': {'enabled': True, 'position': {}, 'style': {}}})
    frame.show('a.png')
    frame.tick()
    assert frame.tick() is None
    clock.at(6, 0, 1)
    assert frame.tick() == 'a.png'
    assert frame.tick() is None and len(drawn) == 2
    assert frame.config()['history'] == []


def test_deleting_the_current_photo_carries_on_from_there(frame, clock):
    start(frame)
    clock.t += HOUR
    frame.tick()                        # b
    frame.delete('b.png')
    assert frame.tick() == 'c.png'


def test_deleting_everything(frame):
    start(frame)
    for n in 'abc':
        frame.delete(f'{n}.png')
    assert frame.tick() is None
    assert frame.status()['photos'] == []


def test_panel_gets_native_size(frame, drawn):
    start(frame)
    assert drawn[0].size == (800, 480)


def test_state_is_readable_while_drawing(frame):
    entered, release = threading.Event(), threading.Event()

    def slow(_):
        entered.set()
        release.wait(5)
    frame._draw = slow
    frame.show('b.png')
    t = threading.Thread(target=frame.tick)
    t.start()
    assert entered.wait(5)
    assert frame.status()['drawing'] == 'b.png'
    frame.update(shuffle=True)          # a setting saved mid-draw is not lost
    release.set()
    t.join(5)
    assert frame.config()['shuffle'] is True and frame.config()['current_photo'] == 'b.png'


def test_corrupt_config_uses_defaults(frame):
    frame.config_file.write_text('{nope')
    assert frame.config()['cycle_interval'] == 3600


def test_unordered_photos_come_last(frame):
    (frame.photos_dir / 'z.png').write_bytes(make_image())
    assert frame.names() == ['a.png', 'b.png', 'c.png', 'z.png']
