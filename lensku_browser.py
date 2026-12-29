#!/usr/bin/env python3
"""Lensku Browser Profile Manager CLI (Wave 1).

Manages isolated virtual browser profiles backed by `src/profile_store.py`.
Each profile maps to an internally-consistent set of Chromium `--fp-*` flags,
an isolated `user-data-dir`, and an exclusive runtime lease.

Usage:
  python3 lensku_browser.py presets
  python3 lensku_browser.py create acc01 --preset win-nvidia-rtx3060 [--proxy socks5://127.0.0.1:1080]
  python3 lensku_browser.py list
  python3 lensku_browser.py show acc01
  python3 lensku_browser.py update acc01 [--proxy socks5://...] [--timezone America/New_York] [--lang en-US,en]
  python3 lensku_browser.py launch acc01 [--debug-port 9222] [--no-sandbox] [-- <extra-chrome-args>]
  python3 lensku_browser.py ps
  python3 lensku_browser.py selfcheck --name acc01 [--debug-port 9222]
  python3 lensku_browser.py stop acc01
  python3 lensku_browser.py delete acc01 [--remove-udd]

Environment variables:
  LENSKU_BROWSER_BIN         Path to compiled Chromium binary (default: ~/chromium/src/out/Default/chrome)
  LENSKU_BROWSER_HOME        Profile/UDD/lease storage root (default: ~/.lensku-browser)
  LENSKU_BROWSER_DEBUG_PORT  Default CDP port for selfcheck (default: 9222)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from src import profile_store as store
from src.device_profiles import PRESETS, DeviceProfile

BASE = store.BASE
PROFILES_DIR = store.PROFILES_DIR
UDD_DIR = store.UDD_DIR
DEFAULT_DEBUG_PORT = int(os.environ.get("LENSKU_BROWSER_DEBUG_PORT", "9222"))


def _require_linux(cmd: str) -> None:
    if sys.platform != "linux":
        sys.exit(
            f"`lensku_browser.py {cmd}` currently requires Linux x64 (Wave 1 uses Linux /proc "
            f"process leases and POSIX file permissions; detected platform: {sys.platform}).\n"
            "Run on Ubuntu/Debian x64 or WSL2. On any OS you can still run "
            "`python3 lensku_browser.py presets` or `python3 tools/lab-server.py`."
        )


def load_profile(name: str) -> DeviceProfile:
    try:
        return store.load(name)
    except store.ProfileError as e:
        sys.exit(str(e))


def cmd_presets(_args) -> None:
    print("Available device presets:")
    for key, p in PRESETS.items():
        print(f"  {key:22} {p['os']:8} {p['hardware_concurrency']:>2} cores  {p['webgl_renderer']}")


def cmd_create(args) -> None:
    old_seed: str | None = None
    if args.force:
        if store.running(args.name):
            sys.exit(
                f"Profile {args.name} is running; stop it before --force: "
                f"python3 lensku_browser.py stop {args.name}"
            )
        if store.profile_path(args.name).exists():
            try:
                old_seed = store.load(args.name).seed
            except store.ProfileError as e:
                old_seed = f"(unreadable: {e})"
            try:
                store.delete(args.name)
            except store.ProfileError as e:
                sys.exit(str(e))
    try:
        prof = store.create(
            args.name,
            args.preset,
            proxy=args.proxy,
            timezone=args.timezone,
            accept_lang=args.lang,
        )
    except store.ProfileError as e:
        sys.exit(str(e))

    if old_seed is not None:
        print("=" * 64)
        print(f"Notice: seed rotated for {args.name} (new virtual machine identity).")
        print(f"  old seed: {old_seed}")
        print(f"  new seed: {prof.seed}")
        print(f"  existing UDD ({UDD_DIR / args.name}) was preserved; pass --remove-udd on delete to wipe.")
        print("=" * 64)

    print(f"Created profile {args.name} (preset={args.preset}, seed={prof.seed})")
    for w in prof.geo_consistency_warnings():
        print(f"  Warning: {w}")
    tz_src = "host" if prof.timezone is None else "profile"
    print(f"  timezone: {prof.tz()} ({tz_src}) | lang: {prof.lang()}")
    if args.proxy:
        print(f"  proxy:    {store.mask_proxy(args.proxy)}")


def cmd_list(_args) -> None:
    try:
        rows = store.list_view()
    except store.ProfileError as e:
        sys.exit(str(e))
    if not rows:
        print("(no profiles yet; create one with `lensku_browser.py create`)")
        return
    print(f"{'NAME':16} {'PRESET':22} {'CORES':>5} {'STATE':10} {'WARN':>4}  {'PROXY'}")
    for r in rows:
        if "error" in r:
            print(f"{r['name']:16} !! corrupted: {r['error']}")
            continue
        cores = PRESETS[r["preset"]]["hardware_concurrency"] if r["preset"] in PRESETS else "?"
        run = f"pid {r['running']['pid']}" if r.get("running") else "idle"
        print(
            f"{r['name']:16} {r['preset']:22} {cores:>5} {run:10} {r['warnings']:>4}  "
            f"{r['proxy'] or '-'}"
        )


def cmd_show(args) -> None:
    prof = load_profile(args.name)
    udd = UDD_DIR / args.name
    if prof.proxy:
        print("(contains raw proxy string — redact before sharing logs)")
    print(json.dumps(prof.to_dict(), ensure_ascii=False, indent=2))
    print("\nResolved Chromium flags:")
    for a in prof.to_chrome_args(str(udd)):
        print(f"  {a}")


def cmd_update(args) -> None:
    if store.running(args.name):
        sys.exit(
            f"Profile {args.name} is running; stop it before updating: "
            f"python3 lensku_browser.py stop {args.name}"
        )
    fields: dict = {}
    if args.clear_proxy:
        fields["proxy"] = None
    elif args.proxy is not None:
        fields["proxy"] = args.proxy
    if args.clear_timezone:
        fields["timezone"] = None
    elif args.timezone is not None:
        fields["timezone"] = args.timezone
    if args.clear_lang:
        fields["accept_lang"] = None
    elif args.lang is not None:
        fields["accept_lang"] = args.lang
    if args.webrtc_policy is not None:
        fields["webrtc_policy"] = args.webrtc_policy
    if not fields:
        sys.exit("No fields specified. Pass --proxy/--clear-proxy, --timezone/--clear-timezone, --lang/--clear-lang, or --webrtc-policy.")
    try:
        prof = store.update(args.name, fields)
    except store.ProfileError as e:
        sys.exit(str(e))
    print(f"Updated profile {args.name} (seed unchanged: {prof.seed})")
    for w in prof.geo_consistency_warnings():
        print(f"  Warning: {w}")
    tz_src = "host" if prof.timezone is None else "profile"
    print(f"  timezone: {prof.tz()} ({tz_src}) | lang: {prof.lang()} | webrtc: {prof.webrtc_policy}")
    if prof.proxy:
        print(f"  proxy:    {store.mask_proxy(prof.proxy)}")


def cmd_launch(args) -> None:
    prof = load_profile(args.name)
    try:
        info = store.launch(
            args.name,
            debug_port=args.debug_port,
            no_sandbox=args.no_sandbox,
            extra=args.extra,
        )
    except store.ProfileError as e:
        sys.exit(str(e))

    print(f">>> Launched {args.name} (preset={prof.preset}, {prof.hardware_concurrency} cores, seed={prof.seed})")
    print(f">>> Timezone: {prof.tz()} | Lang: {prof.lang()}")
    if prof.proxy:
        print(f">>> Proxy:    {store.mask_proxy(prof.proxy)}")
    if info["port"]:
        print(f">>> CDP port: {info['port']} (http://127.0.0.1:{info['port']}/json)")
    print(f">>> Running (pid {info['pid']}). Stop with: python3 lensku_browser.py stop {args.name}")


def cmd_stop(args) -> None:
    if store.stop(args.name):
        print(f">>> Stopped {args.name}")
    else:
        print(f">>> {args.name} is not running")


def cmd_ps(_args) -> None:
    live = store.all_running()
    if not live:
        print("(no running instances)")
        return
    for name, info in sorted(live.items()):
        age = int(time.time() - info.get("started_at", 0))
        port = f"  cdp={info['port']}" if info.get("port") else ""
        print(f"  {name:16} pid {info['pid']:<8} uptime {age}s{port}")


def cmd_selfcheck(args) -> None:
    from src import self_verify

    port = args.debug_port
    try:
        targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5))
    except Exception as e:
        sys.exit(
            f"Cannot reach CDP port {port}: {e}\n"
            f"Launch first: python3 lensku_browser.py launch {args.name or '<profile>'} --debug-port {port}"
        )
    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        sys.exit(f"No page targets found on CDP port {port}.")

    try:
        import websocket
    except ImportError:
        sys.exit("Missing dependency `websocket-client`. Run `uv sync` first.")

    if not args.name:
        sys.exit("Pass --name <profile> to specify which profile to verify against.")
    prof = load_profile(args.name)

    ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
    _id = [0]

    def send(method, params=None):
        _id[0] += 1
        mine = _id[0]
        ws.send(json.dumps({"id": mine, "method": method, "params": params or {}}))
        while True:
            m = json.loads(ws.recv())
            if m.get("id") == mine:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error'].get('message')}")
                return m.get("result", {})

    try:
        rep = self_verify.verify(send, prof)
    finally:
        ws.close()

    print(f">>> {rep['summary']}")
    print(f">>> Profile: {args.name}\n")
    for c in rep["checks"]:
        mark = "PASS" if c["ok"] else ("FAIL" if c["level"] == "fail" else "WARN")
        print(f"  [{mark:4}] {c['name']}: {c['detail']}")
    sys.exit(0 if rep["ok"] else 1)


def cmd_delete(args) -> None:
    try:
        store.delete(args.name, remove_udd=args.remove_udd)
    except store.ProfileError as e:
        sys.exit(str(e))
    if args.remove_udd:
        print(f"Deleted profile {args.name} and its user-data-dir.")
    else:
        print(f"Deleted profile {args.name} (user-data-dir retained at {UDD_DIR / args.name}).")


def main() -> None:
    ap = argparse.ArgumentParser(description="Lensku Browser Profile Manager (Wave 1)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("presets", help="List available device presets").set_defaults(func=cmd_presets)

    c = sub.add_parser("create", help="Create a new device profile")
    c.add_argument("name")
    c.add_argument("--preset", required=True, choices=list(PRESETS))
    c.add_argument("--proxy", default=None, help="Proxy URL without credentials (e.g. socks5://127.0.0.1:1080)")
    c.add_argument("--timezone", default=None, help="IANA timezone (e.g. America/New_York)")
    c.add_argument("--lang", default=None, help="Accept-Language (e.g. en-US,en)")
    c.add_argument("--force", action="store_true", help="Recreate profile with a fresh seed (rejected while running)")
    c.set_defaults(func=cmd_create)

    sub.add_parser("list", help="List profiles").set_defaults(func=cmd_list)

    s = sub.add_parser("show", help="Show profile JSON and resolved Chromium flags")
    s.add_argument("name")
    s.set_defaults(func=cmd_show)

    u = sub.add_parser("update", help="Update mutable runtime settings (identity fields remain immutable)")
    u.add_argument("name")
    u.add_argument("--proxy", default=None, help="Set proxy URL without credentials (e.g. socks5://127.0.0.1:1080)")
    u.add_argument("--clear-proxy", action="store_true", help="Remove proxy setting")
    u.add_argument("--timezone", default=None, help="Set IANA timezone (e.g. America/New_York)")
    u.add_argument("--clear-timezone", action="store_true", help="Reset timezone to follow host")
    u.add_argument("--lang", default=None, help="Set Accept-Language (e.g. en-US,en)")
    u.add_argument("--clear-lang", action="store_true", help="Reset Accept-Language to default")
    u.add_argument("--webrtc-policy", default=None, choices=["disable_non_proxied_udp", "default_public_interface_only"],
                   help="Set WebRTC IP handling policy")
    u.set_defaults(func=cmd_update)

    l = sub.add_parser("launch", help="Launch a profile instance")
    l.add_argument("name")
    l.add_argument("--no-sandbox", action="store_true", help="Emergency fallback when user-namespace sandbox is unavailable")
    l.add_argument("--debug-port", type=int, default=None, help="Expose CDP on 127.0.0.1:<port>")
    l.set_defaults(func=cmd_launch)

    sp = sub.add_parser("stop", help="Stop a running profile instance")
    sp.add_argument("name")
    sp.set_defaults(func=cmd_stop)

    sub.add_parser("ps", help="List running instances").set_defaults(func=cmd_ps)

    sc = sub.add_parser("selfcheck", help="Run internal consistency self-verification via CDP")
    sc.add_argument("--name", help="Profile name to compare against")
    sc.add_argument("--debug-port", type=int, default=DEFAULT_DEBUG_PORT, help=f"CDP port (default {DEFAULT_DEBUG_PORT})")
    sc.set_defaults(func=cmd_selfcheck)

    d = sub.add_parser("delete", help="Delete a profile (rejected while running)")
    d.add_argument("name")
    d.add_argument("--remove-udd", action="store_true", help="Also remove the profile's user-data-dir")
    d.set_defaults(func=cmd_delete)

    argv = sys.argv[1:]
    extra: list[str] = []
    if "--" in argv:
        cut = argv.index("--")
        argv, extra = argv[:cut], argv[cut + 1:]
    args = ap.parse_args(argv)
    args.extra = extra
    if args.cmd not in ("presets", "selfcheck"):
        _require_linux(args.cmd)
    args.func(args)


if __name__ == "__main__":
    main()
