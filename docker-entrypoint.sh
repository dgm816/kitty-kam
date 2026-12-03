#!/bin/sh
# Start as root so we can fix /data ownership, then drop to PUID:PGID.
# Defaults match Unraid's nobody:users. If started as a non-root user, just run.
set -e

PUID="${PUID:-99}"
PGID="${PGID:-100}"

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$KITTY_DATA_DIR"
  chown -R "$PUID:$PGID" "$KITTY_DATA_DIR"
  exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups "$@"
fi

if [ ! -w "$KITTY_DATA_DIR" ]; then
  echo "WARNING: $KITTY_DATA_DIR is not writable by uid $(id -u); the database will fail." >&2
fi
exec "$@"
