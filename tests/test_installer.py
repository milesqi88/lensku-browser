"""Unit tests for src/installer.py (offline, deterministic)."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src import installer


class InstallerTests(unittest.TestCase):
    def test_parse_sha256_file_valid(self) -> None:
        digest = "a" * 64
        text = f"# comment\n{digest}  lensku-browser-linux-x64.tar.gz\n"
        self.assertEqual(installer.parse_sha256_file(text), digest)

    def test_parse_sha256_file_missing(self) -> None:
        with self.assertRaises(installer.InstallError):
            installer.parse_sha256_file("deadbeef  other.tar.gz\n")

    def test_verify_sha256_pass_and_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.bin"
            p.write_bytes(b"lensku-browser-test")
            good = installer.compute_sha256(p)
            self.assertEqual(installer.verify_sha256(p, good), good)
            with self.assertRaises(installer.InstallError):
                installer.verify_sha256(p, "0" * 64)

    def test_safe_extract_tar_gz_strips_root_and_swaps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            archive = td_path / "pkg.tar.gz"
            with tarfile.open(archive, "w:gz") as tf:
                data = b"#!/bin/sh\necho ok\n"
                info = tarfile.TarInfo("lensku-browser-linux-x64/chrome")
                info.size = len(data)
                info.mode = 0o755
                tf.addfile(info, io.BytesIO(data))
                info2 = tarfile.TarInfo("lensku-browser-linux-x64/lib/libfoo.so")
                info2.size = 3
                tf.addfile(info2, io.BytesIO(b"foo"))

            dest = td_path / "bin"
            count = installer.safe_extract_tar_gz(archive, dest, strip_components=1)
            self.assertEqual(count, 2)
            self.assertTrue((dest / "chrome").is_file())
            self.assertEqual((dest / "lib" / "libfoo.so").read_bytes(), b"foo")

    def test_safe_extract_blocks_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            archive = td_path / "evil.tar.gz"
            with tarfile.open(archive, "w:gz") as tf:
                info = tarfile.TarInfo("root/../../escape.txt")
                info.size = 4
                tf.addfile(info, io.BytesIO(b"evil"))
            with self.assertRaises(installer.InstallError):
                installer.safe_extract_tar_gz(archive, td_path / "bin", strip_components=1)

    def test_cli_install_dry_run_json(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "lensku_browser.py"),
                "install",
                "--version",
                "v0.2.1",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["status"], "dry_run")
        self.assertEqual(payload["version"], "v0.2.1")
        self.assertTrue(payload["tarball_url"].endswith("/v0.2.1/lensku-browser-linux-x64.tar.gz"))
        self.assertTrue(payload["sha256_url"].endswith(".sha256"))


if __name__ == "__main__":
    unittest.main()
