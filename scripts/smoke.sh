#!/usr/bin/env bash
# Build the image, run it in mock mode, and check it actually serves.
# Usage: scripts/smoke.sh   (PORT=18000 by default)
set -euo pipefail

cd "$(dirname "$0")/.."
PORT="${PORT:-18000}"
IMAGE="kitty-kam:smoke"
NAME="kitty-kam-smoke-$$"

cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker build -q -t "$IMAGE" . >/dev/null
docker run -d --name "$NAME" -p "$PORT:8000" -e KITTY_MOCK=1 "$IMAGE" >/dev/null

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

uid=$(docker exec "$NAME" id -u)
[ "$uid" != "0" ] || { echo "FAIL: container runs as root"; exit 1; }

echo "OK: $health (uid $uid)"
