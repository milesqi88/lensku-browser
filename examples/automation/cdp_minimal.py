#!/usr/bin/env python3
"""Minimal raw-CDP attachment example for Lensku Browser.

Requires only `websocket-client` (already included in `uv sync` / `pip install -e .`).

Usage:
  python3 lensku_browser.py create bot_us --preset win-nvidia-rtx3060
  python3 lensku_browser.py launch bot_us --debug-port 9222
  uv run python3 examples/automation/cdp_minimal.py --port 9222
  python3 lensku_browser.py stop bot_us
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request


def main() -> None:
    ap = argparse.ArgumentParser(description="Attach to a running Lensku Browser instance over raw CDP")
    ap.add_argument("--port", type=int, default=9222, help="CDP port (default: 9222)")
    ap.add_argument("--url", default="about:blank", help="Optional URL to navigate to before probing")
    args = ap.parse_args()

    try:
        import websocket
    except ImportError:
        sys.exit("Install websocket-client first: `uv sync` or `pip install -e .`")

    with urllib.request.urlopen(f"http://127.0.0.1:{args.port}/json", timeout=5) as resp:
        targets = json.loads(resp.read().decode("utf-8"))
    pages = [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
    if not pages:
        sys.exit(f"No page target found on http://127.0.0.1:{args.port}/json")

    ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], max_size=32 * 1024 * 1024)
    msg_id = 0

    def send(method: str, params: dict | None = None) -> dict:
        nonlocal msg_id
        msg_id += 1
        ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(ws.recv())
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    try:
        if args.url and args.url != "about:blank":
            send("Page.navigate", {"url": args.url})
        expr = """(() => ({
            userAgent: navigator.userAgent,
            platform: navigator.platform,
            hardwareConcurrency: navigator.hardwareConcurrency,
            webdriver: navigator.webdriver,
            language: navigator.language,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
            outerSize: [window.outerWidth, window.outerHeight]
        }))()"""
        res = send("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        print(json.dumps(res["result"]["value"], indent=2, ensure_ascii=False))
    finally:
        ws.close()


if __name__ == "__main__":
    main()
