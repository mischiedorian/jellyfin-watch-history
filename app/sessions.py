"""Rebuilds watch sessions from the activity log of Jellyfin.

The log only says "anna is playing Dark - Secrets on TV" and "anna has finished playing …".
Nothing here talks to the network or the database, so it is easy to test.
"""
import collections
import re

EVENT = re.compile(r"^(?P<user>.*?) (?P<kind>is playing|has finished playing) (?P<title>.*) on (?P<device>.*)$")

# The longest a title can play when its real length is unknown, for example after it was deleted.
LONGEST_EPISODE = 100
LONGEST_FILM = 200


def rebuild(events, lengths):
    """events: (time, message, item id) in order. lengths: minutes by title.

    Returns sessions as (start, minutes, user, title, device, item id). A session runs from a
    start to the first stop after it. Apps report several starts when you skip through a film,
    and more stops later, when they disconnect; those are ignored.
    """
    groups = collections.defaultdict(list)
    by_device = collections.defaultdict(list)
    for t, message, item in events:
        m = EVENT.match(message)
        if not m:
            continue
        groups[(m["user"], m["title"])].append((t, m["kind"] == "is playing", m["device"], item))
        by_device[(m["user"], m["device"])].append((t, m["title"]))

    sessions = []
    for (user, title), group in groups.items():
        known = lengths.get(title)
        longest = known * 1.1 if known else (LONGEST_EPISODE if " - " in title else LONGEST_FILM)

        def add(begin, end):
            minutes = (end - begin[0]).total_seconds() / 60
            sessions.append((begin[0], min(minutes, longest), user, title, begin[2], begin[3]))

        def add_without_stop(begin):
            # It ended when something else started on the same device. Otherwise nobody knows.
            for t, other in by_device[(user, begin[2])]:
                if t > begin[0] and other != title:
                    if (t - begin[0]).total_seconds() / 60 <= longest:
                        add(begin, t)
                    return

        begin = None
        for event in group:
            if event[1]:
                if begin and (event[0] - begin[0]).total_seconds() / 60 > longest:
                    add_without_stop(begin)
                    begin = None
                begin = begin or event
            elif begin:
                add(begin, event[0])
                begin = None
        if begin:
            add_without_stop(begin)
    return sorted(sessions, key=lambda s: s[0])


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
