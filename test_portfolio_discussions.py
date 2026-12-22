import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import portfolio_discussions as discussions


class DiscussionTests(unittest.TestCase):
    def test_merge_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(discussions, "PATH", Path(tmp) / "data.json"):
            discussions.apply("15", {"stage":"Согласование", "upsert":[{"id":"read","text":"Прочитать"}]})
            result = discussions.apply("15", {"upsert":[{"id":"read","text":"Прочитать ТЗ"},{"id":"review","text":"Проверить"}]})
            self.assertEqual(result["stage"], "Согласование")
            self.assertEqual(len(result["checklist"]), 2)
            result = discussions.apply("15", {"remove":["review"]})
            self.assertEqual(result["checklist"][0]["text"], "Прочитать ТЗ")
            self.assertEqual(len(result["checklist"]), 1)

    def test_waiting_can_close_and_reopen(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(discussions, "PATH", Path(tmp) / "data.json"):
            discussions.apply("15", {"waitingUpsert":[{"id":"approval","what":"Согласование"}]})
            result = discussions.apply("15", {"waitingClose":["approval"]})
            self.assertEqual(result["waiting"][0]["status"], "closed")
            result = discussions.apply("15", {"waitingUpsert":[{"id":"approval","who":"Заказчик"}]})
            self.assertEqual(result["waiting"][0]["status"], "open")
            self.assertEqual(result["waiting"][0]["what"], "Согласование")

    def test_invalid_link_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(discussions, "PATH", Path(tmp) / "data.json"):
            with self.assertRaises(ValueError):
                discussions.apply("15", {"upsert":[{"id":"read","text":"ТЗ","url":"javascript:alert(1)"}]})
            self.assertEqual(discussions.read(), {"projects":{}})


if __name__ == "__main__":
    unittest.main()
