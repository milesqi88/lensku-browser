---
name: lensku-browser
description: Operate Lensku Browser (Apache-2.0 Chromium 149 anti-detection browser) via CLI or 13-tool MCP server to install prebuilt binaries, create isolated device profiles, verify proxies, launch CDP sessions, run identity self-checks, and perform human-like interactions.
---

# Lensku Browser Skill

Use this skill whenever the user wants to install, configure, launch, verify, or automate **Lensku Browser** (`milesqi88/lensku-browser`).

## 1. Environment Check & Binary Install

Always start with a structured check:

```bash
python3 lensku_browser.py doctor --json
```

If `binary_exists` is `false` on Linux x64:

```bash
python3 lensku_browser.py install --json
```

On macOS or Windows, either run via Docker (`docker compose up`) or set `LENSKU_BROWSER_BIN` to an existing build.

## 2. Profile Lifecycle (Zero-Leak Defaults)

```bash
python3 lensku_browser.py presets
python3 lensku_browser.py create <name> --preset win-nvidia-rtx3060 [--proxy socks5://user:pass@host:1080] [--timezone America/New_York] [--lang en-US,en]
python3 lensku_browser.py test-proxy <name> --json
python3 lensku_browser.py launch <name> --debug-port 9222
python3 lensku_browser.py selfcheck --name <name> --debug-port 9222
python3 lensku_browser.py stop <name>
```

Rules:
- Never pass `--reveal-proxy` unless the user explicitly asks to inspect plaintext credentials.
- Each profile uses an atomic single-instance lease; always `stop` before `delete`.

## 3. MCP Server Mode (Preferred for Live Browser Tasks)

Expose the 13 built-in MCP tools (`list_profiles`, `create_profile`, `update_profile`, `test_proxy`, `open_profile`, `close_profile`, `list_pages`, `verify_identity`, `human_click`, `human_type`, `human_type_ime`, `human_scroll`, `human_press_key`) via:

```json
{
  "mcpServers": {
    "lensku-browser": {
      "command": "python3",
      "args": ["/path/to/lensku-browser/tools/mcp-server.py"]
    }
  }
}
```

Pair with `chrome-devtools` MCP (`--browserUrl http://127.0.0.1:<cdp_port>`) for DOM snapshots and network inspection while using `lensku-browser` MCP for profile lifecycle and human-like input.

## 4. Verification

```bash
python3 -m unittest discover -s tests -v
```
