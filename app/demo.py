"""Invented data, to try the page without a Jellyfin server."""
import random
from datetime import datetime, timedelta

SERIES = {
    "Harbour Lights": (45, 40), "The Long Orbit": (52, 30), "Kitchen Rivals": (60, 24), "Small Town Files": (42, 60),
    "Paper Kingdom": (55, 16), "Night Shift": (24, 90), "Northern Line": (48, 20), "The Beekeepers": (30, 36),
}
FILMS = {
    "A Quiet Harvest": 112, "Midnight in Lisbon": 98, "The Glass Mountain": 131, "Runaway Comet": 124, "Letters to Ada": 105,
    "The Last Lighthouse": 118, "Copper Sky": 109, "Dancing Bears": 94, "Second Winter": 127, "The Cartographer": 142,
}
USERS = [("Anna", 6), ("Ben", 4), ("Kids", 2)]
DEVICES = ["Living room", "iPad", "Bedroom TV"]


def plays(now):
    """Rows as the page expects them, for the last three years."""
    rnd, rows, episode = random.Random(7), [], {name: 0 for name in SERIES}
    day, favourite = datetime(now.year - 2, 3, 4), "Night Shift"
    while day.date() <= now.date():
        if day.day == 1:
            favourite = rnd.choice(list(SERIES))
        busy = 0.8 if day.weekday() >= 4 else 0.55
        if day.month in (6, 7):
            busy -= 0.3
        if rnd.random() < busy:
            start = day.replace(hour=rnd.choice([12, 17, 18, 19, 20, 20, 21, 21]), minute=rnd.randrange(60))
            user = rnd.choices([u for u, _ in USERS], [w for _, w in USERS])[0]
            device = rnd.choice(DEVICES)
            if rnd.random() < (0.4 if day.weekday() >= 4 else 0.08):
                name = rnd.choice(list(FILMS))
                rows.append((start, FILMS[name] - rnd.randrange(6), user, name, "", "m", device))
            else:
                name = favourite if rnd.random() < 0.7 else rnd.choice(list(SERIES))
                length, total = SERIES[name]
                for _ in range(rnd.choice([1, 1, 2, 2, 3])):
                    number = episode[name] % total
                    episode[name] += 1
                    rows.append((start, length - rnd.randrange(3), user, name, f"S{number // 10 + 1} E{number % 10 + 1} · Episode {number % 10 + 1}", "s", device))
                    start += timedelta(minutes=length + 2)
        if day.month == 12 and day.day in (24, 25):
            rows.append((day.replace(hour=15), 240, "Anna", "Fireplace", "", "m", "Living room"))
        day += timedelta(days=1)
    rows = [r for r in rows if r[0] <= now]
    return [[r[0].strftime("%Y-%m-%dT%H:%M"), *r[1:], 1, int(r[3] == "Fireplace")] for r in rows]
