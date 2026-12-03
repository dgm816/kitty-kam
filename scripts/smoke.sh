#!/usr/bin/env bash
# Build the image, run it in mock mode, and check it actually serves.
# Usage: scripts/smoke.sh   (PORT=18000 by default)
set -euo pipefail

cd "$(dirname "$0")/.."
PORT="${PORT:-18000}"
IMAGE="kitty-kam:smoke"
NAME="kitty-kam-smoke-$$"
VOLUME="$NAME-data"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker build -q -t "$IMAGE" . >/dev/null
# A fresh named volume is root-owned, like a folder the Unraid GUI just created.
docker volume create "$VOLUME" >/dev/null
docker run -d --name "$NAME" -p "$PORT:8000" -e KITTY_MOCK=1 -v "$VOLUME:/data" "$IMAGE" >/dev/null

echo -n "waiting for /api/health"
for _ in $(seq 1 30); do
  if curl -fs "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then break; fi
  echo -n "."
  sleep 1
done
echo

health=$(curl -fs "http://127.0.0.1:$PORT/api/health")
echo "$health" | grep -q '"status":"ok"' || { echo "FAIL: bad health: $health"; docker logs "$NAME"; exit 1; }

curl -fs "http://127.0.0.1:$PORT/" | grep -qi '<title>Kitty Kam</title>' \
  || { echo "FAIL: frontend not served"; exit 1; }

# PID 1 is the app (the entrypoint execs into it); it must not be root.
uid=$(docker exec "$NAME" awk '/^Uid:/ {print $2}' /proc/1/status)
[ "$uid" = "99" ] || { echo "FAIL: app runs as uid $uid, expected 99"; exit 1; }

# ...and it must have been able to write its database into the root-owned volume.
owner=$(docker exec "$NAME" stat -c %u /data/kitty.db 2>/dev/null || echo missing)
[ "$owner" = "99" ] || { echo "FAIL: /data/kitty.db owner is $owner"; docker logs "$NAME"; exit 1; }

echo "OK: $health (app uid $uid, db owner $owner)"
