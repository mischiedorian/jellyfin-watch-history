"""Rebuilds watch sessions from the activity log of Jellyfin.

The log only says "anna is playing Dark - Secrets on TV" and "anna has finished playing …".
Nothing here talks to the network or the database, so it is easy to test.
"""
import collections
import re
import statistics
from datetime import timedelta

EVENT = re.compile(r"^(?P<user>.*?) (?P<kind>is playing|has finished playing) (?P<title>.*) on (?P<device>.*)$")

# The usual length in minutes when nothing better is known, for example after a title was deleted.
EPISODE = 60
FILM = 150
# A sitting can take this much longer than the title, because of pauses.
PAUSES = 2.5

# minutes: watched. first_stop: None when it never came. about: the start is not in the log.
Session = collections.namedtuple("Session", "start minutes user title device item first_stop end longest about")


def usual_lengths(parsed, lengths):
    """Minutes by title. For unknown episodes, what the other episodes of the series take."""
    known = collections.defaultdict(list)
    for title, minutes in lengths.items():
        if " - " in title:
            known[title.split(" - ", 1)[0]].append(minutes)
    seen, started = collections.defaultdict(list), {}
    for t, user, device, title, starts, _ in parsed:
        if starts:
            started[(user, device)] = (title, t)
        else:
            begin = started.pop((user, device), None)
            if begin and begin[0] == title and " - " in title:
                minutes = (t - begin[1]).total_seconds() / 60
                if 10 <= minutes <= 120:
                    seen[title.split(" - ", 1)[0]].append(minutes)

    def length(title):
        if title in lengths:
            return lengths[title]
        if " - " not in title:
            return FILM
        head = title.split(" - ", 1)[0]
        if known[head]:
            return statistics.median(known[head])
        if len(seen[head]) >= 4:
            # Many are cut short, so the longer ones show the real length.
            return sorted(seen[head])[int(len(seen[head]) * 0.8)]
        return EPISODE

    return length


def rebuild(events, lengths):
    """events: (time, message, item id) in order. lengths: minutes by title. Returns Sessions.

    A session runs from a start to the last stop before something else plays on the device.
    The first stop is often not the end: when an app reports no progress for five minutes,
    Jellyfin writes a stop although the title goes on, and it never writes another start.
    Sometimes the start is missing altogether.
    """
    parsed = []
    for t, message, item in events:
        m = EVENT.match(message)
        if m:
            parsed.append((t, m["user"], m["device"], m["title"], m["kind"] == "is playing", item))
    length = usual_lengths(parsed, lengths)
    devices = collections.defaultdict(list)
    for e in parsed:
        devices[(e[1], e[2])].append(e)

    sessions = []
    for (user, device), group in devices.items():
        current, before, ended = None, None, {}

        def finish(until=None):
            """until: when something else started, for a session without a stop."""
            nonlocal current
            if not current:
                return
            c, current = current, None
            start, end = c["start"], c["end"]
            if end is None:
                # It ended when something else started. After a longer time nobody knows.
                if until is None or until - c["start"] > timedelta(minutes=c["longest"] * PAUSES):
                    return
                end = until
            if start is None:
                start = end - timedelta(minutes=c["longest"])
                if c["before"] and c["before"] > start:
                    start = c["before"]
            ended[c["title"]] = end
            minutes = min((end - start).total_seconds() / 60, c["longest"])
            sessions.append(Session(start, minutes, user, c["title"], device, c["item"], c["first_stop"], end, c["longest"], c["start"] is None))

        for t, _, _, title, starts, item in group:
            same = current and current["title"] == title
            limit = timedelta(minutes=length(title) * PAUSES)
            if starts:
                # Skipping through a title gives several starts without a stop.
                if not (same and current["end"] is None and t - current["start"] <= limit):
                    finish(until=t)
                    current = {"title": title, "start": t, "end": None, "first_stop": None, "item": item, "longest": length(title), "before": before}
            elif same:
                begin = current["start"] or current["first_stop"]
                if current["end"] is None or t - begin <= limit:
                    current["end"] = t
                    current["first_stop"] = current["first_stop"] or t
            elif not (title in ended and t - ended[title] <= limit):
                finish(until=t)
                current = {"title": title, "start": None, "end": t, "first_stop": t, "item": item, "longest": length(title), "before": before}
            before = t
        finish()
    return sorted(sessions, key=lambda s: s.start)


def split_series(titles, series_names):
    """Splits "Series - Episode". A film can have a dash in its name too, so the first part
    only counts as a series when it is a known one or has several episodes."""
    episodes = collections.defaultdict(set)
    for title in titles:
        if " - " in title:
            episodes[title.split(" - ", 1)[0]].add(title)
    result = {}
    for title in titles:
        head, dash, tail = title.partition(" - ")
        if dash and (head in series_names or len(episodes[head]) > 1):
            result[title] = (head, tail)
    return result
