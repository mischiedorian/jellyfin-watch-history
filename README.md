# Jellyfin watch history

A small dashboard that shows what was watched on your [Jellyfin](https://jellyfin.org) server, as a heatmap by day, month and year.

![A square for every day, with the episodes watched on the chosen day](docs/days.png)

- Click a day, month or year to see what was watched and for how long.
- Filter by person, and by series or films.
- See at which hours and weekdays you watch most.
- Works without plugins, and gets a bit more exact with the Playback Reporting plugin.
- Keeps its own copy of the history, so it stays when Jellyfin deletes old entries.
- One container with about 20 MB of memory. No external services, no dependencies besides Python.
- Light and dark, desktop and phone.

<details>
<summary>Months, in light mode</summary>

![Hours per month, with the most watched titles of the chosen month](docs/months.png)

</details>

<details>
<summary>On a phone</summary>

<img src="docs/phone.png" width="320" alt="The calendar on a phone, with the episodes of the chosen day in a panel at the bottom">

</details>

The screenshots show invented data.

## Install

You need Docker with Compose and a Jellyfin server.

1. Download it and create your settings file:

   ```bash
   git clone https://github.com/mischiedorian/jellyfin-watch-history.git
   cd jellyfin-watch-history
   cp .env.example .env
   chmod 600 .env
   ```

2. In Jellyfin, open **Dashboard > API Keys**, add a key and give it a name such as `watch-history`.

3. Open `.env` and fill in `JELLYFIN_URL`, `JELLYFIN_API_KEY` and `TZ`.

4. Start it:

   ```bash
   docker compose up -d --build
   ```

5. Open `http://<address of this machine>:8055`. The first collection takes a few seconds, or longer for a large library. Reload the page if it is still empty.

To look at it first without a Jellyfin server, set `DEMO=1` in `.env`.

## Settings

All settings are in `.env`. After a change, run `docker compose up -d` again.

| Setting | Default | What it does |
|---|---|---|
| `JELLYFIN_URL` | required | Address of Jellyfin as seen from the container, such as `http://192.168.1.10:8096`. Not `localhost`. |
| `JELLYFIN_API_KEY` | required | The key from step 2. |
| `TZ` | `UTC` | Your [time zone](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones). It has to be the same as on the Jellyfin server. |
| `PORT` | `8055` | Port of the page. |
| `PAGE_USER`, `PAGE_PASSWORD` | empty | Sign-in for the page. Empty means no sign-in. |
| `BACKGROUND_TITLES` | empty | Titles that only run in the background, separated by commas, such as `Fireplace,Aquarium`. They are hidden until you include them on the page. |
| `COLLECT_MINUTES` | `60` | How often to collect, at least 5. |
| `MIN_MINUTES` | `2` | Shorter plays are left out. |
| `DEMO` | `0` | `1` shows invented data. |

## Privacy and security

- **The page shows what everyone on your server watched, and when.** Tell the people who use it.
- **Without `PAGE_PASSWORD`, anyone who can reach the port can read it.** Set one, or put the page behind a reverse proxy with a login.
- The built-in sign-in does not encrypt anything. Don't open the port to the internet; use HTTPS through a reverse proxy, or a VPN.
- A Jellyfin API key gives full access to the server. Keep `.env` private. You can delete the key in Jellyfin at any time.
- The dashboard only reads from Jellyfin. It changes nothing there and sends nothing anywhere else.

## Where the history comes from

| Source | What it adds | How far back |
|---|---|---|
| Activity log of Jellyfin | When something was started and stopped | As long as Jellyfin keeps its log |
| [Playback Reporting](https://github.com/jellyfin/jellyfin-plugin-playback_reporting) plugin, optional | Measured watch time, without pauses | From the day you install it |

**The times are good estimates, not exact.** When an app reports no progress for five minutes, Jellyfin notes that the title was stopped, although it may still be playing. This happens with Infuse, for example. The plugin then misses the rest. The dashboard notices when Jellyfin notes another stop later, and counts the title up to there, at most for its full length. Pauses can be counted in that case.

Sometimes Jellyfin never notes the start. The dashboard then works it out from the end and the length, and shows it as "about 18:56".

As a check, 46 titles on one server were compared with how far Jellyfin says they were watched. The average difference was 1% of the length, and 35 of them were within 15%.

Jellyfin only shortens its activity log when the scheduled task **Clean Activity Log** runs, which has no schedule by default. The plugin deletes entries after 3 months by default. Once the dashboard has collected something, it keeps it.

To add the plugin, install **Playback Reporting** under **Dashboard > Plugins** and restart Jellyfin. The dashboard finds it by itself.

## Backup, update, remove

The history is in the Docker volume `history`. To copy it to the current folder:

```bash
docker compose stop
docker compose cp jellyfin-watch-history:/data/history.db ./history.db
docker compose start
```

To update:

```bash
git pull
docker compose up -d --build
```

To remove it, `docker compose down` keeps the history and `docker compose down -v` deletes it.

## When something is wrong

Start with `docker compose logs`.

| What you see | What to do |
|---|---|
| `Connection refused` or `timed out` | `JELLYFIN_URL` is not reachable from the container. Use the IP address of the server, and check its firewall. |
| `HTTP Error 401` | The API key is wrong or was deleted. |
| `The activity log is not in English` | Jellyfin writes the log in its display language, and only English can be read. Set it to English under **Dashboard > General**, or install the plugin. Older entries in another language are not shown. |
| Times are off by some hours | `TZ` differs from the time zone of the Jellyfin server. |
| `without the Playback Reporting plugin` | Not an error. The times are worked out from the activity log. |

## Development

Python's standard library is all it needs, version 3.9 or newer.

```bash
python3 -m unittest discover -s tests
DEMO=1 python3 app/server.py   # http://localhost:8000
```

| File | What it does |
|---|---|
| `app/server.py` | Collects from Jellyfin, stores it, and serves the page |
| `app/sessions.py` | Works out watch sessions from the activity log |
| `app/index.html` | The page |
| `app/demo.py` | The invented data |

Tested with Jellyfin 12.4. This project is not affiliated with Jellyfin.

## License

[MIT](LICENSE)
