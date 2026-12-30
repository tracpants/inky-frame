# Inky Frame

A web-based photo frame controller for the Pimoroni Inky Impression 7.3" e-ink display on Raspberry Pi.

## Features

- **Made for phones**: add several photos at once, crop, adjust, reorder, or choose what plays next. Use Share > Add to Home Screen to open it like an app.
- **E-ink check**: warns about photos that will look poor on the panel, suggests a fix, and previews the 7 inks.
- **Rotation**: on a timer, in order or shuffled, with quiet hours. Carries on where it was after a restart.
- **Date overlay**: six positions, three styles, refreshed after midnight.
- **Party mode**: guests on your Wi-Fi add a photo and a note at `/party`; the frame shows them as Polaroids, then goes back to your photos. Around New Year they pick from four party frames, or get a surprise one, which change from NYE to the year at midnight.
- **Host PIN**: optional, needed for party mode. Without the PIN, people can only reach the guest page.

## Hardware Requirements

- Raspberry Pi 3B+ or newer (any 40-pin header model)
- Pimoroni Inky Impression 7.3" display
- SD card with Raspberry Pi OS (Bookworm or later recommended)

## Quick Start

### On Raspberry Pi

1. **Enable SPI and I2C:**
   ```bash
   sudo raspi-config nonint do_spi 0
   sudo raspi-config nonint do_i2c 0
   ```

2. **Add SPI overlay** (edit `/boot/firmware/config.txt`):
   ```
   dtoverlay=spi0-0cs
   ```

3. **Reboot:**
   ```bash
   sudo reboot
   ```

4. **Clone and run:**
   ```bash
   git clone <repo-url> inky-frame
   cd inky-frame
   docker compose -f docker-compose.yml -f docker-compose.pi.yml up -d
   ```

5. **Access the UI:**
   Open `http://<pi-ip>:5001` in your browser

### For Development (without hardware)

```bash
docker compose up
```

The web UI will work without the display - you'll see "dev mode" messages when trying to update the display.

## Configuration

### Data Persistence

Photos and settings are stored in a Docker volume (`inky-frame_inky-data`). To backup:

```bash
docker run --rm -v inky-frame_inky-data:/data -v $(pwd):/backup alpine tar czf /backup/inky-backup.tar.gz /data
```

## Updating the frame

From your computer, with SSH key access to the Pi and the repo cloned at `~/inky-frame` there:

```bash
echo 'user@pi-address' > .deploy-host   # once
./deploy.sh
```

It builds `origin/master` on the Pi, waits for the new version to answer, and goes back to the previous image if it does not. The running version is at the bottom of Settings.

## Display Notes

- **Refresh time:** 25 to 45 seconds per update
- **Colors:** 7 colors with automatic dithering
- **Temperature:** Best results between 15-35°C

## Troubleshooting

### "No EEPROM detected"
Ensure SPI and I2C are enabled and the display is properly connected.

### Display not updating
Check container logs: `docker logs inky-frame`

### Permission errors
The Pi container needs privileged access for GPIO. Ensure you're using the `docker-compose.pi.yml` override.

## Development

Run the test suite locally (no hardware or Docker needed):

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tests run against a temporary data directory, so they never touch real photos. The same suite plus a Docker build runs in GitHub Actions on every push and pull request.

## Fonts and libraries

Caveat and Noto Emoji (SIL Open Font License, in `static/fonts/`), Cropper.js (MIT).

## License

MIT
