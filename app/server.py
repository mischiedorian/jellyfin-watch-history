"""Watch history of Jellyfin as a heatmap.

Collects from Jellyfin at a fixed interval and keeps its own copy in /data/history.db, because
Jellyfin and its plugins delete old entries. Serves the page and the data on port 8000.

Two sources:
  log        the activity log of Jellyfin, turned into sessions by sessions.py.
  plugin     Playback Reporting: measured watch time without pauses, by default for 3 months.
             Optional. It misses the rest of a title when Jellyfin writes a stop too early, and
             everything without a start, so it only makes the sessions from the log more exact.
"""
import base64
import hmac
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import demo
from sessions import EVENT, rebuild, split_series


def setting(name, default=""):
    return os.environ.get(name, "").strip() or default


DEMO = setting("DEMO", "0").lower() in ("1", "true", "yes")
JELLYFIN = setting("JELLYFIN_URL").rstrip("/")
KEY = setting("JELLYFIN_API_KEY")
ZONE = ZoneInfo(setting("TZ", "UTC"))
DB = setting("DB", "/data/history.db")
MINUTES = max(5, int(setting("COLLECT_MINUTES", "60")))
MIN_MINUTES = int(setting("MIN_MINUTES", "2"))
BACKGROUND = {t.strip().lower() for t in setting("BACKGROUND_TITLES").split(",") if t.strip()}
USER, PASSWORD = setting("PAGE_USER"), setting("PAGE_PASSWORD")
PAGE = Path(__file__).with_name("index.html")

EXACT_EPISODE = re.compile(r"^(?P<series>.*?) - s(?P<s>\d+)e(?P<e>\d+)(?:-e?\d+)? - (?P<name>.*)$")
PLUGIN_QUERY = (
    "select DateCreated,UserId,ItemId,ItemType,ItemName,PlaybackMethod,ClientName,DeviceName,PlayDuration from PlaybackActivity"
)


def log(*text):
    print(datetime.now(ZONE).strftime("%Y-%m-%d %H:%M:%S"), *text, file=sys.stderr, flush=True)


def api(path, body=None):
    req = urllib.request.Request(JELLYFIN + path, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Authorization", f'MediaBrowser Token="{KEY}"')
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def pages(path, size=1000):
    start = 0
    while True:
        items = api(f"{path}&startIndex={start}&limit={size}")["Items"]
        yield from items
        if len(items) < size:
            return
        start += size


def plain(value):
    """Ids come with and without dashes, in both cases."""
    return str(value or "").replace("-", "").lower()


def connect():
    db = sqlite3.connect(DB, timeout=30)
    db.executescript(
        """
        create table if not exists events(id integer primary key, at text, name text, user_id text, item_id text);
        create table if not exists plays(at text, user_id text, item_id text, type text, name text, method text,
                                         client text, device text, seconds integer, primary key(at, user_id, item_id, device));
        create table if not exists items(id text primary key, name text, type text, series text, season integer,
                                         episode integer, minutes real);
        create table if not exists users(id text primary key, name text);
        """
    )
    return db


def collect():
    """Copies everything new. Returns whether the Playback Reporting plugin answered."""
    db = connect()
    try:
        with db:
            for u in api("/Users"):
                db.execute("insert or replace into users values(?,?)", (plain(u["Id"]), u["Name"]))

            # A week of overlap, in case an earlier run was cut short.
            newest, since = db.execute("select max(at) from events").fetchone()[0], ""
            if newest:
                since = "&minDate=" + urllib.parse.quote((datetime.fromisoformat(newest) - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ"))
            for e in pages("/System/ActivityLog/Entries?" + since.lstrip("&")):
                if e["Type"] in ("VideoPlayback", "VideoPlaybackStopped"):
                    db.execute("insert or ignore into events values(?,?,?,?,?)", (e["Id"], e["Date"][:19], e["Name"], plain(e.get("UserId")), plain(e.get("ItemId"))))

            for kind in ("Movie", "Episode"):
                for i in pages(f"/Items?Recursive=true&IncludeItemTypes={kind}&EnableImages=false&EnableUserData=false&SortBy=DateCreated"):
                    db.execute("insert or replace into items values(?,?,?,?,?,?,?)", (
                        plain(i["Id"]), i["Name"], kind, i.get("SeriesName"), i.get("ParentIndexNumber"), i.get("IndexNumber"),
                        (i.get("RunTimeTicks") or 0) / 6e8 or None))

            try:
                rows = api("/user_usage_stats/submit_custom_query", {"CustomQueryString": PLUGIN_QUERY, "ReplaceUserId": False}).get("results") or []
            except urllib.error.HTTPError as e:
                if e.code not in (400, 404, 405):
                    raise
                return False
            for r in rows:
                db.execute(
                    "insert into plays values(?,?,?,?,?,?,?,?,?) on conflict do update set seconds=max(seconds, excluded.seconds)",
                    [r[0][:19], plain(r[1]), plain(r[2]), r[3], r[4], r[5], r[6], r[7], int(r[8] or 0)])
            return True
    finally:
        db.close()


def local(utc):
    return datetime.fromisoformat(utc).replace(tzinfo=timezone.utc).astimezone(ZONE).replace(tzinfo=None)


def match(sessions, measured):
    """Finds the session of every play the plugin measured: {session number: plays}, and the rest."""
    by_title = {}
    for n, s in enumerate(sessions):
        by_title.setdefault((s.title, s.device), []).append(n)
    matched, alone = {}, []
    for play in measured:
        t, _, user, title, device, _ = play
        found = [n for n in by_title.get((title, device), []) if user in (None, sessions[n].user)
                 and sessions[n].start - timedelta(minutes=2) <= t <= sessions[n].end + timedelta(minutes=2)]
        if found:
            # The plugin notes a play some seconds after Jellyfin does.
            matched.setdefault(max(found, key=lambda n: (sessions[n].start <= t + timedelta(seconds=5), sessions[n].start)), []).append(play)
        else:
            alone.append(play)
    return matched, alone


def history():
    """All plays in the form the page needs."""
    db = connect()
    users = dict(db.execute("select id,name from users"))
    items = {r[0]: r[1:] for r in db.execute("select id,name,type,series,season,episode,minutes from items")}
    exact = db.execute("select at,user_id,name,device,seconds from plays order by at").fetchall()
    events = [(local(at), name, item) for at, name, item in db.execute("select at,name,item_id from events order by at, id")]
    db.close()

    if events and not any(EVENT.match(e[1]) for e in events[-50:]):
        log("The activity log is not in English, so it can't be read. See the README.")

    series_names, measured = {i[2] for i in items.values() if i[2]}, []
    for at, user_id, name, device, seconds in exact:
        m = EXACT_EPISODE.match(name)
        if m:
            series_names.add(m["series"])
            label = (m["series"], f"S{int(m['s'])} E{int(m['e'])} · {m['name']}", "s")
        else:
            label = (name, "", "m")
        title = f"{m['series']} - {m['name']}" if m else name
        measured.append((datetime.fromisoformat(at), seconds / 60, users.get(user_id), title, device, label))

    lengths = {(f"{i[2]} - {i[0]}" if i[2] else i[0]): i[5] for i in items.values() if i[5]}
    sessions = rebuild(events, lengths)
    matched, alone = match(sessions, measured)
    split = split_series({s.title for s in sessions}, series_names)

    # The last value: 1 measured, 0 worked out from the log, -1 with an unknown start.
    rows = [(t, minutes, user or "deleted user", *label, device, 1) for t, minutes, user, _, device, label in alone]
    for n, session in enumerate(sessions):
        minutes, exactly, known = session.minutes, -1 if session.about else 0, items.get(session.item)
        if n in matched:
            minutes, label = sum(p[1] for p in matched[n]), matched[n][0][5]
            exactly = 1
            if session.first_stop and session.end > session.first_stop:
                rest = (session.end - session.first_stop).total_seconds() / 60
                minutes, exactly = max(minutes, min(minutes + rest, session.longest)), 0
        elif known and known[2]:
            number = f"S{known[3]} E{known[4]} · " if known[3] is not None and known[4] is not None else ""
            label = (known[2], number + known[0], "s")
        elif session.title in split:
            label = (*split[session.title], "s")
        else:
            label = (session.title, "", "m")
        rows.append((session.start, minutes, session.user, *label, session.device, exactly))

    plays = [[r[0].strftime("%Y-%m-%dT%H:%M"), round(r[1]), *r[2:], int(r[3].lower() in BACKGROUND)]
             for r in sorted(rows, key=lambda r: r[0]) if r[1] >= MIN_MINUTES]
    return answer(plays)


def answer(plays):
    data = {"generated": datetime.now(ZONE).strftime("%Y-%m-%dT%H:%M"), "every": MINUTES, "plays": plays}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


class State:
    body = answer([])
    ok = 0.0
    error = "not collected yet"


def loop():
    while True:
        try:
            if DEMO:
                State.body = answer(demo.plays(datetime.now(ZONE).replace(tzinfo=None)))
            else:
                plugin = collect()
                State.body = history()
                log(f"collected, {len(json.loads(State.body)['plays'])} plays" + ("" if plugin else ", without the Playback Reporting plugin"))
            State.ok, State.error = time.time(), ""
        except Exception as e:  # keep serving the last good data
            State.error = f"{type(e).__name__}: {e}"
            log("collecting failed:", State.error)
            if not State.ok:
                try:
                    State.body = history()
                except Exception:
                    pass
        time.sleep(300 if State.error else MINUTES * 60)


class Handler(BaseHTTPRequestHandler):
    def allowed(self):
        if not PASSWORD:
            return True
        want = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
        return hmac.compare_digest(self.headers.get("Authorization", "").encode(), want.encode())

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/health":
            fresh = time.time() - State.ok < MINUTES * 180
            self.answer(200 if fresh else 503, "text/plain", b"ok" if fresh else b"no fresh data, see the log")
        elif not self.allowed():
            self.answer(401, "text/plain", b"sign in", ("WWW-Authenticate", 'Basic realm="Watch history", charset="UTF-8"'))
        elif path == "/":
            self.answer(200, "text/html; charset=utf-8", PAGE.read_bytes())
        elif path == "/data.json":
            self.answer(200, "application/json; charset=utf-8", State.body)
        else:
            self.answer(404, "text/plain", b"not found")

    def answer(self, code, kind, body, *headers):
        self.send_response(code)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                            ("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'"), *headers):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    if not DEMO and not (JELLYFIN and KEY):
        sys.exit("Set JELLYFIN_URL and JELLYFIN_API_KEY in .env, or DEMO=1 to try it with invented data.")
    if PASSWORD and not USER:
        sys.exit("PAGE_PASSWORD is set, so PAGE_USER is needed too.")
    threading.Thread(target=loop, daemon=True).start()
    log("listening on port 8000" + (", demo data" if DEMO else ""))
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()


if __name__ == "__main__":
    main()
