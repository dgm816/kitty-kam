# Kitty Kam: Plan

Target: working MVP within days, refined until Christmas (Dec 25, 2026).

## Decided

| Area | Decision |
|---|---|
| Hosting | One Docker image on Unraid, behind Nginx Proxy Manager. Python backend serves the built frontend. |
| Frigate | v0.18.3. MQTT available (to be set up). iGPU for detection, low utilization today. |
| Frontend | Svelte + Vite + TypeScript PWA. Lighter than React on the Pi 5. The backend API is framework-agnostic, so this can be swapped later. |
| Repo | Personal GitHub account. Small, topic-focused commits with plain messages. |
| Cat ID | Train inside Frigate (custom classification / face-style models) first. Only build our own pipeline if Frigate falls short. The app only reads the name Frigate sets in `sub_label`. |
| Cats | Pete (solid black), Pedro (patchy white/brown/grey/black). |
| Cameras | Outdoor PoE camera at the cat house. Small indoor camera inside the heated box, low-light capable, with some lighting. Two test cameras stand in until the real ones are installed; mock mode covers development without any. |
| Presence | Home = visible on either camera, and for 10 minutes after last seen; after that, away until seen again. Headline stat is time with us. Deliberately simple: change it only when real data shows a problem (watch `lost_while_inside` in `/api/status`). |
| UI | Touch-first, no typing, usable by a 6-year-old. Responsive: 10" kiosk and phone. |
| Journal | Auto-generated entries ("Pete is back, 3:42pm") plus one-tap manual entries (Fed them, Treats, etc.). No voice. |
| Sound | Optional arrival beeps, with a mute toggle. No two-way audio. |
| Sensors | None yet. Plan for Home Assistant / MQTT temperature sensors later. |
| Network | Single flat VLAN for now. |
| Auth | One shared password. Server-side, revocable sessions (30 days idle, one-year cap). The kiosk connects directly on the LAN and skips login; anything through the proxy signs in. Session management, QR codes and view-only guest links live on a LAN-only admin page, not in the app. |
| Kiosk | Pi 5 boots Linux, Chrome kiosk mode, loads the app URL. Dims after inactivity, wakes on touch or cat events. |

## Architecture

```
Frigate ──MQTT events──▶ backend (FastAPI) ──▶ SQLite
   │                        │  REST + SSE/WebSocket
   └─go2rtc (WebRTC/MSE)────┼──▶ frontend (PWA)
                            └── HA / sensor MQTT topics (later)
```

- Live video: go2rtc streams from Frigate, proxied through the backend. One hostname and one login, and Frigate itself is never exposed.
- Events: subscribe to `frigate/events` (and reviews / classification results) over MQTT. Snapshots and clips are fetched from the Frigate API.
- A **mock mode** replays fake events and a looping clip so UI work does not depend on the hardware install.

## Roadmap

1. ~~Skeleton~~ (done)
2. ~~Live view~~ (done: relayed over WebSocket; use H.264 streams)
3. ~~Ambient mode~~ (done: idle dimming, tap-to-wake, arrival toasts; real backlight control comes with the Pi)
4. ~~Events and presence~~ (done)
5. ~~Journal and quick actions~~ (done: automatic entries, one-tap entries with undo, daily summary)
6. ~~Stats~~ (done: arrival/departure heatmap by weekday and hour, trips per day, busiest times, longest outing, table view)
7. ~~Polish~~ (done: arrival chime with a mute toggle, per-cat photos, push notifications, installable PWA with an offline page, server-side sessions with guest links and the admin page)
8. **Pi kiosk** (in progress): ~~boot to Chromium kiosk, recovery when the server is down~~ (done: `kiosk/install.sh`, see [KIOSK.md](KIOSK.md)); next, the backlight helper for real dimming.
9. **Later**: temperature sensors via HA/MQTT.

## Open items

- Train Pete/Pedro models in Frigate once the real cameras are live and there is footage.
- Watch `lost_while_inside` in `/api/status` for napping cats counted as away; adjust the gap if it is common.
- Test sign-in and the guest-link flow on real iPhones (see [LIMITATIONS.md](LIMITATIONS.md)).

Known limits and gotchas are collected in [LIMITATIONS.md](LIMITATIONS.md).
