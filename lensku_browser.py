#!/usr/bin/env python3
"""Lensku Browser Profile Manager CLI (Cross-Platform).

Manages isolated virtual browser profiles backed by `src/profile_store.py`.
Each profile maps to an internally-consistent set of Chromium `--fp-*` flags,
an isolated `user-data-dir`, an exclusive runtime lease, and (when proxy
credentials are configured) an automatic loopback auth relay (`src/proxy_relay.py`).

Usage:
  python3 lensku_browser.py doctor
  python3 lensku_browser.py install [--version v0.2.1|latest] [--force] [--dry-run] [--json]
  python3 lensku_browser.py webui [--port 8760] [--open]
  python3 lensku_browser.py presets
  python3 lensku_browser.py create acc01 --preset win-nvidia-rtx3060 [--proxy socks5://user:pass@host:1080]
  python3 lensku_browser.py list
  python3 lensku_browser.py show acc01 [--reveal-proxy]
  python3 lensku_browser.py update acc01 [--proxy ...] [--timezone America/New_York] [--lang en-US,en]
  python3 lensku_browser.py launch acc01 [--debug-port 9222] [--no-sandbox] [-- <extra-chrome-args>]
  python3 lensku_browser.py ps
  python3 lensku_browser.py selfcheck --name acc01 [--debug-port 9222]
  python3 lensku_browser.py stop acc01
  python3 lensku_browser.py delete acc01 [--remove-udd]

Environment variables:
  LENSKU_BROWSER_BIN         Path to compiled Chromium binary (auto-detected if unset)
  LENSKU_BROWSER_HOME        Profile/UDD/lease storage root (default: ~/.lensku-browser)
  LENSKU_BROWSER_DEBUG_PORT  Default CDP port for selfcheck (default: 9222)
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from src import installer
from src import profile_store as store
from src.device_profiles import PRESETS, DeviceProfile

BASE = store.BASE
PROFILES_DIR = store.PROFILES_DIR
UDD_DIR = store.UDD_DIR
DEFAULT_DEBUG_PORT = int(os.environ.get("LENSKU_BROWSER_DEBUG_PORT", "9222"))


def load_profile(name: str) -> DeviceProfile:
    try:
        return store.load(name)
    except store.ProfileError as e:
        sys.exit(str(e))


def cmd_presets(_args) -> None:
    print("Available device presets:")
    for key, p in PRESETS.items():
        print(f"  {key:22} {p['os']:8} {p['hardware_concurrency']:>2} cores  {p['webgl_renderer']}")


def cmd_doctor(args) -> None:
    binp = store.chrome_bin()
    bin_ok = binp.is_file()
    has_ws = importlib.util.find_spec("websocket") is not None
    has_pil = importlib.util.find_spec("PIL") is not None
    openssl = shutil.which("openssl")
    if not openssl and sys.platform == "win32":
        for p in (
            r"C:\Program Files\Git\usr\bin\openssl.exe",
            r"C:\Program Files\Git\mingw64\bin\openssl.exe",
            r"C:\Program Files\OpenSSL-Win64\bin\openssl.exe",
        ):
            if os.path.isfile(p):
                openssl = p
                break

    profiles = store.list_names()
    running = store.all_running()
    report = {
        "platform": sys.platform,
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_ok": sys.version_info >= (3, 11),
        "host_timezone": DeviceProfile.host_timezone(),
        "home": str(store.BASE),
        "profiles_count": len(profiles),
        "running_count": len(running),
        "binary": str(binp),
        "binary_exists": bin_ok,
        "binary_candidates": [str(p) for p in store.candidate_bins()],
        "deps": {
            "websocket_client": has_ws,
            "pillow": has_pil,
            "openssl": openssl,
        },
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    def mark(ok: bool, warn_only: bool = False) -> str:
        return "OK  " if ok else ("WARN" if warn_only else "MISS")

    print("Lensku Browser Doctor")
    print("=" * 64)
    print(f"  [{mark(report['python_ok'])}] Python:          {report['python']} ({report['platform']} / {report['machine']})")
    print(f"  [OK  ] Host timezone:   {report['host_timezone']}")
    print(f"  [OK  ] Profile home:    {report['home']} ({len(profiles)} profiles, {len(running)} running)")
    print(f"  [{mark(bin_ok, warn_only=True)}] Browser binary:  {binp}")
    if not bin_ok:
        print("         Searched: " + ", ".join(report["binary_candidates"]))
        print("         Tip: run `python3 lensku_browser.py install` (Linux x64 prebuilt), set LENSKU_BROWSER_BIN,")
        print("              build on Linux via `bash scripts/build.sh`, or run via Docker.")
    print(f"  [{mark(has_ws, warn_only=True)}] websocket-client: {'installed' if has_ws else 'not installed (needed for selfcheck & CDP demos)'}")
    print(f"  [{mark(has_pil, warn_only=True)}] pillow:          {'installed' if has_pil else 'not installed (needed for PNG pixel cross-checks)'}")
    print(f"  [{mark(bool(openssl), warn_only=True)}] openssl:         {openssl or 'not found (use `python3 tools/lab-server.py --http` for JS lab)'}")
    print("=" * 64)
    print("Quick next steps:")
    print("  1. Launch local WebUI:   python3 lensku_browser.py webui --open")
    print("  2. Launch detection lab: python3 tools/lab-server.py" + ("" if openssl else " --http"))
    if not has_ws or not has_pil:
        print("  3. Optional CDP deps:    uv sync   (or: pip install -e .)")



def cmd_install(args) -> None:
    try:
        res = installer.install_binary(
            version=args.version,
            dest=Path(args.dest) if args.dest else None,
            force=args.force,
            dry_run=args.dry_run,
            quiet=args.json,
        )
    except installer.InstallError as e:
        if args.json:
            print(json.dumps({"status": "error", "error": str(e)}, ensure_ascii=False, indent=2))
            sys.exit(1)
        sys.exit(f"Install failed: {e}")

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    status = res["status"]
    if status == "already_installed":
        print(f"Already installed: {res['binary']} (pass --force to reinstall)")
    elif status == "dry_run":
        print(f"Dry run — Lensku Browser {res['version']}")
        print(f"  Tarball:     {res['tarball_url']}")
        print(f"  SHA-256:     {res['sha256_url']}")
        print(f"  Destination: {res['destination']}")
        print(f"  Installed:   {res['already_installed']}")
    else:
        mb = res["bytes"] / (1024 * 1024)
        print(f"Installed Lensku Browser {res['version']} ({mb:.1f} MB, {res['files_extracted']} files)")
        print(f"  Binary:  {res['binary']}")
        print(f"  SHA-256: {res['sha256']}")
        print("Next: `python3 lensku_browser.py doctor` or `python3 lensku_browser.py webui --open`")


def cmd_webui(args) -> None:
    from src import webui
    webui.serve(port=args.port, open_browser=args.open)


def cmd_mcp(_args) -> None:
    from src import mcp_server
    mcp_server.main()


def cmd_lab(args) -> None:
    import runpy

    script = Path(__file__).resolve().parent / "tools" / "lab-server.py"
    if not script.is_file():
        sys.exit(f"Detection lab script not found: {script}")
    argv = [str(script), "--host", args.host, "--port", str(args.port)]
    if args.http:
        argv.append("--http")
    if args.cert:
        argv += ["--cert", args.cert]
    if args.key:
        argv += ["--key", args.key]
    old_argv = sys.argv
    sys.argv = argv
    try:
        runpy.run_path(str(script), run_name="__main__")
    finally:
        sys.argv = old_argv


def cmd_test_proxy(args) -> None:
    from src import proxy_relay

    target = args.target_or_profile
    if "://" in target:
        url = target
        try:
            store.validate_proxy(url)
        except store.ProfileError as e:
            sys.exit(str(e))
    else:
        prof = load_profile(target)
        if not prof.proxy:
            sys.exit(f"Profile {target} has no proxy configured (direct connection).")
        url = prof.proxy

    host, _, port_s = args.dest.rpartition(":")
    if not host or not port_s.isdigit():
        sys.exit(f"Invalid --dest {args.dest!r}; expected host:port (e.g. example.com:443).")
    res = proxy_relay.test_proxy(url, target_host=host, target_port=int(port_s), timeout=args.timeout)
    res["proxy_masked"] = store.mask_proxy(url)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        mark = "PASS" if res["ok"] else "FAIL"
        ms = f" ({res['latency_ms']} ms)" if "latency_ms" in res else ""
        print(f"[{mark}] {res['proxy_masked']}{ms} -> {res.get('detail', '')}")
    sys.exit(0 if res["ok"] else 1)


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
        suffix = " (local auth relay will start automatically on launch)" if store._proxy_has_auth(args.proxy) else ""
        print(f"  proxy:    {store.mask_proxy(args.proxy)}{suffix}")


def cmd_list(_args) -> None:
    try:
        rows = store.list_view()
    except store.ProfileError as e:
        sys.exit(str(e))
    if not rows:
        print("(no profiles yet; create one with `lensku_browser.py create` or open `lensku_browser.py webui --open`)")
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
    data = prof.to_dict()
    has_auth = store._proxy_has_auth(prof.proxy)
    if prof.proxy and not args.reveal_proxy:
        data["proxy"] = store.mask_proxy(prof.proxy)
    elif prof.proxy and args.reveal_proxy:
        print("(contains raw proxy string — redact before sharing logs)")
    print(json.dumps(data, ensure_ascii=False, indent=2))
    print("\nResolved Chromium flags:")
    proxy_for_preview = store.mask_proxy(prof.proxy) if (prof.proxy and not args.reveal_proxy) else prof.proxy
    for a in prof.to_chrome_args(str(udd), proxy_override=proxy_for_preview):
        print(f"  {a}")
    if has_auth:
        print("\nNote: authenticated proxy is routed automatically through a local 127.0.0.1 relay on `launch`.")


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
        suffix = " (local auth relay on launch)" if store._proxy_has_auth(prof.proxy) else ""
        print(f"  proxy:    {store.mask_proxy(prof.proxy)}{suffix}")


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
    if info.get("relay_port"):
        print(f">>> Relay:    127.0.0.1:{info['relay_port']} (pid {info['relay_pid']}, local auth relay)")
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
        relay = f"  relay=:{info['relay_port']}" if info.get("relay_port") else ""
        print(f"  {name:16} pid {info['pid']:<8} uptime {age}s{port}{relay}")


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
        sys.exit("Missing dependency `websocket-client`. Run `uv sync` or `pip install -e .` first.")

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
    ap = argparse.ArgumentParser(description="Lensku Browser Profile Manager")
    sub = ap.add_subparsers(dest="cmd", required=True)

    doc = sub.add_parser("doctor", help="Check environment, binary discovery, and optional dependencies")
    doc.add_argument("--json", action="store_true", help="Print JSON output")
    doc.set_defaults(func=cmd_doctor)

    inst = sub.add_parser("install", help="Download, verify SHA-256, and install prebuilt Linux x64 binary")
    inst.add_argument("--version", default="latest", help="Release tag (e.g. v0.2.1) or 'latest' (default)")
    inst.add_argument("--dest", default=None, help="Install directory (default: ~/.lensku-browser/bin)")
    inst.add_argument("--force", action="store_true", help="Reinstall even if chrome binary already exists")
    inst.add_argument("--dry-run", action="store_true", help="Resolve URLs and destination without downloading")
    inst.add_argument("--json", action="store_true", help="Print JSON output")
    inst.set_defaults(func=cmd_install)

    ui = sub.add_parser("webui", help="Start the local Profile Manager WebUI (127.0.0.1 only)")
    ui.add_argument("--port", type=int, default=8760, help="Localhost port (default: 8760)")
    ui.add_argument("--open", action="store_true", help="Open WebUI in default browser")
    ui.set_defaults(func=cmd_webui)

    sub.add_parser("mcp", help="Start the stdio JSON-RPC 2.0 MCP server for AI agents").set_defaults(func=cmd_mcp)

    lab = sub.add_parser("lab", help="Start the local HTTPS/HTTP TLS JA3/JA4 + JS detection lab")
    lab.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"), help="Bind address (default: 127.0.0.1)")
    lab.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8443")), help="Bind port (default: 8443)")
    lab.add_argument("--http", action="store_true", help="Plain HTTP mode (no OpenSSL required; JS checks only)")
    lab.add_argument("--cert", default=None, help="TLS certificate path")
    lab.add_argument("--key", default=None, help="TLS private key path")
    lab.set_defaults(func=cmd_lab)

    tp = sub.add_parser("test-proxy", help="Test a profile's proxy or a raw proxy URL (HTTP/HTTPS/SOCKS5/SOCKS4)")
    tp.add_argument("target_or_profile", help="Profile name or proxy URL (e.g. acc01 or socks5://user:pass@host:1080)")
    tp.add_argument("--dest", default="example.com:443", help="Probe target host:port (default: example.com:443)")
    tp.add_argument("--timeout", type=float, default=8.0, help="Socket timeout in seconds (default: 8)")
    tp.add_argument("--json", action="store_true", help="Print JSON output")
    tp.set_defaults(func=cmd_test_proxy)

    sub.add_parser("presets", help="List available device presets").set_defaults(func=cmd_presets)

    c = sub.add_parser("create", help="Create a new device profile")
    c.add_argument("name")
    c.add_argument("--preset", required=True, choices=list(PRESETS))
    c.add_argument("--proxy", default=None, help="Proxy URL (e.g. socks5://[user:pass@]host:1080 or http://[user:pass@]host:8080)")
    c.add_argument("--timezone", default=None, help="IANA timezone (e.g. America/New_York)")
    c.add_argument("--lang", default=None, help="Accept-Language (e.g. en-US,en)")
    c.add_argument("--force", action="store_true", help="Recreate profile with a fresh seed (rejected while running)")
    c.set_defaults(func=cmd_create)

    sub.add_parser("list", help="List profiles").set_defaults(func=cmd_list)

    s = sub.add_parser("show", help="Show profile JSON and resolved Chromium flags")
    s.add_argument("name")
    s.add_argument("--reveal-proxy", action="store_true", help="Show unmasked proxy credentials")
    s.set_defaults(func=cmd_show)

    u = sub.add_parser("update", help="Update mutable runtime settings (identity fields remain immutable)")
    u.add_argument("name")
    u.add_argument("--proxy", default=None, help="Set proxy URL (auth supported via local relay)")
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
    args.func(args)


if __name__ == "__main__":
    main()
