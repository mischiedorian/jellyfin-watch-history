"""Runs the collector against a small fake Jellyfin."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

os.environ.update(TZ="Europe/Berlin", BACKGROUND_TITLES="Fireplace", JELLYFIN_API_KEY="test", DB=str(Path(tempfile.mkdtemp()) / "history.db"))
sys.path.insert(0, str(Path(__file__).parents[1] / "app"))
import server  # noqa: E402


def entry(number, date, name, kind="VideoPlayback"):
    return {"Id": number, "Date": date + ".0000000Z", "Name": name, "Type": kind, "UserId": "U-1"}


class Fake(BaseHTTPRequestHandler):
    plugin = True
    log = [
        entry(1, "2026-01-01T19:00:00", "anna is playing Dark - Secrets on TV"),
        entry(2, "2026-01-01T19:50:00", "anna has finished playing Dark - Secrets on TV", "VideoPlaybackStopped"),
        entry(3, "2026-02-01T19:00:00", "anna is playing Up on TV"),
        entry(4, "2026-02-01T20:00:00", "anna has finished playing Up on TV", "VideoPlaybackStopped"),
    ]

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/Users":
            self.send([{"Id": "U-1", "Name": "anna"}])
        elif path == "/System/ActivityLog/Entries":
            self.send({"Items": self.log})
        elif "Episode" in self.path:
            self.send({"Items": [{"Id": "e1", "Name": "Secrets", "SeriesName": "Dark", "ParentIndexNumber": 1, "IndexNumber": 1, "RunTimeTicks": 3 * 10**10}]})
        else:
            self.send({"Items": []})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if not self.plugin:
            return self.send({}, 404)
        self.send({"results": [
            ["2026-02-01 20:00:00.123", "u1", "f1", "Movie", "Up", "DirectPlay", "Web", "TV", "3300"],
            ["2026-02-02 20:00:00.123", "u1", "f2", "Movie", "Fireplace", "DirectPlay", "Web", "TV", "6000"],
            ["2026-02-03 20:00:00.123", "u1", "f1", "Movie", "Up", "DirectPlay", "Web", "TV", "30"]]})

    def send(self, data, code=200):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Collect(unittest.TestCase):
    def setUp(self):
        Path(server.DB).unlink(missing_ok=True)
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        server.JELLYFIN = f"http://127.0.0.1:{self.fake.server_port}"

    def tearDown(self):
        self.fake.shutdown()
        self.fake.server_close()
        Fake.plugin = True

    def plays(self):
        plugin = server.collect()
        return plugin, json.loads(server.history())["plays"]

    def test_plugin_and_log_together(self):
        plugin, plays = self.plays()
        self.assertTrue(plugin)
        self.assertEqual(plays, [
            ["2026-01-01T20:00", 50, "anna", "Dark", "Secrets", "s", "TV", 0, 0],
            ["2026-02-01T20:00", 55, "anna", "Up", "", "m", "TV", 1, 0],
            ["2026-02-02T20:00", 100, "anna", "Fireplace", "", "m", "TV", 1, 1]])

    def test_plugin_missed_the_rest(self):
        late = entry(5, "2026-02-01T20:40:00", "anna has finished playing Up on TV", "VideoPlaybackStopped")
        with mock.patch.object(Fake, "log", Fake.log + [late]):
            plays = self.plays()[1]
        self.assertEqual([(p[3], p[1], p[7]) for p in plays], [("Dark", 50, 0), ("Up", 95, 0), ("Fireplace", 100, 1)])

    def test_without_the_plugin(self):
        Fake.plugin = False
        plugin, plays = self.plays()
        self.assertFalse(plugin)
        self.assertEqual([(p[3], p[1]) for p in plays], [("Dark", 50), ("Up", 60)])

    def test_collecting_twice_adds_nothing(self):
        self.assertEqual(self.plays(), self.plays())


if __name__ == "__main__":
    unittest.main()
