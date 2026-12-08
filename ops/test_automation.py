"""Runner failure cases that are impractical to induce in a real browser suite."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ops import test_runner


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        runner = self.root / "infra/playwright/run.sh"
        runner.parent.mkdir(parents=True)
        runner.write_text("#!/usr/bin/env bash\nexec sleep 30\n", encoding="utf-8")
        self.env = patch.dict(os.environ, {"DCO_TEST_STATE_DIR": str(self.root), "ALERT_ENABLED": "dry-run"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.folder = self.root / ("run-" + "a" * 32)
        self.folder.mkdir()
        (self.folder / "active.lock").touch()
        self.result = dict(run_id=self.folder.name, test_type="smoke", environment="qa", status="running",
                           started_at=test_runner.utc_now(), notification="pending", recheck=False, error="",
                           total=0, passed=0, failed=0, flaky=0, skipped=0, failed_tests=[], artifacts=[])
        test_runner.save(self.folder, self.result)

    def test_timeout_kills_subprocess_and_saves_notification(self):
        with patch.object(test_runner, "ROOT", self.root), patch.dict(
            test_runner.PROFILES, {("smoke", "qa"): ("qa-smoke", 0.2)},
        ):
            test_runner.run_worker(self.folder.name)
        result = test_runner.get_result(self.folder.name)
        self.assertEqual(result["status"], "timed_out")
        self.assertEqual(result["notification"], "dry-run")
        self.assertIn("Recheck performed no", (self.folder / "alert-preview.txt").read_text())

    def test_abandoned_run(self):
        result = test_runner.get_result(self.folder.name)
        self.assertEqual(result["status"], "interrupted")
        self.assertEqual(test_runner.get_result(self.folder.name), result)

    def test_report_omits_raw_playwright_errors(self):
        suite = self.folder / "smoke"
        suite.mkdir()
        (suite / "results.json").write_text(json.dumps({
            "stats": {"expected": 0, "unexpected": 1, "flaky": 0, "skipped": 0},
            "suites": [{"title": "service.spec.ts", "specs": [{"title": "service smoke", "tests": [{
                "status": "unexpected", "results": [{"error": {"message": "AUTH_TOKEN=synthetic-secret"}}],
            }]}]}],
        }), encoding="utf-8")
        test_runner.collect(self.folder, self.result)
        self.assertEqual(self.result["total"], 1)
        self.assertEqual(self.result["failed"], 1)
        self.assertNotIn("synthetic-secret", json.dumps(self.result))

    def test_notification_failure_preserves_test_result(self):
        with patch.object(test_runner, "ROOT", self.root), patch.dict(
            test_runner.PROFILES, {("smoke", "qa"): ("qa-smoke", 0.2)},
        ), patch.object(test_runner, "notify", side_effect=OSError):
            test_runner.run_worker(self.folder.name)
        result = test_runner.get_result(self.folder.name)
        self.assertEqual(result["status"], "timed_out")
        self.assertEqual(result["notification"], "failed")


if __name__ == "__main__":
    unittest.main()
