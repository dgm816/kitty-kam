# Limitations and gotchas

What the app can't do, and the places where it surprises people. Decisions are in [PLAN.md](PLAN.md); installing is in [DEPLOY.md](DEPLOY.md).

## Home and away

- **It is a deliberately naive rule.** A cat is here while a camera sees it and for `KITTY_GAP_MINUTES` (10) after; then it is away until seen again. There is no notion of doors, naps or the cat house being a place a cat can hide.
- **A napping cat can be counted away.** If a cat curls up out of the inside camera's view, or presses against the lens so detection fails, for longer than the gap, the app records a departure and later an arrival. A cat can't leave through the inside camera, so `lost_while_inside` in `/api/status` (departures whose last sighting was inside) is the early warning. If it is frequent, raise the gap. Don't add special cases; change the rule only when real data shows a problem.
- **Unknown is not away.** Time before a cat was first seen is unknown. Stats and the daily summary show "how much of the time we could tell".
- **Departures are late by the gap.** A cat that walks out at 3:00 is recorded as away at 3:10, because that is when we can be sure. Arrivals are exact.
- **Both cameras count the same.** Seen inside or outside is "here". The app can't tell "in the cat house" from "in the garden".
- **Journal entries are derived, not logged.** They are recomputed from stored sightings over the last 48 hours, so late corrections from Frigate fix old entries, and an entry can appear or change after the fact. Tapped entries are never touched. Older entries are frozen.

## Frigate

- **Events only exist if Frigate saves them.** Detection alone still publishes MQTT events, which is what the app listens to, but nothing appears in Frigate's `/api/events` unless **snapshots or recording** is on. The startup backfill then finds nothing, and the app's own database holds only what it saw live. A restart loses nothing it already stored, but anything that happened while the app was down is lost unless Frigate saved it.
- **Cat photos need snapshots.** Each photo is the best recent event Frigate gave a cat's name (highest score, newest on a tie), fetched as a clean crop. No named events means no photo, and the card falls back to an icon. Photos are cached for 2 minutes.
- **A reset is all or nothing.** `python -m app.reset` (see DEPLOY.md) forgets every sighting and journal entry, tapped ones included, and ignores any event that began before it. There is no "forget only last Tuesday".
- **Naming is Frigate's job.** The app does not recognise cats. A cat only counts as Pete or Pedro when Frigate's classification sets `sub_label` to that name (case as in `KITTY_CATS`). Anything else is "a cat" and makes no journal entry. Until Frigate is trained, nothing is identified.
- **Odd Frigate message shapes.** MQTT `sub_label` may be null or a `[name, score]` list, REST gives a string. `end` messages still say `active: true`; the app uses `end_time`. If an "active" sighting goes quiet for 15 minutes the app stops treating it as in view.
- **Camera names must match exactly**, including underscores and hyphens, and be the Frigate camera name, not a display label. A wrong name gives "camera not found". `/api/status` (under `cameras`) and the startup log say which names Frigate doesn't know.
- **Live video needs H.264** (or a go2rtc stream that provides it). H.265 cameras may show nothing or a still image every few seconds. A lighter H.264 sub-stream can be played with `KITTY_STREAM_OUTSIDE` and `KITTY_STREAM_INSIDE`.
- **go2rtc can lose a camera's video without saying so.** Its connection to the camera stays up and bytes keep arriving, but no video packets come out (only audio). The live view then shows "Connecting…" and "Video stalled" over and over, and Frigate's log repeats `Invalid or missing video stream in segment` for that camera every 10 seconds, so nothing is recorded either. Frigate's go2rtc page shows it as a video receiver with no `bytes` or `packets`. The app's camera check catches it within about 3 minutes (`cameras_ok` in `/admin/stats.json`, see DEPLOY.md). Restarting Frigate reconnects it. If it keeps coming back, the go2rtc stream can be read through ffmpeg instead (`ffmpeg:` source), which copes with the same camera.
- **The camera check sees go2rtc streams only.** A camera that Frigate reads straight from the camera (not through `rtsp://127.0.0.1:8554/...`) only gets its detect frame rate checked. A picture that is frozen but still sending packets (the same frame over and over) looks healthy.
- **Frigate's login is used for everything.** Use a read-only user. If Frigate's session expires the app logs in again by itself.
- **MQTT trouble doesn't stop the app.** The connection is retried in the background and the live view keeps working; `mqtt_connected` in `/api/status` shows the state.

## Signing in and the admin page

- **The kiosk has no login, by design.** Anyone on the home network who opens the direct address (`http://<host>:8000`) gets the app, including the journal buttons. Anything that arrives with proxy headers (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`) is never treated as local, even from your own LAN, because the reverse proxy sits on the LAN itself. The result: through the proxy you always sign in; directly you never do.
- **One shared password.** There are no per-person accounts. A session is a device, not a person.
- **No password means no login at all.** The server logs a warning. Never expose it through a proxy that way.
- **The admin page exists only for direct LAN connections.** Through the proxy, from outside, or over a VPN that arrives with proxy headers, `/admin` is a 404, even when signed in. It also refuses Host names that aren't an IP, `localhost`, a plain name like `tower`, or listed in `KITTY_ADMIN_HOSTS`, which guards against DNS rebinding.
- **Guest links need `KITTY_PUBLIC_URL`.** Without it, links use the address the admin page was opened on, usually a LAN address that won't work from outside.
- **A guest link expires on a clock that is never extended**, and it is single-use. If the person opens it and loses the cookie, it is gone; make another.
- **Changing `KITTY_PASSWORD` signs everyone out**, including pending links. The app notices on start-up by comparing a fingerprint. Restarting with the same password does nothing.
- **Sessions and the sign-in log live in SQLite.** Wiping the data folder signs everyone out. The log keeps 90 days.
- **Login throttling is in memory.** Five failed attempts within 5 minutes lock out that client until the oldest ages out, counted per real client address (the proxy-appended `X-Forwarded-For` entry), and reset on restart.
- **The cookie is "Secure" only behind https.** The app decides from the request scheme or `X-Forwarded-Proto`, so the proxy must pass that header.
- **Read-only guests** can't use any unsafe request, other than signing out, so they also can't turn notifications on.

## iPhone, PWAs and notifications

- **The home screen app has its own cookies.** An iPhone app installed with Share, Add to Home Screen does not share Safari's login. Sign in inside the installed app. A QR code or link opens in Safari, so it is for a browser session (such as a guest), not for the installed app. This has not been tested on a real iPhone.
- **Push on iPhone only works from the installed app**, on iOS 16.4 or later. In a Safari tab the Settings card tells you to install first. If someone taps "Don't allow", iOS won't ask again; it has to be changed in the phone's Settings.
- **Plain-http addresses get no service worker, no install and no push.** That includes the kiosk's direct address. The Settings cards for those are hidden there.
- **The VAPID key must survive restarts.** It is created on first use in the data folder (`vapid_private.pem`). If the folder is wiped, every phone's subscription goes stale and it must turn notifications on again. The app detects a subscription made with a different key and replaces it when asked.
- **Messages go through Apple's, Google's or Mozilla's push service.** The server will only post to those hosts over https, so a signed-in person can't aim it at your network.
- **Notifications are best effort.** Only entries created in the last 15 minutes are announced, each only once per phone. A restart or backfill never replays old news. A phone that is off or out of signal gets the message only if the push service still holds it.
- **The service worker caches almost nothing** (only the offline page), so the app can reload itself after a deploy. The kiosk and phones check the version in `/api/health` and reload when it changes.

## The kiosk

- **Power: 5 V at 5 A, or it misbehaves.** USB-C chargers, even large Apple ones, give a Pi 5 only 5 V at 3 A, and it then reports undervoltage at boot, slows itself down and risks corrupting the SD card. Use the official 27 W supply. `vcgencmd get_throttled` should be `0x0`.
- **The clock follows the browser's language.** Times and dates are formatted the way the device's language does them. Raspberry Pi OS defaults to British English, a 24-hour clock with the day before the month; the installer sets the kiosk to `en_US` (`KIOSK_LANG`). Chromium on Linux takes this from the `LANGUAGE` variable; its `--lang` flag doesn't change it.
- **Emoji are the app's icons.** A Pi without `fonts-noto-color-emoji` shows empty boxes in the menu. The installer adds the font.
- **The kiosk's log lives in RAM** to spare the SD card, so it is gone after a reboot. To investigate a crash, look before rebooting.
- **The SD card is not read-only.** See [KIOSK.md](KIOSK.md) for why, and how to turn the overlay on.
- **The backlight helper trusts one origin.** It takes orders only from the address in `KIOSK_URL`. Change that address with the installer (or restart the helper after editing it), or dimming silently stops working; the overlay still dims.
- **Raspberry Pi's desktop session can't be trimmed down.** Its launcher (`labwc-pi`) merges the system's autostart with yours, so a kiosk autostart there still runs the desktop and taskbar behind Chromium. The installer adds its own session (`kitty-kiosk`) for that reason; `raspi-config`'s X11/Wayland switch (Advanced Options) puts autologin back on the desktop session, so set `autologin-session=kitty-kiosk` again (or re-run the installer) after using them.
- **One black frame between the boot splash and the startup screen.** It is the window manager's first frame, before anything is drawn, and no setting avoids it.
- **The startup screen's fade depends on the backlight helper.** The helper tells `kitty-splash` the app is up. If the helper isn't running, the splash stays for 2 minutes, then the identical background takes over, so the app appears without a fade.
- **The boot splash is turned by hand.** It is drawn before the screen is rotated. A different case or rotation needs `KIOSK_ROTATE` (the installer turns the splash to match); if the splash and the app disagree, see [KIOSK.md](KIOSK.md#startup-screen).

## Networking

- **It is hostname-bound.** Phones reach the app by its https name. At home that name should resolve to the proxy on the LAN (split-horizon DNS) and from outside to your public address. If a phone has a VPN that changes DNS, it can end up looking like an outside visitor.
- **VPNs.** A commercial VPN makes a phone look like an outside user: it signs in, and `/admin` is unreachable. A Tailscale connection to the host's LAN address counts as direct LAN only if the source address is in `KITTY_LAN_NETS` and no proxy headers are added. Exit-node setups need NAT reflection to work.
- **WebSockets must be on in the proxy**, or live video shows "connection lost".
- **Push does not depend on your network.** It travels via the push service, so it works away from home.

## Architecture limits

- **One container, one SQLite file.** There is one writer and no high availability. Back up the data folder (`/data`) to keep the history, the sessions and the push key.
- **Everything polls.** The UI refreshes presence every 5 seconds, not over a live channel. It is fine for two cats and a handful of devices; it is not designed to scale.
- **Only the kiosk dims the real backlight.** Everywhere else, dimming is a dark overlay on the page. The kiosk's levels (25% by day, lowest at night) are fixed in code, not settings yet.
- **Time zones.** The backend uses UTC and the browser buckets days by its own local clock. Mock-mode history uses the container's `TZ`.
- **The schema has migrations only where they were needed.** Any database change needs a migration in `Store._migrate`, because the live database already exists.
- **Not built yet:** temperature and other sensors (Home Assistant over MQTT).
