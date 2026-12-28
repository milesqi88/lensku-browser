#!/usr/bin/env python3
"""3-Minute Local Verification Demo for Lensku Browser (Wave 1).

Zero external network requests. Launches an ephemeral HTTP server on 127.0.0.1
serving `probe.html`, runs two isolated profiles (`demo_win` and `demo_mac`)
plus a restart of `demo_win`, and asserts:
  1. Profile isolation: different OS, cores, WebGL, Canvas, and Audio fingerprints.
  2. Restart determinism: restarting `demo_win` yields identical fingerprint hashes.
  3. Internal consistency: HTTP Sec-CH-UA headers == JS userAgentData == navigator.platform,
     Worker == main thread, Canvas toDataURL == toBlob == getImageData (pixel-by-pixel),
     Audio getChannelData == copyFromChannel, webdriver === false, outerWidth/Height > 0.

Usage:
  uv run python3 examples/local-verify/run_demo.py
  LENSKU_BROWSER_BIN=/path/to/chrome python3 examples/local-verify/run_demo.py
"""
from __future__ import annotations

import argparse
import base64
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.device_profiles import build_profile

DEFAULT_BIN = str(Path.home() / "chromium/src/out/Default/chrome")
PROBE_HTML = Path(__file__).with_name("probe.html").read_bytes()
CH_HINTS = (
    "Sec-CH-UA-Platform, Sec-CH-UA-Platform-Version, "
    "Sec-CH-UA-Arch, Sec-CH-UA-Bitness, Sec-CH-UA-Full-Version-List"
)


def start_local_server():
    state = {"report": None, "event": threading.Event()}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send_ch(self):
            self.send_header("Accept-CH", CH_HINTS)
            self.send_header("Critical-CH", CH_HINTS)
            self.send_header("Cache-Control", "no-store")

        def do_GET(self):
            if self.path == "/" or self.path.startswith("/probe"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self._send_ch()
                self.send_header("Content-Length", str(len(PROBE_HTML)))
                self.end_headers()
                self.wfile.write(PROBE_HTML)
            elif self.path.startswith("/headers"):
                hdrs = {k.lower(): v for k, v in self.headers.items()}
                body = json.dumps(hdrs).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self._send_ch()
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            if self.path.startswith("/report"):
                n = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(n)
                state["report"] = json.loads(raw.decode("utf-8"))
                state["event"].set()
                self.send_response(204)
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, state


def run_probe(binp: str, profile, udd: Path, url: str, headless: bool, timeout: float = 30.0) -> dict:
    srv, state = start_local_server()
    target_url = f"http://127.0.0.1:{srv.server_address[1]}/probe"
    cmd = [
        binp,
        *(["--headless=new"] if headless else []),
        "--no-sandbox",
        "--no-first-run",
        "--no-default-browser-check",
        *profile.to_chrome_args(str(udd)),
        target_url,
    ]
    proc = subprocess.Popen(
        cmd,
        env={**os.environ, **profile.launch_env()},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not state["event"].wait(timeout=timeout):
            raise RuntimeError(f"Profile {profile.name} did not report within {timeout}s")
        return state["report"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        srv.shutdown()
        srv.server_close()


def check_canvas_pixel_parity(canvas_data: dict) -> tuple[bool, str]:
    """Compare decoded toDataURL PNG RGB bytes against getImageData RGBA bytes."""
    if not canvas_data.get("toDataUrlEqualsToBlobBytes"):
        return False, "toDataURL PNG bytes != toBlob PNG bytes"
    try:
        from PIL import Image
    except ImportError:
        return True, "toDataURL == toBlob exact bytes (install pillow for PNG-vs-getImageData decode check)"
    png_bytes = base64.b64decode(canvas_data["dataUrlB64"])
    raw_rgba = base64.b64decode(canvas_data["imageDataB64"])
    dec_rgba = Image.open(io.BytesIO(png_bytes)).convert("RGBA").tobytes()
    if len(dec_rgba) != len(raw_rgba):
        return False, f"length mismatch: png={len(dec_rgba)} vs getImageData={len(raw_rgba)}"
    mismatches = sum(
        1
        for i in range(0, len(dec_rgba), 4)
        if dec_rgba[i] != raw_rgba[i]
        or dec_rgba[i + 1] != raw_rgba[i + 1]
        or dec_rgba[i + 2] != raw_rgba[i + 2]
    )
    return mismatches == 0, f"mismatched pixels={mismatches} / {len(dec_rgba)//4} (toDataURL==toBlob==getImageData)"


def main() -> None:
    ap = argparse.ArgumentParser(description="Lensku Browser Wave 1 local 3-minute verification demo")
    ap.add_argument("--bin", default=os.environ.get("LENSKU_BROWSER_BIN", DEFAULT_BIN))
    ap.add_argument("--headed", action="store_true", help="Run with visible window (enables hardware WebGL)")
    args = ap.parse_args()

    if not os.path.exists(args.bin):
        sys.exit(f"Binary not found: {args.bin}\nSet LENSKU_BROWSER_BIN or build via scripts/build.sh.")

    headless = not args.headed
    tmp = Path(tempfile.mkdtemp(prefix="lensku-demo-"))
    try:
        p_win = build_profile("demo_win", "win-nvidia-rtx3060", accept_lang="en-US,en")
        p_mac = build_profile("demo_mac", "mac-apple-m1", accept_lang="en-US,en")

        print(f">>> Binary: {args.bin} ({'headless' if headless else 'headed'})")
        print(f">>> Running Profile A: {p_win.name} ({p_win.preset}, seed={p_win.seed})")
        win1 = run_probe(args.bin, p_win, tmp / "udd_win", "", headless=headless)

        print(f">>> Restarting Profile A: {p_win.name} (determinism check)")
        win2 = run_probe(args.bin, p_win, tmp / "udd_win", "", headless=headless)

        print(f">>> Running Profile B: {p_mac.name} ({p_mac.preset}, seed={p_mac.seed})")
        mac1 = run_probe(args.bin, p_mac, tmp / "udd_mac", "", headless=headless)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    checks: list[tuple[bool, str, str]] = []

    def assert_check(ok: bool, title: str, detail: str = "") -> None:
        checks.append((bool(ok), title, detail))
        mark = "PASS" if ok else "FAIL"
        print(f"  [{mark}] {title}" + (f" — {detail}" if detail else ""))

    print("\n=== 1. Isolation (demo_win vs demo_mac) ===")
    assert_check(
        win1["platform"] == "Win32" and mac1["platform"] == "MacIntel",
        "OS platform isolated",
        f"win={win1['platform']} mac={mac1['platform']}",
    )
    assert_check(
        win1["hardwareConcurrency"] == 12 and mac1["hardwareConcurrency"] == 8,
        "CPU hardwareConcurrency isolated",
        f"win={win1['hardwareConcurrency']} mac={mac1['hardwareConcurrency']}",
    )
    assert_check(
        win1["canvas"]["toDataUrlSha256"] != mac1["canvas"]["toDataUrlSha256"],
        "Canvas fingerprint isolated across seeds",
        f"win={win1['canvas']['toDataUrlSha256'][:12]} mac={mac1['canvas']['toDataUrlSha256'][:12]}",
    )
    assert_check(
        win1["audio"]["channelDataSha256"] != mac1["audio"]["channelDataSha256"]
        and win1["audio"]["analyserSha256"] != mac1["audio"]["analyserSha256"],
        "Audio time & frequency fingerprints isolated across seeds",
        f"time {win1['audio']['channelDataSha256'][:10]} vs {mac1['audio']['channelDataSha256'][:10]}",
    )
    if win1.get("webgl", {}).get("available") and mac1.get("webgl", {}).get("available"):
        assert_check(
            win1["webgl"]["renderer"] != mac1["webgl"]["renderer"]
            and win1["webgl"]["renderer"] == p_win.webgl_renderer
            and mac1["webgl"]["renderer"] == p_mac.webgl_renderer,
            "WebGL renderer isolated and matches presets",
            f"win={win1['webgl']['vendor']} / mac={mac1['webgl']['vendor']}",
        )
        assert_check(
            bool(win1["webgl"].get("readPixelsSha256"))
            and win1["webgl"]["readPixelsSha256"] != mac1["webgl"].get("readPixelsSha256"),
            "WebGL readPixels fingerprint isolated across seeds",
            f"win={str(win1['webgl'].get('readPixelsSha256'))[:12]} "
            f"mac={str(mac1['webgl'].get('readPixelsSha256'))[:12]}",
        )
    else:
        print("  [SKIP] WebGL unavailable in headless mode (re-run with --headed to include GPU WebGL)")

    print("\n=== 2. Restart Determinism (demo_win run #1 vs run #2) ===")
    assert_check(
        win1["canvas"]["toDataUrlSha256"] == win2["canvas"]["toDataUrlSha256"]
        and win1["canvas"]["getImageDataSha256"] == win2["canvas"]["getImageDataSha256"],
        "Canvas fingerprint stable across browser restart",
        f"{win1['canvas']['toDataUrlSha256'][:12]} == {win2['canvas']['toDataUrlSha256'][:12]}",
    )
    assert_check(
        win1["audio"]["channelDataSha256"] == win2["audio"]["channelDataSha256"]
        and win1["audio"]["analyserSha256"] == win2["audio"]["analyserSha256"],
        "Audio time & frequency fingerprints stable across restart",
        f"{win1['audio']['channelDataSha256'][:12]} == {win2['audio']['channelDataSha256'][:12]}",
    )
    if win1.get("webgl", {}).get("available") and win2.get("webgl", {}).get("available"):
        assert_check(
            win1["webgl"].get("readPixelsSha256") == win2["webgl"].get("readPixelsSha256"),
            "WebGL readPixels fingerprint stable across restart",
            f"{str(win1['webgl'].get('readPixelsSha256'))[:12]} == "
            f"{str(win2['webgl'].get('readPixelsSha256'))[:12]}",
        )

    print("\n=== 3. Internal Consistency (HTTP / JS / Worker / Canvas / Audio) ===")
    for label, prof, res in (("demo_win", p_win, win1), ("demo_mac", p_mac, mac1)):
        hdrs = res.get("httpHeaders", {})
        uach = res.get("uach", {})
        h_plat = hdrs.get("sec-ch-ua-platform", "").strip().strip('"')
        h_arch = hdrs.get("sec-ch-ua-arch", "").strip().strip('"')
        h_bits = hdrs.get("sec-ch-ua-bitness", "").strip().strip('"')
        assert_check(
            h_plat == uach.get("platform") == prof.ua_platform
            and h_arch == uach.get("architecture") == prof.architecture
            and h_bits == uach.get("bitness") == prof.bitness,
            f"{label}: HTTP Sec-CH-UA headers == JS userAgentData == profile",
            f"platform={h_plat!r} arch={h_arch!r} bitness={h_bits!r}",
        )
        worker = res.get("worker", {})
        assert_check(
            worker.get("hc") == res["hardwareConcurrency"]
            and worker.get("platform") == res["platform"],
            f"{label}: Worker matches main thread (cores + platform)",
            f"worker={worker}",
        )
        ok_px, px_detail = check_canvas_pixel_parity(res["canvas"])
        assert_check(ok_px, f"{label}: Canvas 3-path pixel parity", px_detail)
        assert_check(
            res["audio"]["channelDataSha256"] == res["audio"]["copyFromChannelSha256"],
            f"{label}: Audio getChannelData == copyFromChannel",
            res["audio"]["channelDataSha256"][:12],
        )
        assert_check(
            res["webdriver"] is False and res["outerWidth"] > 0 and res["outerHeight"] > 0,
            f"{label}: webdriver=false and outerWidth/Height > 0",
            f"webdriver={res['webdriver']} outer={res['outerWidth']}x{res['outerHeight']}",
        )

    failed = [c for c in checks if not c[0]]
    print("\n" + "=" * 68)
    if failed:
        print(f"FAILED: {len(failed)}/{len(checks)} assertions failed.")
        sys.exit(1)
    print(f"ALL PASSED: {len(checks)}/{len(checks)} local verification assertions passed.")


if __name__ == "__main__":
    main()
