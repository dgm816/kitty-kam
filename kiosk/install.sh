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
here="$(cd "$(dirname "$0")" && pwd)"
config="$HOME/.config"

step() { printf '\n== %s\n' "$*"; }

step "Packages: Chromium, emoji font (the app's icons), automatic updates"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
  chromium fonts-noto-color-emoji unattended-upgrades curl

step "Automatic updates, including the Raspberry Pi archive"
sudo install -m 644 "$here/unattended-raspberrypi.conf" /etc/apt/apt.conf.d/51kiosk-unattended
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' |
  sudo tee /etc/apt/apt.conf.d/20auto-upgrades >/dev/null

step "System log in RAM"
sudo install -d /etc/systemd/journald.conf.d
sudo install -m 644 "$here/journald-volatile.conf" /etc/systemd/journald.conf.d/10-kiosk-volatile.conf
sudo rm -rf /var/log/journal
sudo systemctl restart systemd-journald

step "Boot straight to the desktop, logged in as $USER"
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
EOF

step "Desktop session: only the screen setup and the kiosk"
# This replaces the desktop's autostart (file manager, taskbar, keyring prompts).
cat >"$config/labwc/autostart" <<EOF
/usr/bin/kanshi &
$HOME/.local/bin/kitty-kiosk &
EOF

if ! curl -sf -m 5 "${url%/}/api/health" >/dev/null; then
  echo
  echo "Warning: ${url%/}/api/health did not answer. The kiosk will wait for it at boot."
fi

step "Done. Reboot to start the kiosk: sudo reboot"
