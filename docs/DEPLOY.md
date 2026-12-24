# Deploying on Unraid

Production runs as a normal Unraid Docker container, managed from the Docker tab.
CI publishes `ghcr.io/dgm816/kitty-kam:latest` (and a `:<git-sha>` tag) on every push to `main`.

## First install

1. Copy the template to your Unraid flash drive (from this repo):

   ```sh
   scp unraid/kitty-kam.xml root@<unraid-host>:/boot/config/plugins/dockerMan/templates-user/my-kitty-kam.xml
   ```

2. In Unraid: **Docker** tab → **Add Container** → pick **kitty-kam** from the template dropdown.
3. Fill in the fields: Frigate URL, user and password (a read-only `viewer` user), MQTT host, the
   outside and inside camera names (exactly as Frigate names them), and the cat names.
4. **Apply.** Open the WebUI from the container's menu. Check `/api/status` if something looks off:
   `mqtt_connected` should be `true` and `sightings_stored` should climb.

The container fixes ownership of its appdata folder at startup (PUID/PGID, default 99:100), so the
folder Unraid creates just works.

## Updating

Push to `main`. When CI is green, use **Check for updates** and **Apply update** in the Docker tab
(or enable the Auto Update plugin). The kiosk reloads itself when the new version is running.

To roll back, edit the container and set the repository to an older tag, for example
`ghcr.io/dgm816/kitty-kam:1a2b3c4`.

## Starting the history over

Testing leaves sightings and journal entries behind (a stand-in animal, misdetections while Frigate
is being tuned). To start fresh:

```sh
docker exec -it kitty-kam python -m app.reset
```

or from a checkout, `just reset-history` (it runs the same over SSH; pass the container name if it
isn't `kitty-kam`). It asks first, copies the database to `kitty-before-reset-<time>.db` in the
appdata folder, then removes every sighting, journal entry (tapped ones too) and notification record.
Sign-ins, phones' notification subscriptions, the push key and settings are kept, so nobody has to
sign in or turn notifications on again. It is safe while the app runs; the screens catch up within
seconds.

The reset time is remembered: events that began before it are ignored from then on, so the backfill
from Frigate after a restart can't bring the test events back. To undo a reset, stop the container
and put the backup copy back as `kitty.db`.

## Login

Set **Login password** in the template (and optionally the user, default `kitty`). Then:

- Devices on your LAN that open the app **directly** (`http://<unraid-host>:8000`) skip the login.
  Point the kiosk at that address (see [KIOSK.md](KIOSK.md)).
- Anything that arrives through Nginx Proxy Manager is **always** asked to log in, even a device
  on your LAN, because requests that carry proxy headers are never treated as local. This is
  deliberate: NPM itself sits on your LAN, so trusting its address would let the whole internet in.
- A login lasts 30 days from the last time the device was used, so a phone in regular use stays signed
  in, up to a hard limit of one year, after which it asks again. Sessions are stored in the database, so
  restarts and updates don't sign anyone out.
- **Changing the password signs everyone out**, including pending links. That is the "someone has it"
  button.
- With no password set, login is off. Don't expose the app through NPM until you set one.

### Admin page (home network only)

Open `http://<unraid-host>:8000/admin` from a device on your LAN. It is not linked from the app, and
it does not exist (404) when reached through NPM or from outside, even if you are signed in. From it you can:

- see who is signed in (device, last used, when it ends) and **sign out** one device or **everyone**;
- **Add my device**: a QR code or link that signs in one device, once, within 10 minutes;
- **Guest link**: a link for a friend that lasts minutes, hours or days (up to 30), view-only by default.
  The clock starts when they open it and is never extended.

Set `KITTY_PUBLIC_URL` (for example `https://kitty-kam.example.com`) so those links point at the https
address, not the LAN one you are looking at the admin page on. If you reach the admin page by a custom
DNS name rather than an IP or a plain name like `tower`, add it to `KITTY_ADMIN_HOSTS`.

**Monitoring** (Uptime Kuma, a keyword or JSON query monitor): `GET /admin/stats.json` on the LAN address returns
`sessions_active`, `guests_active`, `new_logins_1h`, `new_logins_24h`, `failed_logins_24h` and
`last_login_at`. For example, alert when `new_logins_1h` is above 0 (a new device signed in), or
`failed_logins_24h` climbs.

It also reports camera health, checked once a minute: `cameras_ok` (alert when it isn't `true`) and
`camera_health` with a `state` per camera and per go2rtc stream. The check reads go2rtc's stream list and
Frigate's stats with the app's Frigate login and watches each stream's video packet count, because
Frigate's own stats only show the detect stream and can look healthy while a camera's main stream has no
video at all. States:

| State | Meaning |
|---|---|
| `ok` | video packets are still arriving on every stream the camera uses |
| `starting` | first look after the app started; becomes `ok` a minute later |
| `no_video` | Frigate (or a viewer) is reading a stream but no new video for 2 minutes. Restart Frigate |
| `detect_down` | Frigate's detect frame rate is 0 |
| `idle` | (a stream) a `KITTY_STREAM_*` stream nobody is watching, so go2rtc isn't connected; normal |
| `disabled` | the camera is turned off in Frigate; not an alert |
| `unknown` | Frigate didn't answer, or the camera name isn't in Frigate's config |

The same fields are in `/api/status`. A change of state is also logged (`inside camera kitty-cam3:
no_video ...`, then `... recovered`).

**iPhone:** the home screen app keeps its cookies separate from Safari's, and a QR code opens in Safari. So on
an iPhone, install the app first (Share, Add to Home Screen) and sign in there with the password. A QR code or
guest link is best for a browser tab (a friend looking for a few hours). This is untested on a real iPhone.

**Existing container:** editing a container does not pull in new template fields. Either delete it
and re-add it from the updated template, or edit it and use **Add another Path, Port, Variable,
Label or Device** to add `KITTY_PASSWORD` (and `KITTY_USER` if you want a different user).

## Cat photos

Who's Home shows a photo of each cat. The server picks it from Frigate's saved snapshots: the best-scoring
of the cat's 8 newest named events, cropped to the cat, with Frigate's box and label left off. It needs
**snapshots turned on** for the cameras (and "clean copy" snapshots, Frigate's default, so the box can be
dropped). Until a cat has a saved snapshot, the card shows its status icon instead. Photos are cached for
two minutes.

## Home and away

A cat is **here while either camera can see it**, inside or outside, and for the **gap** (10 minutes by
default) after it was last seen. So a cat wandering in and out of view for less than that never breaks a
stay, and all of that time counts as here. After the gap with no sighting it is **away**, and away time
accrues until it is seen again.

Two examples: a cat seen on and off over an hour, never out of view for more than 10 minutes, is here the
whole hour. A cat that walks past once and is not seen for hours gets that sighting plus one gap of credit,
then away.

Who's Home shows *here*, *out of view* (still counted as here) or *away for 2 days*. Time before a cat was
first seen is left out of the stats rather than counted as away. The journal says "wandered off" at the
moment the away clock starts, which is one gap after the cat was last seen.

**Where this may be wrong.** The rule knows nothing about naps. A cat that curls up where Frigate loses it,
or presses against the lens, is counted away once the gap runs out. A cat can't leave through the *inside*
camera, so `/api/status` reports `lost_while_inside`: departures whose last sighting was on the inside
camera, over the last 7 days. A handful may be real (the door camera missed the exit). If that number keeps
growing, it is the sign to lengthen the gap or teach the rule about naps.

Frigate only keeps events in its own database when **snapshots or recording** are on. With detection alone
the app still gets every event live over MQTT, but its startup backfill finds nothing, so anything that
happened while the app was down is missed.

## Ambient mode (dimming)

After a few idle minutes the screen fades down, returns to the live view and shows a quiet clock.
A touch wakes it (that first tap is swallowed, so nothing is pressed by accident), and so does a
cat arriving or leaving: it pops up a "Pete is home!" message, then dims again after a minute.
Between 21:00 and 07:00 it dims further. All of this is set by the template's dim fields.

This dims the *picture*; a browser can't change the real backlight. On the kiosk a small helper on the Pi
dims the backlight too (see [KIOSK.md](KIOSK.md#backlight)).

To try it without waiting, add these to the page address: `?idle=10` dims after 10 seconds, and
`?demo=40` fakes a cat arriving or leaving every 40 seconds, e.g.
`http://<unraid-host>:8000/?idle=10&demo=40`. Keep the demo interval comfortably longer than the
idle time: every event wakes the screen and restarts the idle countdown, so a demo that fires more
often than the idle time means it never dims. Keep the mouse still while you wait.

## Putting it on a phone's home screen

Kitty Kam is an installable web app (a PWA), so it can have its own home screen icon and open full
screen like an app. This needs the **https** address (your Nginx Proxy Manager one); the plain
`http://<unraid-host>:8000` address can't be installed, and the kiosk doesn't need it.

- **Android (Chrome):** open the https address and tap **Install**, in the banner that appears or in
  Settings. Or use the browser menu: **Install app**.
- **iPhone / iPad:** Apple gives websites no install button. Open the address in **Safari**, tap
  **Share**, then **Add to Home Screen**. Kitty Kam shows this hint once, and again under Settings.

Share the https address, user and password, and people can do the rest themselves.

If the server is unreachable, the app shows "Can't reach Kitty Kam" and keeps retrying, then carries
on by itself when it is back.

To change the icon, edit the SVGs in `frontend/public/` and run `scripts/make-icons.sh`, which renders the
PNGs with headless Chrome.

## Notifications

Each phone can get a notification when a cat comes back, wanders off, or has been away a long time.
Turn it on **per device** under **Settings → Notifications**, then choose what you want:

- **A cat comes back** (on by default). The message says how long it was away.
- **A cat wanders off** (off by default; it happens a few times a day).
- **A cat has been away a long time** (on by default, after 8 hours; choose 2, 4, 8, 12 or 24, or turn it off).
- **Which cats**, if you only care about one.

Notes:

- It needs the **https** address (see above). The plain `http://<unraid-host>:8000` address, and so the kiosk,
  can't receive push and doesn't show the card.
- **iPhone:** notifications only work from the **home screen app**. Add Kitty Kam to the home screen first,
  open it from there, then turn notifications on. If you tap "Don't allow", iOS won't ask again; change it in
  the phone's Settings.
- **Android:** works in Chrome, installed or not.
- Messages go through Apple's, Google's or Mozilla's push service, which only relays them. The text is
  encrypted so only your phone can read it.
- The first time can take a few seconds. If the test says it couldn't be delivered, turn notifications off and
  on again on that phone.
- The server's push key lives in the appdata folder (`vapid_private.pem`). If that folder is ever wiped, phones
  that were subscribed will show notifications as off; turn them on again.
- `KITTY_PUSH_CONTACT` (a `mailto:` or `https://` address, default the project page) is what the push services
  are told about the sender. It is never shown to other people.

## Nginx Proxy Manager

Point a proxy host at `<unraid-host>:8000`. Enable **Websockets Support** (needed for live video),
and add an Access List or HTTPS as you like.

## Dev instance (optional)

`just deploy` builds the current checkout on Unraid over SSH and runs it as `kitty-kam-dev` on port
8001, using the settings in your local `.env`. It is separate from the production container.
Set `UNRAID_HOST` in `.env` first (see `.env.example`).
