"""Offline regression checks. Run python -m unittest discover -s tests with the build dependencies installed."""

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from citypack import art, data, device, fetch, hosting


class BoardTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg = {
            "slug": "test",
            "city": "Sydney",
            "country": "AU",
            "home": {"query": "Surry Hills, Sydney", "label": "Surry Hills"},
            "visit": {"to": ["SYD"]},
            "board": {"blocks": ["music"]},
        }
        self.api = self.enterContext(patch.object(data, "P"))
        self.anchor = {"name": "Nearby shop", "timezone": "UTC", "latitude": -33.88, "longitude": 151.2}
        self.api.places.return_value = [self.anchor]
        self.api.images.return_value = []
        self.items = []
        self.enterContext(patch.object(data, "city_list", return_value={"items": self.items}))
        self.wx = self.enterContext(
            patch.object(
                data, "weather", return_value={"temp": 20, "unit": "C", "sky": "Clear", "wind": "", "tomorrow": ""}
            )
        )

    def test_setup_with_only_a_destination_and_failed_weather(self):
        self.wx.side_effect = TimeoutError()
        board = data.run(self.cfg, self.folder)
        self.api.flights.assert_not_called()
        self.assertEqual(board["fares"], [])
        self.assertIsNone(board["weather"]["temp"])

    def test_unpriced_itineraries_do_not_drop_other_dates(self):
        self.cfg["visit"]["from"] = ["SFO"]
        leg = {
            "departure_airport": "SFO",
            "departure_time": "2026-12-18 12:30",
            "segments": [{"flight_number": "QF 74"}],
        }
        unpriced = [{"outbound": leg}, {"outbound": leg, "price": None}]
        self.api.flights.side_effect = [
            unpriced,
            [],
            [],
            unpriced + [{"outbound": leg, "price": p} for p in (510, 405)],
        ]
        self.assertEqual([f["p"] for f in data.run(self.cfg, self.folder)["fares"]], [405])

    def test_distance_uses_search_center_and_incomplete_places_are_skipped(self):
        home = self.cfg["home"]["query"]

        def lookup(query, near, country, km, n):
            self.assertEqual(near, home)
            if query == home:
                return [{"name": "Missing coordinates"}, self.anchor]
            return [{"name": query.split(",")[0], "distance_km": 6.1 if query.startswith("Far") else 0.8}]

        self.api.places.side_effect = lookup
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        for title in ("Near Hall", "Far Hall", "Impossible date"):
            self.items.append(
                dict(
                    kind="event",
                    title=title,
                    area="CBD",
                    place=title,
                    flap="",
                    status="",
                    why="",
                    date="2026-02-30" if title == "Impossible date" else today,
                    until="",
                    time="",
                    price="",
                    outlet="",
                    **{"for": "music"},
                )
            )
        events = data.run(self.cfg, self.folder)["events"]
        self.assertEqual([(e["venue"], e["walk"]) for e in events], [("Near Hall", 10)])


class GiftTests(unittest.TestCase):
    def test_similar_gift_names_never_share_a_folder(self):
        folder = "g/sam-london-abc"
        blobs = {f"{folder}/gift.json": "config", f"{folder}/board.json": "board"}
        with patch.object(hosting, "_blobs", return_value=blobs):
            self.assertEqual(hosting.find("sam"), (None, {}))
            self.assertEqual(hosting.board_url("sam-london"), "board")
            blobs["g/sam-london-def/gift.json"] = "duplicate"
            with self.assertRaises(ValueError):
                hosting.find("sam-london")

    def test_failed_publish_keeps_previous_photos(self):
        state = {"photos": {"old": {"url": "photo"}}}
        with (
            patch.object(data, "run", return_value={"photos": {}, "tz": "UTC"}),
            patch.object(hosting, "_put_json", side_effect=TimeoutError),
            patch.object(hosting, "delete_blob") as delete,
        ):
            with self.assertRaises(TimeoutError):
                hosting.full({"home": {"query": "London"}}, "g/example-abc", state, dt.datetime.now(dt.timezone.utc))
            delete.assert_not_called()

    def test_embedded_data_stays_inside_its_script(self):
        content = {"title": "Rock & roll </ScRiPt> <b>live</b>"}
        encoded = device.script_json(content)
        self.assertNotIn("<", encoded)
        self.assertEqual(json.loads(encoded), content)


class ImageTests(unittest.TestCase):
    def test_redirect_is_checked_before_connecting(self):
        with (
            patch.object(fetch.socket, "getaddrinfo") as resolve,
            patch.object(fetch.urllib3, "HTTPSConnectionPool") as pool,
        ):
            resolve.side_effect = [[(None, None, None, None, (ip, 443))] for ip in ("1.1.1.1", "127.0.0.1")]
            response = pool.return_value.__enter__.return_value.urlopen.return_value.__enter__.return_value
            response.get_redirect_location.return_value = "https://second.example/image"
            self.assertIsNone(fetch.download("https://first.example/image", None))
            self.assertEqual(resolve.call_count, 2)
            self.assertEqual(pool.call_count, 1)
            self.assertEqual(pool.call_args.args[0], "1.1.1.1")

    def test_no_photos_can_be_retried(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(art.P, "images", return_value=[]) as images:
            cache = Path(tmp) / "skyline_candidates.json"
            for _ in range(2):
                with self.assertRaisesRegex(SystemExit, "No usable skyline"):
                    art.skyline_reference({"skyline": {"view": "Sydney"}}, Path(tmp))
                self.assertFalse(cache.exists())
            self.assertEqual(images.call_count, 2)
