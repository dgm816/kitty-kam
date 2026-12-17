# The kitchen kiosk

A Raspberry Pi 5 with the official 10.1" touch display that boots like an appliance: a Kitty Kam startup screen
with a pulsing paw, then the app, full screen, with no desktop, pointer or keyboard. Everything the Pi needs is in `kiosk/`, and `kiosk/install.sh` sets it up.

## Hardware

- **Raspberry Pi 5.** 8 GB was used; the kiosk itself needs far less.
- **Raspberry Pi Touch Display 2, 10.1"** (1200x1920, portrait natively). It needs a Pi 5 or a Compute
  Module, because it uses the 4-lane DSI connector. It is powered from the Pi's GPIO: **red to pin 2,
  black to pin 6**. Reversing them can damage the display.
- **The official 27 W USB-C supply (5 V, 5 A)**, or a UPS that can deliver 5 V at 5 A. Most USB-C chargers,
  including large laptop ones, give a Pi only 5 V at 3 A (their extra power comes at 9 V and up, which the
  Pi doesn't use). The Pi then reports undervoltage and slows down, and undervoltage corrupts SD cards. To
  check: `vcgencmd get_throttled` should print `throttled=0x0`.
- A case. A SmartiPi Touch Pro 3 was used; in it the screen is rotated 90 degrees (the default below).
- A good SD card (A2, or an "endurance" card), and a **spare** with a clone of the finished setup.

## Install

1. In Raspberry Pi Imager, write **Raspberry Pi OS (64-bit)**, the normal desktop edition (not Lite, which
   lacks the display, touch and rotation support; not Full, which only adds apps). In its settings, set the
   hostname, your user, Wi-Fi if there's no cable, the **time zone** (the dimmed screen shows the date and
   time) and SSH with your public key.
2. Connect the display before the first boot. Boot, then update everything, including the bootloader:
   ```sh
   sudo apt update && sudo apt full-upgrade -y
   sudo rpi-eeprom-update -a
   sudo reboot
   ```
3. Get the kiosk files onto the Pi and run the installer as your own user (it asks for sudo where needed):
   ```sh
   git clone https://github.com/dgm816/kitty-kam.git
   kitty-kam/kiosk/install.sh http://<server>:8000/
   sudo reboot
   ```
   Use the server's **direct** LAN address, not the https name: direct LAN connections need no login, and
   anything through the proxy does (see [LIMITATIONS.md](LIMITATIONS.md)).

The installer is safe to run again, for example to change the address. Optional settings, given as
environment variables before the command:

| Variable | Default | What it does |
|---|---|---|
| `KIOSK_ROTATE` | `90` | Screen rotation: `0`, `90`, `180` or `270`. Use `270` if the picture is upside down. The boot splash turns with it |
| `KIOSK_SCALE` | `1.5` | 1920x1200 at 1.5 is 1280x800, the size the app is designed for |
| `KIOSK_LANG` | `en_US` | Language for times and dates: `en_US` is a 12-hour clock, `en_GB` a 24-hour one |
| `KIOSK_OUTPUT` | `DSI-2` | Display connector (`wlr-randr` lists them) |
| `KIOSK_MODE` | `1200x1920` | The panel's native mode |

## What the installer changes

| What | Where | Why |
|---|---|---|
| Chromium, emoji font, unattended-upgrades | packages | The app's icons are emoji; without the font they are empty boxes |
| Updates from Debian security and the Raspberry Pi archive | `/etc/apt/apt.conf.d/51kiosk-unattended` | Chromium comes from the Raspberry Pi archive. Nothing reboots on its own |
| System log in RAM | `/etc/systemd/journald.conf.d/10-kiosk-volatile.conf` | Fewer SD card writes. The log is lost at reboot |
| Autologin, no on-screen keyboard | `raspi-config` | No typing on the kiosk |
| Rotation and scale | `~/.config/kanshi/config` | Landscape; touch follows the rotation |
| Real touch, not mouse emulation | `~/.config/labwc/rc.xml` | Swipes scroll instead of dragging |
| Invisible pointer | `~/.local/share/icons/kiosk-blank`, `~/.config/labwc/environment` | labwc has no setting to hide it |
| A kiosk session that logs in automatically | `/usr/local/bin/kitty-kiosk-session`, `/usr/share/wayland-sessions/kitty-kiosk.desktop`, `/etc/lightdm/lightdm.conf` | Raspberry Pi's own session also runs the desktop (wallpaper, icons, taskbar) behind the app; this one doesn't |
| The session starts kanshi, the startup screen and the launcher | `~/.config/labwc/autostart` | Nothing else runs |
| Startup screen over Chromium | `~/.local/bin/kitty-splash` (GTK, layer shell) | Hides Chromium's empty first frame, then fades out |
| Boot splash | Plymouth theme `kitty-kam` in `/usr/share/plymouth/themes/` | The pulsing paw instead of the Raspberry Pi logo |
| No rainbow square, no boot text or cursor | `disable_splash=1` in `config.txt`; `logo.nologo vt.global_cursor_default=0 loglevel=3` in `cmdline.txt` | Looks like an appliance |
| Launcher and its address | `~/.local/bin/kitty-kiosk`, `~/.config/kitty-kiosk.env` | See below |
| Backlight helper | `~/.local/bin/kitty-backlight`, user service `kitty-backlight` | Real dimming, see below |
| Chromium policy | `/etc/chromium/policies/managed/kitty-kiosk.json` | Lets the app call the helper without a permission prompt |

The launcher waits until the server answers `/api/health`, so a boot while the server is down doesn't end on
an error page. It then starts Chromium in kiosk mode and starts it again a few seconds after it exits or
crashes. It marks the last run as clean first, so there is never a "restore pages?" bubble after a power cut.
Chromium's flags turn off pinch zoom and swipe-back, and its disk cache lives in RAM.

Once the app is loaded, it looks after itself. It reloads when a new version is deployed (it watches
`/api/health`) and reconnects live video on its own.

## Startup screen

From power-on the screen goes: black, the **boot splash** (the paw pulsing above "Kitty Kam", from Plymouth),
then the same picture, still, until the app is on screen, when it **fades out** over half a second to reveal it.
LightDM keeps the boot splash up while it hands over, and the pictures line up, so it reads as one startup screen.
There is one brief black frame at that hand-over: the window manager's first frame, before anything is drawn.

The still picture is two layers. `kitty-splash` shows it on the overlay layer, above every window, so Chromium
opens underneath and its empty first frame (white, or grey in dark mode; no flag changes it) is never seen. The
app reports its brightness to the backlight helper as soon as it has drawn, and on that first report the helper
signals `kitty-splash` (`SIGUSR1`, through `$XDG_RUNTIME_DIR/kitty-splash.pid`) to fade out. If the app never
comes, `kitty-splash` gives way after 2 minutes to the same picture as the session background (`swaybg`), so
nothing changes on screen and nothing is stuck. The app's page is dark from its first frame as well.

The boot splash runs before the session rotates the screen, so it turns its artwork itself, by `KIOSK_ROTATE`.
If it is ever upside down while the app is the right way up, the fix is in `turn` in
`/usr/share/plymouth/themes/kitty-kam/kitty-kam.script` (then `sudo update-initramfs -u`), and in the installer.

The artwork (`kiosk/splash/`) is rendered from the app's paw icon by `scripts/make-splash.sh`.

## Backlight

The app dims the picture with a dark overlay. On the kiosk it also dims the screen's real backlight: the
launcher opens the app with `?backlight=1`, and the app then tells a small helper on the Pi
(`kitty-backlight`, a systemd user service listening only on `127.0.0.1:8765`) what level it wants. Awake is
full brightness; dimmed is 25% by day and the panel's lowest setting at night (the app's night window). The
lowest setting is never off, so the clock stays readable, and touch works at any brightness. These levels are
fixed in `frontend/src/lib/backlight.ts` for now.

The helper only accepts requests from the app's address (the origin of `KIOSK_URL`), fades over a second, and
starts at full brightness. The app repeats its level every minute; if the helper hears nothing for 5 minutes
it goes back to full brightness, so a crashed or stuck page is never hidden behind a dark screen.

Chromium 156 lets a page on the LAN call the Pi itself without asking; the policy file pre-approves the app's
address in case a later version starts asking (Local Network Access).

Swap on Raspberry Pi OS is already in RAM (zram), and the root filesystem is already mounted `noatime`.

## Day to day

- **Getting out of the kiosk:** SSH in, or plug in a USB keyboard and press Alt+F4. The launcher brings
  Chromium back a few seconds later.
- **The normal desktop instead:** set `autologin-session=rpd-labwc` in `/etc/lightdm/lightdm.conf` and reboot;
  `kitty-kiosk` puts it back.
- **Changing the address or the clock:** edit `KIOSK_URL` or `KIOSK_LANG` in `~/.config/kitty-kiosk.env`, then
  restart the launcher (or reboot). Restart the backlight helper too after changing the address:
  `systemctl --user restart kitty-backlight`.
- **Power button:** one press of the Pi's button shuts it down cleanly (there is no desktop to catch it).
- **Screenshot over SSH:**
  `XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 grim /tmp/shot.png` (`sudo apt install grim`).
- **Health:** `vcgencmd get_throttled` (want `0x0`), `journalctl -b`, and for the backlight helper
  `journalctl --user-unit kitty-backlight`.
- **Backlight by hand:** `cat /sys/class/backlight/*/brightness` (0 to 31). Your user can write it.

## Read-only filesystem

Not used, on purpose. Raspberry Pi OS can make the SD card read-only (`raspi-config`, Performance, Overlay File
System), but every update or settings change then means turning it off, rebooting, changing things and turning
it back on, and automatic updates are lost at every reboot. The things that actually ruin SD cards are
undervoltage and sudden power loss, so the setup fixes those first (a proper supply, the log in RAM), and a
cloned spare card covers the rest. Once the kiosk has run for weeks without changes, the overlay can be turned
on with `sudo raspi-config nonint do_overlayfs 0`.
