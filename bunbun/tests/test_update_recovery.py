"""Tests for the Windows-style update auto-repair fallback."""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

RECOVERY = os.path.join(os.path.dirname(__file__), "..", "..",
                        "system", "bin", "bunny-update-recovery")


class TestUpdateRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state)
        # A fake updater: touch a file and succeed.
        self.payload = os.path.join(self.tmp, "fake-payload.py")
        with open(self.payload, "w") as f:
            f.write("import os, sys\n"
                    "open(os.path.join(os.path.dirname(__file__), 'applied'), 'w').write('ok')\n"
                    "print('fake payload ran')\n")

    def _run(self, extra=()):
        return subprocess.run(
            [sys.executable, RECOVERY, "--state-dir", self.state,
             "--payload", self.payload, *extra],
            capture_output=True, text=True, timeout=60)

    def _marker(self, started_utc="2026-12-19T12:00:00Z", days=None):
        if days is not None:
            import datetime as dt
            started_utc = (dt.datetime.utcnow() -
                           dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(self.state, "update-in-flight.json"), "w") as f:
            json.dump({"from": "pre51", "to": "pre52",
                       "started_utc": started_utc, "pid": 1}, f)

    def test_no_marker_is_a_silent_noop(self):
        r = self._run()
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "")

    def test_interrupted_update_repairs_and_clears_marker(self):
        self._marker()
        r = self._run()
        self.assertEqual(r.returncode, 0)
        self.assertIn("Uh-oh, something went wrong", r.stdout)
        self.assertIn("Hang tight, the bunny is on it.", r.stdout)
        self.assertIn("All fixed. BunnyOS is back in one piece.", r.stdout)
        self.assertFalse(os.path.exists(
            os.path.join(self.state, "update-in-flight.json")))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "applied")))
        self.assertTrue(os.path.exists(
            os.path.join(self.state, "last-recovery.json")))

    def test_failed_repair_leaves_marker_for_next_boot(self):
        self._marker()
        bad = os.path.join(self.tmp, "bad-payload.py")
        with open(bad, "w") as f:
            f.write("import sys\nraise SystemExit(1)\n")
        r = subprocess.run(
            [sys.executable, RECOVERY, "--state-dir", self.state,
             "--payload", bad], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("All fixed", r.stdout)
        self.assertTrue(os.path.exists(
            os.path.join(self.state, "update-in-flight.json")),
            "a failed repair must leave the marker so the next boot retries")

    def test_stale_marker_cleared_without_running(self):
        self._marker(days=8)
        r = self._run()
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("Uh-oh", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.state, "applied")),
                         "a stale marker must not trigger a repair run")
        self.assertFalse(os.path.exists(
            os.path.join(self.state, "update-in-flight.json")))

    def test_missing_updater_leaves_marker(self):
        self._marker()
        r = subprocess.run(
            [sys.executable, RECOVERY, "--state-dir", self.state,
             "--payload", os.path.join(self.tmp, "nope.py")],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Uh-oh, something went wrong", r.stdout)
        self.assertTrue(os.path.exists(
            os.path.join(self.state, "update-in-flight.json")))


if __name__ == "__main__":
    unittest.main()
