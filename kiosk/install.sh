#!/bin/bash
# Turn a fresh Raspberry Pi OS (desktop, 64-bit) into the Kitty Kam kiosk.
#
#   kiosk/install.sh http://<server>:8000/
#
# Run it on the Pi as the user that logs in to the desktop (not as root); it
# uses sudo for the system parts. Safe to run again. See docs/KIOSK.md.
#
# Optional settings, as environment variables:
#   KIOSK_OUTPUT  display connector (default DSI-2, the official touch display)
#   KIOSK_MODE    its native mode (default 1200x1920, the 10.1" panel)
#   KIOSK_ROTATE  0, 90, 180 or 270 (default 90: landscape in a SmartiPi case)
#   KIOSK_SCALE   default 1.5, so the app sees 1280x800, the size it is designed for
#   KIOSK_LANG    language for times and dates (default en_US: 12-hour clock; en_GB is 24-hour)
set -euo pipefail

url="${1:-}"
if [ -z "$url" ]; then
  echo "usage: $0 http://<server>:8000/" >&2
  exit 1
fi
if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as the desktop user, not root (it uses sudo where needed)." >&2
  exit 1
fi

output="${KIOSK_OUTPUT:-DSI-2}"
mode="${KIOSK_MODE:-1200x1920}"
rotate="${KIOSK_ROTATE:-90}"
scale="${KIOSK_SCALE:-1.5}"
lang="${KIOSK_LANG:-en_US}"
here="$(cd "$(dirname "$0")" && pwd)"
config="$HOME/.config"

step() { printf '\n== %s\n' "$*"; }

step "Packages: Chromium, emoji font (the app's icons), automatic updates"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
  chromium fonts-noto-color-emoji unattended-upgrades curl swaybg plymouth plymouth-themes \
  python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gtklayershell-0.1

step "Automatic updates, including the Raspberry Pi archive"
sudo install -m 644 "$here/unattended-raspberrypi.conf" /etc/apt/apt.conf.d/51kiosk-unattended
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' |
  sudo tee /etc/apt/apt.conf.d/20auto-upgrades >/dev/null

step "System log in RAM"
sudo install -d /etc/systemd/journald.conf.d
sudo install -m 644 "$here/journald-volatile.conf" /etc/systemd/journald.conf.d/10-kiosk-volatile.conf
sudo rm -rf /var/log/journal
sudo systemctl restart systemd-journald

step "Log in automatically as $USER at boot"
sudo raspi-config nonint do_boot_behaviour B4 >/dev/null 2>&1 || echo "(raspi-config not available, skipped)"

step "No on-screen keyboard"
sudo raspi-config nonint do_squeekboard S3 >/dev/null 2>&1 || echo "(raspi-config not available, skipped)"

step "Screen: $output rotated $rotate, scale $scale"
mkdir -p "$config/kanshi"
cat >"$config/kanshi/config" <<EOF
profile kiosk {
	output $output mode $mode transform $rotate scale $scale
}
EOF

step "Touch: real touch events on $output (not mouse emulation)"
mkdir -p "$config/labwc"
rc="$config/labwc/rc.xml"
if [ -f "$rc" ] && grep -q '<touch' "$rc"; then
  sed -i 's/mouseEmulation="yes"/mouseEmulation="no"/' "$rc"
  grep -q 'mouseEmulation=' "$rc" || sed -i 's|<touch |<touch mouseEmulation="no" |' "$rc"
elif [ -f "$rc" ]; then
  sed -i "s|</openbox_config>|\t<touch mapToOutput=\"$output\" mouseEmulation=\"no\"/>\n</openbox_config>|" "$rc"
else
  cat >"$rc" <<EOF
<?xml version="1.0"?>
<openbox_config xmlns="http://openbox.org/3.4/rc">
	<touch mapToOutput="$output" mouseEmulation="no"/>
</openbox_config>
EOF
fi

step "Invisible mouse pointer"
python3 "$here/blank-cursor.py" "$HOME/.local/share/icons/kiosk-blank"
envfile="$config/labwc/environment"
touch "$envfile"
sed -i '/^XCURSOR_THEME=/d; /^XCURSOR_SIZE=/d' "$envfile"
printf 'XCURSOR_THEME=kiosk-blank\nXCURSOR_SIZE=24\n' >>"$envfile"

step "Kiosk launcher, opening $url"
install -D -m 755 "$here/kitty-kiosk" "$HOME/.local/bin/kitty-kiosk"
cat >"$config/kitty-kiosk.env" <<EOF
# Address the kiosk opens: the server's direct LAN address, so no login.
KIOSK_URL=$url
# Language the app formats times and dates in (en_US: 12-hour clock).
KIOSK_LANG=$lang
EOF

step "Backlight helper (the app dims the real backlight through it)"
install -D -m 755 "$here/kitty-backlight" "$HOME/.local/bin/kitty-backlight"
install -D -m 644 "$here/kitty-backlight.service" "$config/systemd/user/kitty-backlight.service"
systemctl --user daemon-reload 2>/dev/null || true
if ! systemctl --user enable kitty-backlight.service 2>/dev/null; then
  # No user session bus (e.g. over SSH before the first desktop login): enable it by hand.
  mkdir -p "$config/systemd/user/default.target.wants"
  ln -sf "$config/systemd/user/kitty-backlight.service" "$config/systemd/user/default.target.wants/"
fi
systemctl --user restart kitty-backlight.service 2>/dev/null || true
# Let the app's page call the helper on 127.0.0.1 without Chromium asking for
# permission (Local Network Access); nobody can answer a prompt on a kiosk.
origin="$(python3 -c 'import sys, urllib.parse as u; p = u.urlsplit(sys.argv[1]); print(f"{p.scheme}://{p.netloc}")' "$url")"
sudo install -d /etc/chromium/policies/managed
printf '{\n  "LocalNetworkAccessAllowedForUrls": ["%s"]\n}\n' "$origin" |
  sudo tee /etc/chromium/policies/managed/kitty-kiosk.json >/dev/null

step "Kiosk session: only the screen setup and the kiosk, no desktop"
# Raspberry Pi's session merges the desktop's autostart into ours; this one doesn't.
sudo install -m 755 "$here/kitty-kiosk-session" /usr/local/bin/kitty-kiosk-session
sudo install -m 644 "$here/kitty-kiosk.desktop" /usr/share/wayland-sessions/kitty-kiosk.desktop
sudo sed -i 's/^#\?autologin-session=.*/autologin-session=kitty-kiosk/; s/^#\?user-session=.*/user-session=kitty-kiosk/' \
  /etc/lightdm/lightdm.conf
install -D -m 644 "$here/splash/splash.png" "$HOME/.local/share/kitty-kiosk/splash.png"
install -D -m 755 "$here/kitty-splash" "$HOME/.local/bin/kitty-splash"
# Rotate first, then the startup screen: kitty-splash on top of everything until the app
# has drawn (it then fades out), and the same picture as the background behind it.
cat >"$config/labwc/autostart" <<EOF
/usr/bin/kanshi &
/usr/bin/swaybg -c '#0b0d12' -i $HOME/.local/share/kitty-kiosk/splash.png -m fill &
$HOME/.local/bin/kitty-splash &
$HOME/.local/bin/kitty-kiosk &
EOF

step "Startup screen: Kitty Kam boot splash, no rainbow, no boot text"
theme=/usr/share/plymouth/themes/kitty-kam
sudo install -d "$theme"
sudo install -m 644 "$here/plymouth/kitty-kam.plymouth" "$here/splash/paw.png" "$here/splash/title.png" "$theme/"
# The splash is drawn before the screen is rotated, so it turns the artwork itself, and
# Plymouth turns the opposite way to the session.
sed "s/^turn = TURN;/turn = $(((360 - rotate) % 360));/" "$here/plymouth/kitty-kam.script" |
  sudo tee "$theme/kitty-kam.script" >/dev/null
# Plymouth doubles everything on a high-density panel like this one; draw at 1:1.
printf '[Daemon]\nTheme=kitty-kam\nDeviceScale=1\n' | sudo tee /etc/plymouth/plymouthd.conf >/dev/null
sudo plymouth-set-default-theme -R kitty-kam
fw=/boot/firmware
grep -q '^disable_splash=1' "$fw/config.txt" || printf '\n[all]\ndisable_splash=1\n' | sudo tee -a "$fw/config.txt" >/dev/null
for opt in quiet splash logo.nologo vt.global_cursor_default=0 loglevel=3; do
  grep -qw -- "$opt" "$fw/cmdline.txt" || sudo sed -i "1 s/\$/ $opt/" "$fw/cmdline.txt"
done

if ! curl -sf -m 5 "${url%/}/api/health" >/dev/null; then
  echo
  echo "Warning: ${url%/}/api/health did not answer. The kiosk will wait for it at boot."
fi

step "Done. Reboot to start the kiosk: sudo reboot"
