"""Start Kitty Kam's history over: forget every sighting, journal entry and sent notification.

Sign-ins, phone notification subscriptions, the push key and settings are kept. The database
is copied first (kitty-before-reset-<time>.db next to it), and the reset time is remembered,
so Frigate's backfill after a restart can't bring the old events back.

Run it where the app's data lives, e.g. in the container:

    docker exec kitty-kam python -m app.reset --yes

It is safe while the app is running; the screens catch up within seconds.
"""

import argparse
import os
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

from .config import Settings
from .store import Store


def backup(db: Path, now: datetime) -> Path:
    """Copy the database (consistently, even while the app writes) and keep its owner."""
    target = db.with_name(f"kitty-before-reset-{now:%Y%m%d-%H%M%S}.db")
    with sqlite3.connect(db) as source, sqlite3.connect(target) as copy:
        source.backup(copy)
    owner = db.stat()
    if os.geteuid() == 0:  # docker exec runs as root; leave the copy to the app's user
        os.chown(target, owner.st_uid, owner.st_gid)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.reset", description=__doc__.split("\n")[0])
    parser.add_argument("--yes", action="store_true", help="really do it (no prompt)")
    args = parser.parse_args(argv)

    db = Path(Settings.from_env().data_dir) / "kitty.db"
    if not db.exists():
        print(f"no database at {db}", file=sys.stderr)
        return 1
    if not args.yes:
        answer = input(f"Forget all sightings and journal entries in {db}? [y/N] ")
        if answer.strip().lower() not in ("y", "yes"):
            print("nothing changed")
            return 1

    now = datetime.now(UTC)
    copy = backup(db, now)
    counts = Store(str(db)).reset_history(now)
    print(f"backed up to {copy}")
    print(
        f"removed {counts['sightings']} sightings, {counts['journal']} journal entries "
        f"and {counts['push_log']} notification records; history starts {now:%Y-%m-%d %H:%M} UTC"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
