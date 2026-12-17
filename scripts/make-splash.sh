#!/usr/bin/env bash
# Render the kiosk's startup screen from the app's paw icon, using headless Chrome.
# Only needed when the artwork changes; the PNGs are committed in kiosk/splash/.
#
#   splash.png  1920x1200, the whole screen (the session background while the app loads)
#   paw.png     1000x1000, transparent: the paw alone (the boot splash pulses it)
#   title.png   1000x1000, transparent: the "Kitty Kam" wordmark alone
#
# paw.png and title.png share one square canvas and sit centred on the screen, exactly as
# in splash.png, so the boot splash and the background line up. Square, so the boot splash
# can rotate them for the portrait-native panel without clipping.
set -euo pipefail

cd "$(dirname "$0")/.."
out="$PWD/kiosk/splash"
CHROME="${CHROME:-google-chrome}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$out"

BG="#0b0d12"     # the app's --bg, so the hand-over to the app doesn't flash
PAW="#ffb454"    # the app's --accent
TEXT="#e9ecf3"   # the app's --text

paw_svg="<svg xmlns='http://www.w3.org/2000/svg' viewBox='100 128 312 328'><g fill='$PAW'>
<path d='M256 296c-58 0-108 46-108 98 0 38 32 58 66 54 18-2 28-6 42-6s24 4 42 6c34 4 66-16 66-54 0-52-50-98-108-98z'/>
<ellipse cx='148' cy='258' rx='38' ry='52' transform='rotate(-22 148 258)'/>
<ellipse cx='214' cy='190' rx='40' ry='56' transform='rotate(-8 214 190)'/>
<ellipse cx='298' cy='190' rx='40' ry='56' transform='rotate(8 298 190)'/>
<ellipse cx='364' cy='258' rx='38' ry='52' transform='rotate(22 364 258)'/></g></svg>"

# The 1000x1000 composition: paw above, wordmark below. $1/$2 hide one part.
canvas() {
  cat <<HTML
<div style="position:relative;width:1000px;height:1000px">
  <div style="position:absolute;left:310px;top:150px;width:380px;height:400px;visibility:$1">$paw_svg</div>
  <div style="position:absolute;left:0;right:0;top:640px;text-align:center;visibility:$2;
    font:300 128px 'Noto Sans','DejaVu Sans',sans-serif;letter-spacing:0.04em;color:$TEXT">Kitty Kam</div>
</div>
HTML
}

shot() { # shot <name> <width> <height> <background> <body>
  printf '<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:%s;width:%spx;height:%spx;overflow:hidden;display:grid;place-items:center}</style>%s' \
    "$4" "$2" "$3" "$5" >"$tmp/$1.html"
  "$CHROME" --headless=new --no-sandbox --disable-gpu --hide-scrollbars \
    --force-device-scale-factor=1 --default-background-color=00000000 --window-size="$2,$3" \
    --screenshot="$out/$1.png" "file://$tmp/$1.html" >/dev/null 2>&1
}

shot splash 1920 1200 "$BG" "$(canvas visible visible)"
shot paw 1000 1000 transparent "$(canvas visible hidden)"
shot title 1000 1000 transparent "$(canvas hidden visible)"
echo "wrote: $out/{splash,paw,title}.png"
