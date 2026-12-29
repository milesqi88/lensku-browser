# Automation & CDP Integration Examples

Lensku Browser exposes standard Chrome DevTools Protocol (CDP) when launched with `--debug-port`:

```bash
python3 lensku_browser.py create bot_us --preset win-nvidia-rtx3060 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py launch bot_us --debug-port 9222
```

Because Lensku Browser patches fingerprint surfaces inside Chromium/Blink rather than injecting JS overrides, attaching via CDP preserves `navigator.webdriver === false`, consistent HTTP `Sec-CH-UA*` + JS `userAgentData`, deterministic Canvas/WebGL/Audio noise, and automatic authenticated proxy relaying.

## Examples

| File | Stack | Command |
|---|---|---|
| [`cdp_minimal.py`](cdp_minimal.py) | Raw CDP (`websocket-client`) | `uv run python3 examples/automation/cdp_minimal.py --port 9222` |
| [`playwright_connect.py`](playwright_connect.py) | Playwright Python (`connect_over_cdp`) | `python3 examples/automation/playwright_connect.py --port 9222` |
| [`puppeteer_connect.mjs`](puppeteer_connect.mjs) | Puppeteer Core (Node.js ESM) | `node examples/automation/puppeteer_connect.mjs http://127.0.0.1:9222` |

When done:

```bash
python3 lensku_browser.py stop bot_us
```
