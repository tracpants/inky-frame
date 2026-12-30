# CLAUDE.md

Flask app that runs a Pimoroni Inky Impression 7.3" photo frame on a Raspberry Pi. User docs, setup and deploy: `README.md`.

## Where things are

- `app.py`: routes, input checks, host PIN. `GUEST_ENDPOINTS` lists everything reachable without the PIN; a test walks all routes against it.
- `frame.py`: settings, library order, and `tick()`, which decides what to draw. One thread does all drawing; routes only queue.
- `party.py`: guest photo album. `cards.py`: draws the Polaroid cards. `imaging.py`: crop, colour, thumbnails, panel image.
- `eink.py`: the 7-ink preview and suitability check. Limits were set against real photos; recheck them if you change any.
- `frames.py`: New Year party frames, their dates and layout. Artwork in `static/frames/` comes from `tools/make_frames.py`, in pure panel inks so it is never dithered.
- `widgets/`: overlays (date). `static/`, `templates/`: plain JS and CSS, no build step.

## Rules

- Data is in `DATA_DIR`: `config.json`, `photos/` (panel-sized), `originals/`, `edits/`, `thumbs/`, `party/`. New config keys go in `DEFAULTS`; unknown keys are dropped, old files must keep loading.
- Run one gunicorn worker: the drawing thread and party album live in memory.
- iOS Safari ignores canvas filters, so colour changes are made on the server. `apply_look` must match the CSS preview.
- Portrait images turn 90 degrees CCW for the panel. A redraw takes up to 45 seconds.
- The Pi has 1 GB of RAM: open big JPEGs with `draft()`.

## Test

`pip install -r requirements-dev.txt && python -m pytest`. Set `INKY_NO_THREAD=1` to import `app` without the drawing thread. CI also builds the image.
