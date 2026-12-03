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

## Nginx Proxy Manager

Point a proxy host at `<unraid-host>:8000`. Enable **Websockets Support** (needed for live video),
and add an Access List or HTTPS as you like.

## Dev instance (optional)

`just deploy` builds the current checkout on Unraid over SSH and runs it as `kitty-kam-dev` on port
8001, using the settings in your local `.env`. It is separate from the production container.
Set `UNRAID_HOST` in `.env` first (see `.env.example`).
