import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import portfolio_preferences as prefs


class PreferencesTests(unittest.TestCase):
    def test_save_and_read(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(prefs, "PATH", Path(tmp) / "prefs.json"):
            saved = prefs.save({"projects":{"15":{"priority":"high","pin":"top","stage":"Согласование",
                                                   "task":"Прочитать","done":["hr"]}},
                                "order":["15","01"],"mode":"manual","focus":{"date":"2026-12-22","ids":["15"],"done":[]}})
            self.assertEqual(prefs.read(), saved)
            self.assertEqual(saved["focus"]["ids"], ["15"])
            self.assertEqual(saved["projects"]["15"]["done"], ["hr"])

    def test_reject_invalid_pin(self):
        with self.assertRaises(ValueError):
            prefs.save({"projects":{"15":{"pin":"invalid"}}})


if __name__ == "__main__":
    unittest.main()
