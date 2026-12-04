#!/usr/bin/env bash
# Render the app icons (PNG) from the SVGs in frontend/public using headless Chrome.
# Only needed when the artwork changes; the PNGs are committed.
set -euo pipefail

cd "$(dirname "$0")/../frontend/public"
CHROME="${CHROME:-google-chrome}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

render() { # render <svg> <size> <out.png>
  cat > "$tmp/page.html" <<HTML
<!doctype html><meta charset="utf-8"><style>html,body{margin:0;background:#151923}img{display:block;width:${2}px;height:${2}px}</style><img src="file://$PWD/$1">
HTML
  "$CHROME" --headless=new --no-sandbox --disable-gpu --hide-scrollbars \
    --force-device-scale-factor=1 --window-size="$2,$2" \
    --screenshot="$PWD/$3" "file://$tmp/page.html" >/dev/null 2>&1
}

render icon.svg 512 icon-512.png
render icon.svg 192 icon-192.png
render icon.svg 180 apple-touch-icon.png
render icon-maskable.svg 512 icon-maskable-512.png
echo "wrote: $(ls icon-*.png apple-touch-icon.png | tr '\n' ' ')"
