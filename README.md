# Kitty Kam

A cat cam for two cats, Pete and Pedro. It shows live video from [Frigate](https://frigate.video), says who is home, keeps a daily journal, charts when the cats come and go, and sends a push notification when one comes back.

It is built for a Raspberry Pi 5 with a 10" touch screen on the kitchen counter (Chrome in kiosk mode), and the same app works on phones over HTTPS.

It ships as one Docker image: a Python backend that also serves the Svelte web UI.

```
Frigate ──MQTT events──▶ backend (FastAPI) ──▶ SQLite
   │                        │  REST + WebSocket
   └─go2rtc (MSE)───────────┼──▶ web UI (PWA): kiosk, phones
                            └──▶ Web Push (Apple / Google / Mozilla)
```

## What it does

- **Live view.** Both cameras, side by side or full screen. Video is relayed through the backend, so the browser never talks to Frigate and never sees its credentials.
- **Who's home.** A card per cat with its photo (a clean crop from Frigate's best recent snapshot) and a status.
- **Journal.** Arrivals and departures appear on their own; one-tap entries ("Fed them", "Treats") with undo. A daily summary shows time with us and time away.
- **Stats.** An arrival/departure heatmap by weekday and hour, trips per day, busiest times, and a table view.
- **Ambient mode.** The screen dims after idle time and further at night, wakes on touch or when a cat comes or goes, and chimes on arrival (mutable).
- **Push notifications.** A cat comes back, wanders off, or has been away a long time. Installable PWA, with an offline page.
- **Sign-in.** Devices on the home network that connect directly need no login; everyone else signs in. A LAN-only admin page signs devices out and makes QR codes and view-only guest links.
- **Mock mode.** `KITTY_MOCK=1` runs the whole app on fake data with no Frigate or MQTT.

## How "home" is decided

The rule is deliberately simple: a cat is **here** while either camera sees it, and for `KITTY_GAP_MINUTES` (10) after it was last seen. After that it is **away**, from the end of that gap until it is seen again. Presence, journal entries, the daily summary and the stats all come from the same code (`backend/app/timeline.py`). Time before a cat was first seen is *unknown*, never "away".

This has real weak spots, such as a napping cat that is out of the camera's view. See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/), Node 22+ and [just](https://just.systems).

```sh
just setup          # backend and frontend dependencies
just dev-backend    # API in mock mode on :8000
just dev-frontend   # UI on :5173, proxies /api to the backend
```

Or in Docker: `docker compose up --build`, then open <http://localhost:8000>.

Run `just` to list every task. The important ones: `just check` (lint, tests, type-check, build), `just fmt`, `just smoke` (build the image, run it, check it serves), `just deploy` (dev instance on Unraid over SSH).

## Running it for real

Production is an Unraid container installed from the template in `unraid/`; [docs/DEPLOY.md](docs/DEPLOY.md) walks through it, including login, the admin page, notifications and Nginx Proxy Manager. In outline:

1. In Frigate, create a read-only user for this app, turn on **snapshots** (needed for events and cat photos), and publish MQTT.
2. Install the container and fill in Frigate, MQTT, the two camera names and the cat names.
3. Check `/api/status`: `mqtt_connected` should be `true` and `sightings_stored` should climb.
4. Put it behind an HTTPS reverse proxy (with WebSockets on) for phones, and set a password and `KITTY_PUBLIC_URL`.
5. Set up the kiosk with `kiosk/install.sh http://<host>:8000/` on the Pi ([docs/KIOSK.md](docs/KIOSK.md)). It uses the direct address, which needs no login.

Camera streams should be **H.264**. H.265 cameras play badly or not at all in browsers.

## Configuration

Everything is an environment variable. `.env.example` and `unraid/kitty-kam.xml` list the same variables and must be kept in step with `backend/app/config.py`.

| Variable | Default | What it does |
|---|---|---|
| `FRIGATE_URL` | `https://frigate:8971` | Frigate's authenticated API |
| `FRIGATE_USER`, `FRIGATE_PASSWORD` | | A read-only Frigate user |
| `FRIGATE_VERIFY_TLS` | `0` | Frigate's certificate is self-signed by default |
| `MQTT_HOST`, `MQTT_PORT` | `mqtt`, `1883` | Broker Frigate publishes to |
| `MQTT_USER`, `MQTT_PASSWORD` | | Broker login, if any |
| `MQTT_TOPIC_PREFIX` | `frigate` | Frigate's MQTT topic prefix |
| `KITTY_CATS` | `Pete,Pedro` | Cat names, exactly as Frigate's `sub_label` |
| `KITTY_LABELS` | `cat` | Frigate object labels that count as a cat |
| `KITTY_CAM_OUTSIDE`, `KITTY_CAM_INSIDE` | | Frigate camera names (required) |
| `KITTY_STREAM_OUTSIDE`, `KITTY_STREAM_INSIDE` | camera name | go2rtc stream to play, e.g. a lighter sub-stream |
| `KITTY_USER`, `KITTY_PASSWORD` | `kitty`, none | Login. **No password means no login.** |
| `KITTY_LAN_NETS` | private ranges | Direct connections from here skip the login |
| `KITTY_SESSION_IDLE_DAYS` | `30` | A device stays signed in this long after its last use |
| `KITTY_SESSION_MAX_DAYS` | `365` | Hard cap on any login |
| `KITTY_PUBLIC_URL` | | The https address, used in guest links and QR codes |
| `KITTY_ADMIN_HOSTS` | | Extra DNS names the admin page may be opened by |
| `KITTY_IDLE_MINUTES` | `5` | Dim after this long idle (0 = never) |
| `KITTY_DIM_LEVEL` | `0.8` | How dark the dimmed screen is (0 to 1) |
| `KITTY_NIGHT_START`, `KITTY_NIGHT_END` | `21:00`, `07:00` | Night window (HH:MM, may wrap midnight) |
| `KITTY_NIGHT_DIM_LEVEL` | `0.92` | Dimming at night |
| `KITTY_GAP_MINUTES` | `10` | The home/away gap |
| `KITTY_PUSH_CONTACT` | project page | `mailto:` or `https:` address push services may contact |
| `KITTY_MOCK` | `0` | `1` runs on fake data |
| `KITTY_DATA_DIR` | `./data` | Database and push key (`/data` in the container) |
| `PUID`, `PGID` | `99`, `100` | User the container drops to (Unraid `nobody:users`) |

## Project layout

- `backend/` FastAPI app, Frigate/MQTT integration, SQLite (Python 3.12+)
  - `timeline.py` home stays; `presence.py`, `journal.py`, `tracker.py` build on it
  - `auth.py`, `admin.py` sessions, invites and the LAN-only admin page
  - `push.py`, `photos.py`, `live.py`, `frigate.py`, `mqtt.py`
- `frontend/` Svelte + Vite + TypeScript PWA
- `kiosk/` the Raspberry Pi kiosk: installer, Chromium launcher and settings
- `unraid/` the Unraid template, `docs/` guides, `scripts/` smoke test and icon and splash generators

Backend tests: `uv run pytest` in `backend/`. Frontend unit tests: `npm test` in `frontend/` (pure logic only).

## Documentation

- [docs/DEPLOY.md](docs/DEPLOY.md) installing, updating, login, admin page, notifications
- [docs/KIOSK.md](docs/KIOSK.md) the Raspberry Pi kiosk: hardware, install, day to day
- [docs/LIMITATIONS.md](docs/LIMITATIONS.md) known limits and the corners where things go wrong
- [docs/PLAN.md](docs/PLAN.md) decisions made and the roadmap
- [AGENTS.md](AGENTS.md) conventions for AI coding agents working in the repo

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
