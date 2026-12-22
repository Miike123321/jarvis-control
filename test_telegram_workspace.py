import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import telegram_workspace as tg


class TelegramWorkspaceTests(unittest.TestCase):
    def test_preview_review_and_decision(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            with sqlite3.connect(folder / "sync.sqlite3") as db:
                db.executescript("""
                CREATE TABLE runs(run_id, status, checked_chats, read_errors, scan_finished_utc, scan_started_utc);
                CREATE TABLE messages(chat_id,message_id,text,analysis_status,source_run_id,message_utc);
                CREATE TABLE outbox(status);
                INSERT INTO runs VALUES('r','complete',1,0,'now','now');
                INSERT INTO messages VALUES('a',1,'email test@example.org','pending','r','now');
                """)
            preview = tg.prepare(folder)
            self.assertNotIn("test@example.org", preview["items"][0]["text"])
            with patch.object(tg, "auth_status", return_value="signed_in"), patch.object(
                    tg, "run_agent", return_value={0: ("task", "Проверить заявку")}):
                # Execute the worker synchronously in the test.
                class Thread:
                    def __init__(self, target, **kwargs): self.target = target
                    def start(self): self.target()
                with patch.object(tg.threading, "Thread", Thread):
                    tg.start(folder, preview["token"])
            status = tg.status(folder)
            self.assertEqual(status["reviewed"], 1)
            tg.decide(folder, status["recent"][0]["id"], "accepted")
            self.assertEqual(tg.status(folder)["recent"][0]["decision"], "accepted")
            self.assertEqual(tg.prepare(folder)["items"], [])


if __name__ == "__main__":
    unittest.main()
