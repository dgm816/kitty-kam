# Kitty Kam

A Christmas-gift cat cam for Pete and Pedro. A Raspberry Pi 5 with a 10" touch screen sits on the kitchen counter and shows live video from the cats' house. The same app works on a phone over HTTPS.

See [docs/PLAN.md](docs/PLAN.md) for decisions, architecture and the roadmap, and [docs/DEPLOY.md](docs/DEPLOY.md) for installing on Unraid.

## Layout

- `backend/`  Python (FastAPI) API, Frigate/MQTT integration, SQLite
- `frontend/` responsive touch-first web UI (PWA)
- `docs/`     planning notes

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
