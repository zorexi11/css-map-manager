import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from banana import GAME, MAPS, Banana, added_year, allowed_url, screenshots
from favorites import Favorites


def map_row(map_id, name="Test Map", timestamp=1200000000):
    return {"_idRow": map_id, "_sName": name, "_aGame": {"_idRow": GAME}, "_bHasFiles": True,
            "_aRootCategory": {"_sProfileUrl": f"https://gamebanana.com/mods/cats/{MAPS}"},
            "_tsDateAdded": timestamp}


class CatalogTest(unittest.TestCase):
    def test_multicall_associates_counters_with_map_ids_and_preserves_zero(self):
        api = Banana()
        with patch.object(api, "get", return_value=[[2345, 0], {"error": "missing"}, [54, 2]]) as get:
            stats = api.map_stats([11, 12, 13])
        self.assertEqual(stats, {11: {"_nDownloadCount": 2345, "_nLikeCount": 0},
                                 13: {"_nDownloadCount": 54, "_nLikeCount": 2}})
        url, kind, *_ = get.call_args.args
        self.assertTrue(allowed_url(url, kind))
        self.assertFalse(allowed_url("https://files.gamebanana.com/Core/Item/Data", kind))
        self.assertEqual(parse_qs(urlsplit(url).query)["itemid[]"], ["11", "12", "13"])

    def test_rank_keeps_server_positions_when_filter_excludes_maps(self):
        api = Banana()
        feed = {"_aMetadata": {"_nPerpage": 24, "_nRecordCount": 72},
                "_aRecords": [map_row(11, timestamp=1700000000), map_row(12)]}
        with patch.object(api, "api", return_value=feed) as fetch, patch.object(api, "map_stats") as stats:
            stats.return_value = {12: {"_nDownloadCount": 223, "_nLikeCount": 9}}
            rows, more, warning = api.browse("", MAPS, "Likes", 2010, 2)
        self.assertEqual(fetch.call_args.kwargs["_sSort"], "Generic_MostLiked")
        stats.assert_called_once_with([12])
        self.assertEqual((rows[0]["rank"], rows[0]["_nDownloadCount"], more, warning), (26, 223, True, ""))

    def test_stats_failure_leaves_catalog_and_feed_likes_usable(self):
        api = Banana()
        feed = {"_aMetadata": {"_nPerpage": 24}, "_aRecords": [dict(map_row(1), _nLikeCount=5)]}
        with patch.object(api, "api", return_value=feed), patch.object(
            api, "map_stats", side_effect=ValueError("rate limit"),
        ):
            rows, _, warning = api.browse("", MAPS, "Downloads", None, 1)
        self.assertEqual(rows[0]["_nLikeCount"], 5)
        self.assertNotIn("_nDownloadCount", rows[0])
        self.assertIn("rate limit", warning)

    def test_incomplete_dates_are_shown_without_year_but_excluded_by_year_filter(self):
        api = Banana()
        records = [map_row(i, timestamp=timestamp) for i, timestamp in
                   enumerate((1200000000, None, "unknown", 10**30), 1)]
        feed = {"_aMetadata": {"_nPerpage": 24}, "_aRecords": records}
        with patch.object(api, "api", return_value=feed), patch.object(api, "map_stats", return_value={}):
            unfiltered, _, _ = api.browse("", MAPS, "Downloads", None, 1)
            filtered, _, _ = api.browse("", MAPS, "Downloads", 2010, 1)
        self.assertEqual([added_year(row) for row in unfiltered], [2008, None, None, None])
        self.assertEqual([row["_idRow"] for row in filtered], [1])

    def test_null_screenshot_list_is_empty(self):
        self.assertEqual(screenshots({"_aPreviewMedia": {"_aImages": None}}), [])

    def test_favorites_survive_restart_and_can_be_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "favorites.json"
            initial = Favorites(path)
            self.assertTrue(initial.toggle(dict(map_row(11, "Übergröße"), _nDownloadCount=2345, rank=1)))
            stored = Favorites(path)
            self.assertEqual(stored.matching("ÜBER")[0]["_nDownloadCount"], 2345)
            self.assertNotIn("rank", stored.rows["11"])
            self.assertEqual(stored.matching("rats"), [])
            self.assertFalse(stored.toggle(map_row(11)))
            self.assertEqual(Favorites(path).rows, {})

    def test_corrupted_favorites_are_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "favorites.json"
            original = json.dumps({"other": True})
            path.write_text(original, encoding="utf-8")
            stored = Favorites(path)
            with self.assertRaises(ValueError):
                stored.toggle(map_row(11))
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
