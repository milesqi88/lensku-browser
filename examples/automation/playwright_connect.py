#!/usr/bin/env python3
"""Minimal Playwright (Python) CDP connection example for Lensku Browser.

Install Playwright separately:
  pip install playwright

Usage:
  python3 lensku_browser.py create bot_us --preset win-nvidia-rtx3060
  python3 lensku_browser.py launch bot_us --debug-port 9222
  python3 examples/automation/playwright_connect.py --port 9222
  python3 lensku_browser.py stop bot_us
"""
from __future__ import annotations

import argparse
import json
import sys


def main() -> None:
    ap = argparse.ArgumentParser(description="Connect Playwright to a running Lensku Browser over CDP")
    ap.add_argument("--port", type=int, default=9222, help="CDP port (default: 9222)")
    ap.add_argument("--url", default="about:blank", help="URL to open (default: about:blank)")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright is not installed. Run: pip install playwright")

    endpoint = f"http://127.0.0.1:{args.port}"
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(endpoint)
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.pages[0] if context.pages else context.new_page()
        if args.url and args.url != "about:blank":
            page.goto(args.url, wait_until="domcontentloaded")
        info = page.evaluate("""() => ({
            userAgent: navigator.userAgent,
            platform: navigator.platform,
            hardwareConcurrency: navigator.hardwareConcurrency,
            webdriver: navigator.webdriver,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone
        })""")
        print(json.dumps(info, indent=2))
        browser.close()


if __name__ == "__main__":
    main()
