#!/usr/bin/env python3
"""Lensku Browser local Profile Manager WebUI (stdlib-only HTTP server).

Usage:
  python3 lensku_browser.py webui [--port 8760] [--open]
  python3 tools/webui.py [--port 8760] [--open]

Security model:
  - Strictly binds to 127.0.0.1 (no --host flag to avoid accidental LAN/WAN exposure).
  - Enforces Host, Origin, and Sec-Fetch-Site checks on both HTML and /api/* routes
    to block DNS rebinding and cross-site request forgery.
  - Masks proxy credentials in all responses and Chromium flag previews.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import profile_store as ps
from . import proxy_relay
from . import self_verify
from .device_profiles import PRESETS

HTML = Path(__file__).with_name("webui.html")


def _safe_view(name: str) -> dict:
    """Return profile view with proxy credentials redacted even inside `raw`."""
    data = ps.view(name)
    raw = dict(data.get("raw") or {})
    if raw.get("proxy"):
        raw["proxy"] = data.get("proxy_masked")
    data["raw"] = raw
    return data


def _run_selfcheck(name: str, port: int) -> dict:
    try:
        import websocket
    except ImportError as e:
        raise ps.ProfileError(
            "Self-check requires `websocket-client`. Install with `uv sync` or `pip install -e .`."
        ) from e

    prof = ps.load(name)
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as resp:
            targets = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise ps.ProfileError(f"Cannot reach CDP port {port}: {e}") from e

    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        raise ps.ProfileError(f"No page targets found on CDP port {port}.")

    ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024)
    _id = [0]

    def send(method: str, params: dict | None = None) -> dict:
        _id[0] += 1
        mine = _id[0]
        ws.send(json.dumps({"id": mine, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == mine:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})

    try:
        return self_verify.verify(send, prof)
    finally:
        ws.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "lensku-browser-webui"

    def log_message(self, *_args):
        pass

    def _check_origin(self) -> str | None:
        """Reject DNS rebinding and cross-site requests."""
        port = self.server.server_address[1]
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        if port in (80, 443):
            allowed_hosts |= {"127.0.0.1", "localhost", "[::1]"}
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in allowed_hosts:
            return (
                f"Rejected Host header {host!r}. Only loopback hosts "
                f"({', '.join(sorted(allowed_hosts))}) are allowed."
            )
        origin = self.headers.get("Origin")
        if origin is not None:
            allowed_origins = {f"http://{h}" for h in allowed_hosts}
            if origin.strip().lower() not in allowed_origins:
                return f"Rejected cross-origin request from {origin!r}."
        sfs = self.headers.get("Sec-Fetch-Site")
        if sfs is not None and sfs.strip().lower() not in ("same-origin", "none"):
            return f"Rejected cross-site request (Sec-Fetch-Site={sfs!r})."
        return None

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _json(self, data, code: int = 200):
        self._send(
            code,
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise ps.ProfileError(f"Invalid JSON request body: {e}") from e
        if not isinstance(data, dict):
            raise ps.ProfileError("Request body must be a JSON object.")
        return data

    def _route(self, method: str):
        parsed = urlparse(self.path)
        path = parsed.path
        parts = [unquote(p) for p in path.split("/") if p]

        why = self._check_origin()
        if why is not None:
            if method == "GET" and path in ("/", "/index.html"):
                return self._send(403, (why + "\n").encode("utf-8"), "text/plain; charset=utf-8")
            return self._json({"error": why}, 403)

        if method == "GET" and path in ("/", "/index.html"):
            return self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")

        if parts[:1] != ["api"]:
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        rest = parts[1:]

        try:
            if method == "GET" and rest == ["status"]:
                binp = ps.chrome_bin()
                return self._json({
                    "platform": sys.platform,
                    "binary": str(binp),
                    "binary_exists": binp.is_file(),
                    "home": str(ps.BASE),
                    "profiles_count": len(ps.list_names()),
                    "running_count": len(ps.all_running()),
                })

            if method == "GET" and rest == ["presets"]:
                return self._json({k: v for k, v in PRESETS.items()})

            if method == "POST" and rest == ["proxy", "test"]:
                b = self._body()
                url = str(b.get("proxy") or "").strip()
                if not url:
                    raise ps.ProfileError("Provide a proxy URL to test.")
                ps.validate_proxy(url)
                res = proxy_relay.test_proxy(
                    url,
                    target_host=str(b.get("target_host") or "example.com"),
                    target_port=int(b.get("target_port") or 443),
                    timeout=min(max(float(b.get("timeout") or 8.0), 1.0), 30.0),
                )
                res["proxy_masked"] = ps.mask_proxy(url)
                return self._json(res)

            if method == "GET" and rest == ["profiles"]:
                return self._json(ps.list_view())

            if method == "POST" and rest == ["profiles"]:
                b = self._body()
                name = str(b.pop("name", "") or "").strip()
                preset = str(b.pop("preset", "") or "").strip()
                kw = {
                    k: (v.strip() if isinstance(v, str) and v.strip() else None)
                    for k, v in b.items()
                    if k in ("proxy", "timezone", "accept_lang")
                }
                prof = ps.create(name, preset, **kw)
                wp = b.get("webrtc_policy")
                if isinstance(wp, str) and wp.strip() and wp.strip() != prof.webrtc_policy:
                    ps.update(prof.name, {"webrtc_policy": wp.strip()})
                return self._json(_safe_view(prof.name), 201)

            if rest[:1] == ["profiles"] and len(rest) >= 2:
                name = rest[1]
                action = rest[2] if len(rest) > 2 else None

                if action is None:
                    if method == "GET":
                        return self._json(_safe_view(name))
                    if method == "PATCH":
                        b = self._body()
                        fields: dict = {}
                        for k in ("proxy", "timezone", "accept_lang", "webrtc_policy"):
                            if k in b:
                                v = b[k]
                                if isinstance(v, str):
                                    v = v.strip() or None
                                fields[k] = v
                        if not fields:
                            raise ps.ProfileError("No updatable fields provided.")
                        ps.update(name, fields)
                        return self._json(_safe_view(name))
                    if method == "DELETE":
                        remove_udd = "udd=1" in parsed.query
                        ps.delete(name, remove_udd=remove_udd)
                        return self._json({"ok": True})

                if method == "POST" and action == "launch":
                    b = self._body()
                    port = b.get("debug_port") or None
                    no_sandbox = bool(b.get("no_sandbox", False))
                    info = ps.launch(
                        name,
                        debug_port=int(port) if port else None,
                        no_sandbox=no_sandbox,
                    )
                    return self._json({"ok": True, "running": info})

                if method == "POST" and action == "stop":
                    return self._json({"ok": True, "stopped": ps.stop(name)})

                if method == "POST" and action == "selfcheck":
                    info = ps.running(name)
                    if not info or not info.get("port"):
                        raise ps.ProfileError(
                            f"Profile {name} is not running with a CDP debug port. "
                            "Launch it with a CDP port first."
                        )
                    rep = _run_selfcheck(name, int(info["port"]))
                    return self._json(rep)

                if method == "POST" and action == "test-proxy":
                    prof = ps.load(name)
                    if not prof.proxy:
                        raise ps.ProfileError(f"Profile {name} has no proxy configured (direct connection).")
                    b = self._body()
                    res = proxy_relay.test_proxy(
                        prof.proxy,
                        target_host=str(b.get("target_host") or "example.com"),
                        target_port=int(b.get("target_port") or 443),
                        timeout=min(max(float(b.get("timeout") or 8.0), 1.0), 30.0),
                    )
                    res["proxy_masked"] = ps.mask_proxy(prof.proxy)
                    return self._json(res)

                if method == "GET" and action == "args":
                    prof = ps.load(name)
                    udd = str(ps.UDD_DIR / name)
                    args_out = []
                    for a in prof.to_chrome_args(udd):
                        if a.startswith("--proxy-server="):
                            raw_proxy = a[len("--proxy-server="):]
                            a = "--proxy-server=" + (ps.mask_proxy(raw_proxy) or "")
                        args_out.append(a)
                    return self._json({"args": args_out, "env": prof.launch_env()})

            return self._send(404, b"no such endpoint", "text/plain; charset=utf-8")

        except ps.ProfileError as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return self._json({"error": f"Server error: {e}"}, 500)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PATCH(self):
        self._route("PATCH")

    def do_DELETE(self):
        self._route("DELETE")


def serve(port: int = 8760, open_browser: bool = False) -> None:
    if not HTML.exists():
        sys.exit(f"Missing WebUI template: {HTML}")
    url = f"http://127.0.0.1:{port}/"
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    binp = ps.chrome_bin()
    print(f">>> Lensku Browser WebUI: {url}")
    print(f">>> Profile storage:      {ps.PROFILES_DIR}")
    print(
        f">>> Browser binary:       {binp}"
        f"{'' if binp.is_file() else '  (not found — set LENSKU_BROWSER_BIN or use Docker)'}"
    )
    print(">>> Listening on 127.0.0.1 only (local, no auth). Press Ctrl+C to quit.")
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n>>> WebUI stopped (running browser profiles remain active).")
    finally:
        srv.server_close()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Lensku Browser local Profile Manager WebUI")
    ap.add_argument("--port", type=int, default=8760, help="Localhost port (default: 8760)")
    ap.add_argument("--open", action="store_true", help="Open WebUI in default browser on startup")
    args = ap.parse_args(argv)
    serve(port=args.port, open_browser=args.open)


if __name__ == "__main__":
    main()
