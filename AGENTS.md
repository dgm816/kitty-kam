# AGENTS.md

Guidance for AI coding agents working in this repo. Humans: see `README.md` and `docs/PLAN.md`.

## Project

Kitty Kam is a cat cam app for two cats (Pete and Pedro). It shows live Frigate video and keeps a journal, presence and stats. It is a single Docker image: a Python backend that also serves a Svelte web UI. The UI runs on a Raspberry Pi 5 with a 10" touch screen (Chrome kiosk) and on phones over HTTPS behind Nginx Proxy Manager.

Read `docs/PLAN.md` first. It holds the decisions already made. Do not re-litigate them; propose changes explicitly.

## Layout

- `backend/`   FastAPI app, Frigate/MQTT integration, SQLite (Python 3.12+)
- `frontend/`  Svelte + Vite + TypeScript PWA
- `kiosk/`     Raspberry Pi kiosk: `install.sh`, the session, Chromium launcher, backlight helper, startup screen (`kitty-splash`), boot splash (`plymouth/`, artwork in `splash/` from `scripts/make-splash.sh`) and their config files
- `docs/`      `PLAN.md` (decisions), `DEPLOY.md` (install), `KIOSK.md` (the Pi), `LIMITATIONS.md` (known limits and gotchas)

Keep this section current as code lands.

## Commands

[`just`](https://just.systems) wraps the common tasks; run `just` to list them. Key recipes: `just dev-backend`, `just dev-frontend`, `just check` (lint, tests, type-check, build), `just fmt` (auto-fix and format with ruff), `just smoke` (build the image, run it, check it serves), `just deploy` (dev instance `kitty-kam-dev` on Unraid over SSH; set `UNRAID_HOST` in `.env`), `just rollback <sha>`. Images are tagged with the git short SHA, which the app reports in `/api/health` and the kiosk uses to auto-reload after a deploy. CI (`.github/workflows/ci.yml`) runs the same checks and publishes the image to GHCR from `main`.

The raw commands:

Backend (run from `backend/`, uses [uv](https://docs.astral.sh/uv/)):

- `uv sync` install dependencies
- `KITTY_MOCK=1 uv run uvicorn app.main:create_app --factory --reload` run in mock mode
- `uv run pytest` run tests
- `uv run ruff check .` and `uv run ruff format .` lint and format (config in `pyproject.toml`)

Docker (run from the repo root):

- `docker compose up --build` build and run on :8000 (mock mode by default)
- The container starts as root, fixes `/data` ownership, then drops to `PUID:PGID` (default 99:100, Unraid `nobody:users`); `/data` is the persistent volume
- Production runs from the Unraid template in `unraid/` (see `docs/DEPLOY.md`), not compose. Keep the template's variables in sync with `app/config.py` and `.env.example`

Frontend (run from `frontend/`):

- `npm install` install dependencies
- `npm run dev` dev server on :5173, proxies `/api` to the backend on :8000
- `npm test` run unit tests (Node's built-in runner; pure logic only, no framework)
- `npm run check` type-check (needs TypeScript 5.x; `svelte-check` does not support 7 yet)
- `npm run build` production build to `dist/`

## Conventions

- **Touch-first UI.** Big targets (at least 48px), no text entry for kiosk flows, no hover-only interactions. Every screen must work at 1280x800 (kiosk) and at phone width.
- **Mock mode.** The app must run without Frigate or MQTT (`KITTY_MOCK=1`) using fake events and a sample clip. New features that consume Frigate data need a mock path.
- **Config via environment variables.** No secrets in the repo. Document each variable in the README or `.env.example`.
- **Frigate is the source of truth for detections.** Do not add a separate ML pipeline unless asked.
- **Home is the simplest rule that could work.** A cat is here while either camera sees it, and for `KITTY_GAP_MINUTES` (10) after it was last seen; after that it is away, from the end of that gap, until it is seen again. No special cases for inside, outside or naps: `timeline.py` does it all in `stays()`, and presence, journal entries, the day summary and the stats all come from it. Don't add a second notion of home. Time before a cat was first seen is unknown, never "away". Change the rule only when real data shows a problem; `lost_while_inside` in `/api/status` (departures after a sighting on the inside camera) is the early warning that napping cats are being counted away.
- **Frigate only saves events when snapshots or recording are on.** Detection alone still publishes MQTT events (what the app listens to) but nothing appears in `/api/events`, so the startup backfill finds nothing. The app's own database keeps what it saw live.
- **The journal's automatic entries are derived, never logged.** `journal.derive` recomputes arrivals and departures from stored sightings and `store.journal_sync_auto` reconciles the table, so late corrections from Frigate fix old entries. Tapped entries (`source='manual'`) are never touched by that sync. A schema change needs a migration in `Store._migrate`, because the live database already exists.
- **History can be started over.** `python -m app.reset` (`just reset-history`) backs up the database, clears sightings, the journal and `push_log`, and records `history_start` in `meta`; `Tracker.ingest` ignores events that began before it, so the startup backfill can't undo a reset. Anything new that stores history must be cleared there too, and anything that takes events in must go through `ingest`. Sign-ins, push subscriptions and the VAPID key are never part of a reset.
- **Charts follow the dataviz rules.** One hue, light-to-dark for magnitude (on our dark surface, more is brighter); the five-step ramp in `Stats.svelte` was validated with `validate_palette.js --ordinal --mode dark --surface #151923`, so re-run it if the surface or ramp changes. No numbers printed on every mark; a readout line and a table view carry the values; filters live in one row above the charts; averages are per cat.
- **The PWA files must stay reachable without a login.** `manifest.webmanifest`, `sw.js`, `offline.html` and the icons are static, outside the guarded `/api`, because browsers fetch them before anyone signs in (a test covers it). The service worker handles page navigations only and caches nothing but the offline page; API calls, video and assets go straight to the network, so it can't fight the auto-reload on deploy. Service workers need https (or localhost), so the kiosk's plain-http address gets none. Regenerate icons with `scripts/make-icons.sh`.
- **Push: the server only ever posts to real push services.** Subscribers give us an endpoint URL and we POST to it, so `push.is_push_service` allowlists Apple, Google, Mozilla and Windows hosts over https; keep that check, or a logged-in person could aim the server at the LAN. The VAPID key is created on first use in the data dir (`vapid_private.pem`) and must survive restarts, or every subscription goes stale; the frontend notices a subscription made with a different key (`usesServerKey`) and replaces it. py-vapid's strict check only accepts `mailto:` contacts, so https contacts need `no-strict` (already set). `tests/test_push.py` includes a test that really encrypts and decrypts a message; the sender-identity bug it found would have broken every real push, so don't weaken it. Notifications are only announced for entries created in the last 15 minutes, and each is recorded in `push_log` so nothing is sent twice.
- **Cat photos only ever come from a cat's own name.** `/api/cats/{name}/photo` checks the name against `KITTY_CATS` before asking Frigate for anything (so the URL can't drive arbitrary Frigate queries), picks the best recent named event with `photos.best_event`, and asks for a clean crop (`bbox=0&timestamp=0`). They need snapshots enabled in Frigate. The result is cached for 2 minutes and sent with an ETag.
- **Sessions are server-side and revocable.** The cookie is an opaque random value; only its SHA-256 is stored (`sessions` table). Devices slide (`KITTY_SESSION_IDLE_DAYS`) up to a hard cap (`KITTY_SESSION_MAX_DAYS`); guests have a fixed end that is never extended and are view-only by default (the middleware 403s unsafe methods except logout). Invites are hashed and single use. A changed `KITTY_PASSWORD` signs everyone out (fingerprint in `meta`). The admin page and `/admin/stats.json` (Uptime Kuma) exist only for a direct LAN connection with a non-rebindable Host, return 404 otherwise, and admin POSTs need a JSON body, the `X-Kitty-Admin` header and a same-site Origin. Keep session management out of the main UI.
- **Auth fails closed.** Every `/api/*` route and every WebSocket is behind `AuthMiddleware` except the few in `OPEN_PATHS`. A request carrying proxy headers is never treated as LAN. Any new endpoint is protected by default; don't add it to `OPEN_PATHS` without a reason.
- **The kiosk's real backlight goes through a helper.** Only a page opened with `?backlight=1` (the kiosk launcher adds it) calls `kiosk/kitty-backlight` on `127.0.0.1:8765`; phones never do. The helper accepts only the origin of `KIOSK_URL`, never turns the panel fully off, and goes back to full brightness if the page is silent for 5 minutes, so keep the app's once-a-minute resend. The app decides when to dim (`ambient.svelte.ts`); don't add a second idle timer on the Pi. The helper's first request also tells the startup screen (`kitty-splash`) to fade out. Kiosk scripts use only the standard library and stock Raspberry Pi OS packages (the splash uses GTK from Debian), and must pass shellcheck or ruff.
- Keep dependencies small. Prefer the standard library and existing deps over adding new ones. The kiosk is a Pi 5, so mind the frontend bundle size and render cost.
- **Docs travel with the code.** A new setting goes in `config.py`, `.env.example`, the Unraid template and the README table together. A newly found limit or Frigate quirk goes in `docs/LIMITATIONS.md`, not only in a comment. Real hostnames, IPs and personal setup details never go in the repo.
- Match the existing code style. Add tests for backend logic (presence fusion, event parsing, stats).

## Git

- Small, focused commits, one topic each, so review and rollback are easy.
- Commit messages are plain and written as the repo owner would: a short imperative subject (about 50 chars), an optional body explaining why.
- **Do not add attribution trailers or tags** (no `Co-Authored-By`, "Generated with", etc.) to commits or PR descriptions. This file is the record of AI assistance.
- Commit only when asked. Never force-push or rewrite history without being asked.

## Working agreements

- The repo is public (GPL-3.0-or-later). Never commit secrets, credentials, or real hostnames/IPs; put them in `.env` (gitignored) and use placeholders in docs and examples.
- Ask before making architectural changes or adding major dependencies.
- Don't touch the owner's Frigate, Unraid or NPM configuration. Describe needed changes instead.
- Verify changes by running them (tests, or mock mode with the UI) before calling work done.
