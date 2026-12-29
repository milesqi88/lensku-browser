"""Unit tests for cross-platform src/profile_store.py and src/device_profiles.py."""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from src import profile_store as ps
from src.device_profiles import DeviceProfile


class TestProfileStore(unittest.TestCase):
    def setUp(self):
        self._orig = (ps.BASE, ps.PROFILES_DIR, ps.UDD_DIR, ps.RUN_DIR)
        self.tmp = Path(tempfile.mkdtemp(prefix="lensku-test-ps-"))
        ps.BASE = self.tmp
        ps.PROFILES_DIR = self.tmp / "profiles"
        ps.UDD_DIR = self.tmp / "udd"
        ps.RUN_DIR = self.tmp / "run"

    def tearDown(self):
        ps.BASE, ps.PROFILES_DIR, ps.UDD_DIR, ps.RUN_DIR = self._orig
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_crud_and_proxy_validation(self):
        prof = ps.create(
            "acc01",
            "win-nvidia-rtx3060",
            proxy="socks5://alice:s3cr3t@127.0.0.1:1080",
            timezone="America/New_York",
            accept_lang="en-US,en",
        )
        self.assertEqual(prof.name, "acc01")
        self.assertEqual(ps.mask_proxy(prof.proxy), "socks5://alice:***@127.0.0.1:1080")

        rows = ps.list_view()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["proxy"], "socks5://alice:***@127.0.0.1:1080")
        self.assertTrue(rows[0]["proxy_has_auth"])

        with self.assertRaises(ps.ProfileError):
            ps.update("acc01", {"os": "macos"})
        with self.assertRaises(ps.ProfileError):
            ps.update("acc01", {"proxy": "ftp://127.0.0.1:21"})
        with self.assertRaises(ps.ProfileError):
            ps.update("acc01", {"proxy": "socks4://u:p@127.0.0.1:1080"})

        updated = ps.update("acc01", {"timezone": "Europe/London", "proxy": None})
        self.assertEqual(updated.timezone, "Europe/London")
        self.assertIsNone(updated.proxy)

        ps.delete("acc01", remove_udd=True)
        self.assertEqual(ps.list_names(), [])

    def test_stale_lease_prunes_orphaned_proxy_relay(self):
        ps.create("orphan01", "win-nvidia-rtx3060")
        relay_proc, relay_info = ps._start_proxy_relay("http://u:p@127.0.0.1:8080")
        ps._mkdir_private(ps.RUN_DIR)
        # Write a lease with a guaranteed-dead browser PID + the live relay PID
        lease = {
            "pid": 99999999,
            "port": 9222,
            "started_at": time.time() - 60,
            "relay_pid": relay_proc.pid,
            "relay_port": relay_info["port"],
        }
        ps._write_private(ps._run_path("orphan01"), json.dumps(lease))

        # Calling running() detects dead browser PID, cleans lease, and kills relay_pid
        self.assertIsNone(ps.running("orphan01"))
        self.assertFalse(ps._run_path("orphan01").exists())
        time.sleep(0.2)
        self.assertIsNotNone(relay_proc.poll(), "Orphaned proxy relay should be terminated on stale lease prune")

    def test_launch_env_includes_language_override(self):
        prof = ps.build_profile("env01", "win-nvidia-rtx3060", timezone="America/New_York", accept_lang="en-US,en")
        env = prof.launch_env()
        self.assertEqual(env["TZ"], "America/New_York")
        self.assertEqual(env["LANGUAGE"], "en_US")
        self.assertEqual(env["LANG"], "en_US.UTF-8")
        self.assertTrue(isinstance(DeviceProfile.host_timezone(), str) and len(DeviceProfile.host_timezone()) > 0)


if __name__ == "__main__":
    unittest.main()
