# Kitty Kam: Plan

Target: working MVP within days, refined until Christmas (Dec 25, 2026).

## Decided

| Area | Decision |
|---|---|
| Hosting | One Docker image on Unraid, behind Nginx Proxy Manager. Python backend serves the built frontend. |
| Frigate | v0.18.3. MQTT available (to be set up). iGPU for detection, low utilization today. |
| Frontend | Svelte + Vite + TypeScript PWA. Lighter than React on the Pi 5. The backend API is framework-agnostic, so this can be swapped later. |
| Repo | Personal GitHub account. Small, topic-focused commits with plain messages. |
| Cat ID | Train inside Frigate (custom classification / face-style models) first. Only build our own pipeline if Frigate falls short. |
| Cats | Pete (solid black), Pedro (patchy white/brown/grey/black). |
| Cameras | Outdoor PoE camera at the cat house. Small indoor camera inside the heated box, low-light capable, with some lighting. Both not yet installed, so develop against mock data. |
| Presence | Fuse both cameras (outdoor enter/exit plus indoor sightings). Always show a best guess per cat with a confidence/"last seen". |
| UI | Touch-first, no typing, usable by a 6-year-old. Responsive: 10" kiosk and phone. |
| Journal | Auto-generated entries ("Pete came home 3:42pm") plus one-tap manual entries (Fed them, Treats, etc.). No voice. |
| Sound | Optional arrival beeps, with a mute toggle. No two-way audio. |
| Sensors | None yet. Plan for Home Assistant / MQTT temperature sensors later. |
| Network | Single flat VLAN for now. |
| Auth | Simple user/pass to keep passers-by out. Kiosk on the LAN skips login. |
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

1. **Skeleton**: repo, Dockerfile, FastAPI + static frontend, compose file, mock mode.
2. **Live view**: outdoor and indoor tiles, full-screen tap, works on kiosk and phone.
3. **Ambient mode**: idle dimming, wake on touch / event. Prototype on the Pi 5 early.
4. **Events and presence**: MQTT ingest, SQLite, who's-home indicator, auto journal.
5. **Journal and quick actions**: big-button manual entries, timeline.
6. **Stats**: arrival/departure heatmap, per-cat counts.
7. **Polish**: arrival beeps, photo of the day, auth, PWA install, push notifications.
8. **Later**: temperature sensors via HA/MQTT.

## Open items

- Confirm MQTT broker host/port and credentials (set up on Unraid).
- Collect sample Frigate snapshots and clips for mock data.
- Image build/deploy flow (local build on Unraid vs. GitHub Actions to GHCR).
- Train Pete/Pedro models in Frigate once the cameras are live and there is footage.
