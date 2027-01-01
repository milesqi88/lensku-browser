# Lensku Browser — CLI, WebUI, Proxy Relay, Automation & 13-Tool MCP Manual

> Complete English operator and integrator manual for **Lensku Browser** (`v0.2.x`, Apache License 2.0).
> See also: [`cli-webui-and-mcp.zh-CN.md`](cli-webui-and-mcp.zh-CN.md) · [`architecture.md`](architecture.md) · [`patches-and-fingerprints.md`](patches-and-fingerprints.md) · [`ai-reference.md`](ai-reference.md).

---

## 1. Installation & Environment Setup

### 1.1 Zero-Compile Linux x64 / WSL2 Install (Recommended)

```bash
git clone https://github.com/milesqi88/lensku-browser.git
cd lensku-browser

# 1. Inspect environment & binary status
python3 lensku_browser.py doctor --json

# 2. Download, SHA-256 verify & install prebuilt Chromium 149 to ~/.lensku-browser/bin/
python3 lensku_browser.py install

# 3. (Optional) Install CDP verification deps (`websocket-client`, `pillow`) + `lensku-browser` command
uv sync
# Or with standard venv:
# python3 -m venv .venv && .venv/bin/pip install -e .
```

### 1.2 Docker / WSL2 Setup (Linux, macOS & Windows)

```bash
# Builds Python 3.12 + Chromium Linux runtime libs + lensku-browser CLI/WebUI
docker compose up --build
# Open http://127.0.0.1:8760/ in your host browser
```

- Uses `network_mode: host` and `shm_size: "2gb"` so the WebUI (`127.0.0.1:8760`) and CDP (`127.0.0.1:9222`) remain strictly bound to host loopback.
- Mount an unpacked Linux x64 binary directory to `/opt/lensku-browser:ro` inside `docker-compose.yml` to launch Chromium inside the container.
- Faster Debian mirror build option: `docker build --build-arg APT_MIRROR=mirrors.ustc.edu.cn -t lensku-browser:local .`

### 1.3 Windows Double-Click Launchers
On Windows, profile CRUD, WebUI, `test-proxy`, `proxy_relay`, `lab-server`, and the 13-tool MCP server run natively without WSL:
- [`scripts/start-webui.bat`](../scripts/start-webui.bat) — auto-detects `.venv`, `py -3`, or `python` and launches `lensku_browser.py webui --open`.
- [`scripts/start-lab.bat`](../scripts/start-lab.bat) — auto-detects OpenSSL (including Git for Windows paths) and falls back to `tools/lab-server.py --http` when OpenSSL is absent.

---

## 2. Complete CLI Reference (All 16 Subcommands)

Run via `python3 lensku_browser.py <command>` or `lensku-browser <command>` (after `pip install -e .`).

### Environment Variables
| Variable | Default | Purpose |
|---|---|---|
| `LENSKU_BROWSER_BIN` | Auto-detected (`~/.lensku-browser/bin/chrome` → `./dist/lensku-browser/chrome` → `~/chromium/src/out/Default/chrome`) | Explicit Chromium binary override |
| `LENSKU_BROWSER_HOME` | `~/.lensku-browser` | Root for `profiles/`, `udd/`, `run/`, and `bin/` |
| `LENSKU_BROWSER_DEBUG_PORT` | `9222` | Default CDP port for `selfcheck` |
| `LENSKU_MCP_PORT` | `9222` | Default CDP port for `mcp` server |
| `HOST` / `PORT` / `LENSKU_LAB_CERT` / `LENSKU_LAB_KEY` | `127.0.0.1` / `8443` / `tools/_lab_cert.crt` / `tools/_lab_key.key` | Defaults for `lab` / `tools/lab-server.py` |

### Subcommand Reference

| Subcommand | Synopsis | Details |
|---|---|---|
| `doctor` | `lensku_browser.py doctor [--json]` | Checks Python >= 3.11, OS/arch, detected `host_timezone`, `LENSKU_BROWSER_HOME`, binary auto-discovery, `websocket-client`, `pillow`, and `openssl`. |
| `install` | `lensku_browser.py install [--version latest\|v0.2.1] [--dest DIR] [--force] [--dry-run] [--json]` | Downloads official Linux x64 tarball + `.sha256` from GitHub Releases, verifies SHA-256, extracts safely with atomic swap. |
| `webui` | `lensku_browser.py webui [--port 8760] [--open]` | Starts loopback-only (`127.0.0.1`) Profile Manager WebUI. |
| `mcp` | `lensku_browser.py mcp` | Starts zero-SDK stdio JSON-RPC 2.0 MCP server (13 tools). |
| `lab` | `lensku_browser.py lab [--host 127.0.0.1] [--port 8443] [--http] [--cert P] [--key P]` | Starts local HTTPS JA3/JA4 + 88-check JS detection lab (`--http` runs JS checks without OpenSSL). |
| `test-proxy` | `lensku_browser.py test-proxy <profile\|url> [--dest example.com:443] [--timeout 8] [--json]` | Tests TCP connect, proxy auth (`407` / SOCKS5 RFC 1929), and tunnel establishment; masks passwords; exit `0` on pass, `1` on fail. |
| `presets` | `lensku_browser.py presets` | Lists all 6 built-in device presets (`os`, cores, `webgl_renderer`). |
| `create` | `lensku_browser.py create <name> --preset <id> [--proxy URL] [--timezone IANA] [--lang STR] [--force]` | Creates profile JSON with fresh 16-hex `seed` and `fp_version=1`. `--force` rotates seed on a stopped profile while preserving `udd/<name>`. |
| `list` | `lensku_browser.py list` | Tabular overview of profiles, presets, cores, lease state (`pid N` / `idle`), warning count, and masked proxy. |
| `show` | `lensku_browser.py show <name> [--reveal-proxy]` | Prints profile JSON and resolved Chromium flags. Proxy passwords are redacted (`user:***@host:port`) unless `--reveal-proxy` is passed. |
| `update` | `lensku_browser.py update <name> [--proxy URL\|--clear-proxy] [--timezone TZ\|--clear-timezone] [--lang L\|--clear-lang] [--webrtc-policy P]` | Updates mutable runtime settings on a **stopped** profile (`seed` and hardware identity remain immutable). |
| `launch` | `lensku_browser.py launch <name> [--debug-port N] [--no-sandbox] [-- <extra-chrome-args>]` | Acquires atomic `O_EXCL` lease, starts local auth proxy relay if proxy has credentials, launches Chromium with sandbox enabled by default. |
| `stop` | `lensku_browser.py stop <name>` | Gracefully stops browser (`SIGTERM` → 6s → `SIGKILL`, or `taskkill /T` on Windows) and its `relay_pid`, removing the lease. |
| `ps` | `lensku_browser.py ps` | Lists live leased profiles (`pid`, `uptime`, `cdp=N`, `relay=:M`). |
| `selfcheck` | `lensku_browser.py selfcheck --name <profile> [--debug-port 9222]` | Runs `src/self_verify.py` over CDP; exit `0` if 0 `fail`-level checks failed, else `1`. |
| `delete` | `lensku_browser.py delete <name> [--remove-udd]` | Deletes profile JSON (refused while running); preserves `udd/<name>` cookies unless `--remove-udd` is set. |

### Exact `--json` Output Contracts

- **`doctor --json`**:
  ```json
  {
    "platform": "linux",
    "machine": "x86_64",
    "python": "3.12.3",
    "python_ok": true,
    "host_timezone": "UTC",
    "home": "/home/user/.lensku-browser",
    "profiles_count": 1,
    "running_count": 0,
    "binary": "/home/user/.lensku-browser/bin/chrome",
    "binary_exists": true,
    "binary_candidates": ["~/.lensku-browser/bin/chrome", "./dist/lensku-browser/chrome", "~/chromium/src/out/Default/chrome"],
    "deps": { "websocket_client": true, "pillow": true, "openssl": "/usr/bin/openssl" }
  }
  ```
- **`install --json`**:
  - `installed`: `{"status":"installed","version":"v0.2.1","destination":"...","binary":".../chrome","sha256":"<64-hex>","bytes":...,"files_extracted":...}`
  - `already_installed`: `{"status":"already_installed","version":"latest","destination":"...","binary":".../chrome","platform_supported":true}`
  - `dry_run`: `{"status":"dry_run","version":"v0.2.1","destination":"...","binary":".../chrome","already_installed":false,"platform_supported":true,"tarball_url":"...","sha256_url":"..."}`
  - `error` (exit 1): `{"status":"error","error":"..."}`
- **`test-proxy <target> --json`**:
  ```json
  {
    "ok": true,
    "scheme": "http",
    "connect_ms": 8.2,
    "latency_ms": 42.5,
    "target": "example.com:443",
    "detail": "HTTP CONNECT tunnel established (HTTP/1.1 200 Connection Established)",
    "proxy_masked": "http://user:***@proxy.example:8080"
  }
  ```

---

## 3. Local WebUI & Authenticated Proxy Relay

### 3.1 Using the WebUI
Start with `python3 lensku_browser.py webui --open` (or `python3 tools/webui.py --port 8760 --open`):
- **Header**: Live binary readiness pill (`Binary ready` vs `Binary missing`), profile & running counts, `+ New Profile`, `Refresh`.
- **Profile Detail**: Launch / Launch + CDP (editable port) / Stop / Edit Settings / **Test Proxy** / **Run Self-Check** / **Automation Code** (1-click copyable Playwright, Puppeteer, and Raw CDP snippets pre-filled with profile name & port) / Inspect Flags / Delete.
- **Create Form**: Includes a pre-save **Test Proxy** button (`POST /api/proxy/test`) to verify credentials before saving.
- **Security**: Loopback-only (`127.0.0.1`), `Host`/`Origin`/`Sec-Fetch-Site` enforcement on both HTML and `/api/*`, `esc()` XSS escaping, and redacted proxy passwords in all JSON responses.

### 3.2 Authenticated Proxy Relay (`src/proxy_relay.py`)
Supported schemes:
- Direct (no relay spawned): `http://host:port`, `https://host:port`, `socks5://host:port`, `socks5h://host:port`, `socks4://host:port`.
- Authenticated (automatic loopback relay on `launch`): `http://user:pass@host:port`, `https://user:pass@host:port`, `socks5://user:pass@host:port`, `socks5h://user:pass@host:port`. (`socks4://user:pass@...` is rejected because SOCKS4 lacks password auth.)

Verify a proxy before launching:
```bash
python3 lensku_browser.py test-proxy socks5://user:pass@proxy.example:1080 --json
```

---

## 4. Automation Integration (Playwright, Puppeteer & Raw CDP)

Launch a profile with `--debug-port 9222`, then attach any CDP client (see [`examples/automation/README.md`](../examples/automation/README.md)):

- **Playwright (Python)** — [`examples/automation/playwright_connect.py`](../examples/automation/playwright_connect.py):
  ```python
  from playwright.sync_api import sync_playwright
  with sync_playwright() as p:
      browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
      page = browser.contexts[0].pages[0]
      page.goto("https://example.com")
      browser.close()
  ```
- **Puppeteer Core (Node.js ESM)** — [`examples/automation/puppeteer_connect.mjs`](../examples/automation/puppeteer_connect.mjs):
  ```js
  import puppeteer from "puppeteer-core";
  const browser = await puppeteer.connect({ browserURL: "http://127.0.0.1:9222", defaultViewport: null });
  const [page] = await browser.pages();
  await page.goto("https://example.com");
  await browser.disconnect();
  ```
- **Raw CDP (Python `websocket-client`)** — [`examples/automation/cdp_minimal.py`](../examples/automation/cdp_minimal.py):
  ```bash
  uv run python3 examples/automation/cdp_minimal.py --port 9222 --url https://example.com
  ```

---

## 5. 13-Tool MCP Server & Per-Seed Human Input

Start via `python3 lensku_browser.py mcp` or `python3 tools/mcp-server.py` (client configs for Claude Desktop, Cursor, Antigravity, and Codex are in [`examples/mcp/README.md`](../examples/mcp/README.md)).

### Recommended Pairing with `chrome-devtools` MCP
1. Call Lensku Browser MCP `open_profile` (opens CDP on `127.0.0.1:9222` by default, configurable via `LENSKU_MCP_PORT`).
2. Attach `chrome-devtools` MCP (`--browserUrl http://127.0.0.1:9222`) for **read operations** (DOM snapshots, screenshots, console, network).
3. Use Lensku Browser MCP for **profile lifecycle**, **`verify_identity`**, and **human-like write operations** (`human_click`, `human_type`, `human_type_ime`, `human_scroll`, `human_press_key`).

### Complete 13-Tool Reference

| Tool | Parameters | Return / Behavior |
|---|---|---|
| `list_profiles` | *(none)* | Table of all profiles (`NAME \| PRESET \| OS \| TIMEZONE \| LANG \| PROXY \| STATE`), passwords masked (`[auth]`) |
| `create_profile` | `name`*, `preset`*, `proxy?`, `timezone?`, `accept_lang?` | Creates profile, returns masked summary & geo warnings |
| `update_profile` | `name`*, `proxy?`, `timezone?`, `accept_lang?`, `webrtc_policy?` | Updates mutable fields (null/empty clears); rejects running profile |
| `test_proxy` | `name?` or `proxy?`, `target_host?`, `target_port?`, `timeout?` | Probes connectivity & auth; returns `[PASS\|FAIL]` + latency + masked proxy |
| `open_profile` | `name`*, `debug_port?` (`9222`), `no_sandbox?` (`false`) | Acquires lease, starts auth relay if needed, waits up to 10s for CDP `/json`, stops fail-closed on timeout |
| `close_profile` | `name`* | Stops browser & relay, clears port cursor/seed state if matching |
| `list_pages` | `debug_port?` (`9222`) | Lists open page tabs (`targetId \| url \| title`) |
| `verify_identity` | `name?`, `page?`, `debug_port?` | Runs `src/self_verify.py` against active profile & page |
| `human_click` | `selector?` or (`x?`,`y?`), `page?`, `debug_port?` | Auto-scrolls off-screen selectors via wheel notches, moves along minimum-jerk curve with overshoot/jitter, clicks with `force=0.5` |
| `human_type` | `text`*, `selector?`, `x?`, `y?`, `page?`, `debug_port?` | Focuses target if provided; dispatches `keyDown`/`keyUp` with valid US `code`/`windowsVirtualKeyCode`/`modifiers` and per-seed dwell/flight timing |
| `human_type_ime` | `pinyin_steps`* (`string[]`), `text`*, `selector?`, `x?`, `y?`, `page?`, `debug_port?` | Emits unpaired `keyUp` + `Input.imeSetComposition` + `Input.insertText` for realistic CJK IME behavior |
| `human_scroll` | `dy`* (`int`, positive = down), `page?`, `debug_port?` | Splits scroll into natural 120px `mouseWheel` notches |
| `human_press_key` | `key`* (`Enter`, `Tab`, `Escape`, `Backspace`, `ArrowUp/Down/Left/Right`), `page?`, `debug_port?` | Dispatches `rawKeyDown` + human dwell (50–120 ms) + `keyUp` |

---

## 6. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `install` says `Prebuilt binaries are currently Linux x64 only` | Running on macOS or Windows | Use `docker compose up --build` (Docker/WSL2) or build on Linux; CLI/WebUI/MCP/proxy tools still run natively |
| `Cannot reach CDP port 9222` | Browser not launched with `--debug-port 9222` or port occupied | Run `lensku_browser.py ps` to check active ports; launch with `--debug-port 9222` |
| `Profile <name> is already running` | Active `O_EXCL` lease in `run/<name>.json` | Run `lensku_browser.py stop <name>` first (stale leases from dead processes auto-prune on `ps`/`running`) |
| `Proxy authentication failed (HTTP 407)` or `SOCKS5 authentication failed` | Wrong credentials or IP-allowlist required by upstream proxy | Verify with `lensku_browser.py test-proxy <name> --json`; URL-encode special characters in username/password (`@` → `%40`, `:` → `%3A`) |
| `openssl was not found in PATH` when running `lab` on Windows | OpenSSL not installed or not in default Git for Windows paths | Run `python3 lensku_browser.py lab --http` (or `scripts\start-lab.bat`) for JS checks, or install Git for Windows / OpenSSL for HTTPS JA3/JA4 |
| `Missing dependency websocket-client` during `selfcheck` or MCP page tools | Optional CDP deps not installed | Run `uv sync` or `pip install -e .` |
| `WebUI returns 403 Rejected Host/Origin` | Accessing WebUI via non-loopback hostname or reverse proxy | Open directly at `http://127.0.0.1:8760/` (loopback-only security design) |
| `UA-CH check warns Non-secure context` in `selfcheck` | Active tab is on `about:blank` or plain `http://` (non-loopback) | Navigate to `https://...` or `http://127.0.0.1:...` before running `selfcheck` |
