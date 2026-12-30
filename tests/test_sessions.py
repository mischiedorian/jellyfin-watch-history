import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "app"))
from sessions import rebuild, split_series  # noqa: E402

START = datetime(2026, 1, 1, 20, 0)


def event(minute, text):
    return START + timedelta(minutes=minute), text, ""


def minutes(events, lengths=None):
    return [(s.title, round(s.minutes)) for s in rebuild(events, lengths or {})]


class Rebuild(unittest.TestCase):
    def test_start_and_stop(self):
        events = [event(0, "anna is playing Dark - Secrets on TV"), event(50, "anna has finished playing Dark - Secrets on TV")]
        session = rebuild(events, {})[0]
        self.assertEqual((session.start, session.minutes, session.user, session.title, session.device, session.about), (START, 50, "anna", "Dark - Secrets", "TV", False))

    def test_a_stop_can_come_too_early(self):
        # Jellyfin writes one when the app reports nothing for five minutes.
        events = [event(0, "anna is playing Up on TV"), event(30, "anna has finished playing Up on TV"), event(90, "anna has finished playing Up on TV")]
        self.assertEqual(minutes(events), [("Up", 90)])

    def test_a_much_later_stop_is_ignored(self):
        events = [event(0, "anna is playing Up on TV"), event(30, "anna has finished playing Up on TV"), event(600, "anna has finished playing Up on TV")]
        self.assertEqual(minutes(events, {"Up": 100}), [("Up", 30)])

    def test_missing_start_is_worked_out_from_the_length(self):
        events = [event(t, "anna has finished playing Up on TV") for t in (150, 180, 220)]
        session = rebuild(events, {"Up": 100})[0]
        self.assertEqual((session.start, session.minutes, session.about), (START + timedelta(minutes=120), 100, True))

    def test_missing_start_is_not_before_the_title_that_played_earlier(self):
        events = [event(0, "anna is playing Heat on TV"), event(60, "anna has finished playing Heat on TV"), event(90, "anna has finished playing Up on TV")]
        self.assertEqual(minutes(events, {"Up": 100}), [("Heat", 60), ("Up", 30)])

    def test_skipping_through_a_film_is_one_session(self):
        events = [event(0, "anna is playing Up on TV"), event(5, "anna is playing Up on TV"), event(90, "anna has finished playing Up on TV")]
        self.assertEqual(minutes(events), [("Up", 90)])

    def test_not_longer_than_the_title(self):
        events = [event(0, "anna is playing Up on TV"), event(600, "anna has finished playing Up on TV")]
        self.assertEqual(minutes(events, {"Up": 100}), [("Up", 100)])

    def test_missing_stop_ends_with_the_next_title(self):
        events = [event(0, "anna is playing Up on TV"), event(40, "anna is playing Heat on TV"), event(60, "anna has finished playing Heat on TV")]
        self.assertEqual(minutes(events), [("Up", 40), ("Heat", 20)])

    def test_missing_stop_without_a_next_title_is_left_out(self):
        self.assertEqual(minutes([event(0, "anna is playing Up on TV")]), [])

    def test_people_are_kept_apart(self):
        events = [event(0, "anna is playing Up on TV"), event(5, "ben is playing Up on TV"), event(10, "ben has finished playing Up on TV"), event(20, "anna has finished playing Up on TV")]
        self.assertEqual(minutes(events), [("Up", 20), ("Up", 5)])

    def test_other_messages_are_ignored(self):
        self.assertEqual(minutes([event(0, "anna is online from TV")]), [])


class SplitSeries(unittest.TestCase):
    def test_known_series_and_several_episodes(self):
        titles = {"Dark - Secrets", "Veep - Fundraiser", "Veep - Catherine", "Dune - Part Two"}
        self.assertEqual(split_series(titles, {"Dark"}), {
            "Dark - Secrets": ("Dark", "Secrets"), "Veep - Fundraiser": ("Veep", "Fundraiser"), "Veep - Catherine": ("Veep", "Catherine")})


if __name__ == "__main__":
    unittest.main()
