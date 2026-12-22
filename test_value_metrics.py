import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("value_metrics.py")


class ValueMetricsTests(unittest.TestCase):
    def test_record_and_report(self):
        with tempfile.TemporaryDirectory() as temp:
            base = [sys.executable, str(SCRIPT), "--db", str(Path(temp) / "metrics.sqlite3")]
            def run(*args):
                return subprocess.run(base + list(args), capture_output=True, text=True)
            added = run("add", "sample1", "project_passport", "jarvis", "--elapsed", "12",
                        "--owner", "3", "--rework", "2", "--accepted")
            self.assertEqual(added.returncode, 0, added.stderr)
            report = json.loads(run("report").stdout)["groups"]["project_passport"]["jarvis"]
            self.assertEqual(report["median_elapsed_min"], 14)
            self.assertEqual(report["median_owner_min"], 3)
            self.assertIsNone(report["known_cost_usd"])
            baseline = run("add", "baseline1", "project_passport", "manual", "--elapsed", "30",
                           "--owner", "15", "--accepted")
            self.assertEqual(baseline.returncode, 0, baseline.stderr)
            comparison = json.loads(run("report").stdout)["comparisons"]["project_passport"]["manual"]
            self.assertEqual(comparison["owner_minutes_saved"], 12)
            self.assertNotEqual(run("add", "sample1", "project_passport", "jarvis", "--elapsed",
                                    "1", "--owner", "1", "--accepted").returncode, 0)
            self.assertNotEqual(run("add", "sample2", "other", "manual", "--elapsed", "nan",
                                    "--owner", "1", "--accepted").returncode, 0)


if __name__ == "__main__":
    unittest.main()
