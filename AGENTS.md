# AGENTS.md — Lensku Browser

Operational contract for AI coding and browser agents (Claude Code, Codex, Antigravity, Cursor) working in or using `milesqi88/lensku-browser`.

## 1. Quick Commands (Non-Interactive, AI-Friendly)

```bash
# Check Python, binary auto-discovery, and optional deps (structured JSON)
python3 lensku_browser.py doctor --json

# Download + SHA-256 verify + install prebuilt Linux x64 Chromium binary into ~/.lensku-browser/bin/
python3 lensku_browser.py install --json
python3 lensku_browser.py install --version v0.2.1 --dry-run --json

# Manage isolated device profiles
python3 lensku_browser.py presets
python3 lensku_browser.py create work-01 --preset win-nvidia-rtx3060 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py list
python3 lensku_browser.py show work-01              # proxy credentials redacted by default
python3 lensku_browser.py test-proxy work-01 --json
python3 lensku_browser.py launch work-01 --debug-port 9222
python3 lensku_browser.py selfcheck --name work-01 --debug-port 9222
python3 lensku_browser.py stop work-01

# Start local WebUI (127.0.0.1:8760) or stdio MCP server (13 tools)
python3 lensku_browser.py webui --port 8760
python3 lensku_browser.py mcp
```

## 2. MCP Server Integration (Recommended for AI Agents)

Start via stdio JSON-RPC 2.0: `python3 tools/mcp-server.py` (or `lensku-browser mcp` after `pip install -e .`).

- **13 built-in tools**:
  - Lifecycle & Proxy: `list_profiles`, `create_profile`, `update_profile`, `test_proxy`, `open_profile`, `close_profile`
  - Inspection & Verification: `list_pages`, `verify_identity`
  - Per-seed Human-like CDP Input: `human_click`, `human_type`, `human_type_ime`, `human_scroll`, `human_press_key`
- **Recommended pairing**: Attach `chrome-devtools` MCP (`--browserUrl http://127.0.0.1:<cdp_port>`) for DOM snapshots/network/console reads, and call `lensku-browser` MCP for profile lifecycle, proxy verification, and human-like write actions.

## 3. Repository Map

- `lensku_browser.py` — Main cross-platform CLI entrypoint (Python >= 3.11 stdlib)
- `src/profile_store.py` — Profile persistence, atomic `O_EXCL` leases, binary auto-discovery
- `src/device_profiles.py` — Consistent device presets & `--fp-*` Chromium flag generator
- `src/installer.py` — Prebuilt Linux x64 release downloader + SHA-256 verifier + safe extractor
- `src/proxy_relay.py` — Pure-stdlib asyncio loopback relay for authenticated HTTP/HTTPS/SOCKS5 proxies
- `src/webui.py` / `src/webui.html` — Loopback-only (`127.0.0.1`) Profile Manager WebUI
- `src/mcp_server.py` / `src/human_input.py` — Zero-SDK MCP server & seeded human input engine
- `patches/` — 12 pure BSD-2/BSD-3 Chromium `149.0.7827.200` kernel patches
- `tests/` — Unit tests (`python3 -m unittest discover -s tests -v`)

## 4. Verification & Boundaries

- Run tests after any code edit: `python3 -m unittest discover -s tests -v`
- Never pass proxy credentials on command lines that get logged; `src/proxy_relay.py` receives credentials via stdin only, and `show` redacts passwords unless `--reveal-proxy` is explicitly requested.
- Never commit real proxies, cookies, `user-data-dir`, or `LENSKU_BROWSER_HOME` runtime state.
- Public license is **Apache License 2.0** (`LICENSE` + `NOTICE`); Chromium `patches/` remain upstream BSD-2/BSD-3 (`THIRD_PARTY_NOTICES.md`).

## 5. Lensku Ecosystem Handoff

- Need engine-level JS/WebIDL/network observability? → `milesqi88/lensku-lab`
- Need Babel JS AST deobfuscation? → `milesqi88/lensku-ast`
- Need offline Node.js browser environment replay? → `milesqi88/lensku-runtime`
