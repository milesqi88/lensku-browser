# Lensku Browser — AI Agent Technical Reference

> Canonical single-file reference for LLMs & coding agents (`https://lensku.com/llms/browser.txt`).
> Repository: `https://github.com/milesqi88/lensku-browser` · Website: `https://lensku.com/browser/` · License: Apache-2.0 (`LICENSE` + `NOTICE`; `patches/`: upstream BSD-2/BSD-3) · Runtime: Python >= 3.11 (stdlib-only core; optional `websocket-client>=1.7`, `pillow>=10.0`) · Pinned Chromium: `149.0.7827.200`.

---

## 1. Capability & Security Boundaries

### Supported (Wave 1 / v0.2.x Public Release)
- **12 pure-BSD Chromium `149.0.7827.200` patches** (`0001`–`0008`, `0010`–`0012`, `0017`, 13 upstream files, 0 LGPL): `hardwareConcurrency` (main + Worker), renderer `--fp-*` IPC forwarding, Canvas 3-path pixel-identical noise (`toDataURL` ≡ `getImageData` ≡ `toBlob`), WebGL vendor/renderer & RGBA8 `readPixels` noise, Audio time (`AudioBuffer`) & frequency (`AnalyserNode`) noise, single-source browser-process UA-CH (`Sec-CH-UA*` HTTP + JS `userAgentData` + `navigator.platform`), fail-closed WebRTC IP handling policy, headless non-zero `outerWidth`/`outerHeight`.
- **Cross-platform control plane (Linux / macOS / Windows)**: 16-command CLI (`lensku_browser.py`), atomic `O_EXCL` single-instance leases (`src/profile_store.py`), immutable hardware identity vs 4 mutable runtime fields, binary auto-discovery, loopback-only WebUI (`127.0.0.1:8760`), stdin-only authenticated proxy relay (`http`/`https` Basic + `socks5`/`socks5h` RFC 1929), protocol-level `test_proxy()`, 13-tool stdio JSON-RPC 2.0 MCP server + per-seed `HumanInput`.
- **Zero-compile Linux x64 install**: `python3 lensku_browser.py install --json` downloads, SHA-256 verifies, and atomically installs prebuilt Chromium (`197 MB`, free codecs, dynamic LGPL `libffmpeg.so`, `enable_widevine=false`, `is_chrome_branded=false`) to `~/.lensku-browser/bin/chrome`. Docker/WSL2 via `docker compose up --build`.
- **Zero-external-network verification**: `examples/local-verify/run_demo.py` (19 assertions), `tools/fp-regress.py` (10 groups, 48 checks), `tools/golden-snapshot.py` (`FP_ALGO_VERSION = 1`), `tools/lab-server.py` (raw `MSG_PEEK` JA3/JA4 + 88 JS checks + `--http` fallback), `src/self_verify.py`.

### Explicit Non-Goals / Not Included in Public Wave 1
- **Not yet covered by Wave 1 patches (roadmap Wave 2/3)**: screen geometry / CSS media-query spoofing, font enumeration guard / font packs, Geolocation / SpeechSynthesis voice catalogs, WebGL numeric/extension capability matrix clamping, `mediaDevices` synthesis, WebGPU adapter spoofing, native Windows/macOS prebuilt Chromium binaries.
- **Honest verification boundary**: `selfcheck` / `verify_identity` checks *internal consistency* only; passing does not guarantee bypassing arbitrary external telemetry.
- **Strict safety defaults**: Chromium sandbox is enabled by default (`--no-sandbox` opt-in only); WebUI binds `127.0.0.1` only with `Host`/`Origin`/`Sec-Fetch-Site` guards; proxy passwords are never passed in CLI args to Chromium or relay processes and are redacted by default unless `--reveal-proxy` is explicitly requested.

---

## 2. Standard 5-Step Agent Workflow

Always start with `--json` diagnostics. Never expose plaintext proxy passwords in logs.

```bash
# Step 1: Diagnose OS, Python, binary availability, and optional deps
python3 lensku_browser.py doctor --json

# Step 2: Install prebuilt Linux x64 binary if binary_exists is false (Linux x64 / WSL2)
python3 lensku_browser.py install --json
# (Preview without downloading: python3 lensku_browser.py install --dry-run --json)

# Step 3: Create isolated profile and verify proxy before launch
python3 lensku_browser.py create work-01 --preset win-nvidia-rtx3060 \
  --proxy socks5://user:pass@proxy.example:1080 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py test-proxy work-01 --json

# Step 4: Launch with CDP (auto-starts loopback auth proxy relay if credentials exist) & self-verify
python3 lensku_browser.py launch work-01 --debug-port 9222
python3 lensku_browser.py selfcheck --name work-01 --debug-port 9222

# Step 5: Automate (Playwright/Puppeteer/CDP or 13-tool MCP + chrome-devtools MCP), then stop cleanly
python3 lensku_browser.py stop work-01
```

---

## 3. Scenario → CLI / MCP / Tool Decision Table

| Scenario | Primary Action | Notes / Guard |
|---|---|---|
| First-time environment check | `python3 lensku_browser.py doctor --json` | Returns `binary_exists`, `deps`, `host_timezone` |
| Install prebuilt binary on Linux x64 / WSL2 | `python3 lensku_browser.py install --json` | SHA-256 verified; extracts to `~/.lensku-browser/bin/` |
| Run on macOS or Windows without Linux build | `docker compose up --build` (or WebUI/CLI CRUD locally) | Prebuilt binary is Linux x64 only; CLI/WebUI/MCP/proxy relay run natively on all OSes |
| Manage profiles visually | `python3 lensku_browser.py webui --open` | Loopback `127.0.0.1:8760` only; includes Test Proxy, Self-Check, Copy Code |
| Validate residential auth proxy before launching | `python3 lensku_browser.py test-proxy <name\|url> --json` or MCP `test_proxy` | Tests HTTP CONNECT (catches 407) & SOCKS5 RFC 1929 auth; redacts password |
| Rotate proxy / timezone / language on existing profile | `python3 lensku_browser.py update <name> ...` or MCP `update_profile` | Profile must be stopped; hardware identity & `seed` remain immutable |
| Change OS / GPU / CPU / seed | `python3 lensku_browser.py create <new_name> --preset ...` (or `create <name> --force`) | `--force` rotates `seed` while preserving `udd/<name>` |
| Inspect TLS JA3/JA4 + 88 JS checks locally | `python3 lensku_browser.py lab` (or `--http` without OpenSSL) | Uses raw `socket.MSG_PEEK` (no MITM); `/dashboard` shows live metrics |
| AI agent reading DOM / screenshots / network | `chrome-devtools` MCP (`--browserUrl http://127.0.0.1:9222`) | Pair on the same CDP port opened by `open_profile` |
| AI agent clicking / typing / scrolling / IME | `lensku-browser` MCP `human_*` tools | Uses per-seed `BehaviorTraits` & `force=0.5`; avoids `pressure=0` / zero-move clicks |
| Check profile consistency before sensitive actions | `lensku_browser.py selfcheck --name <n>` or MCP `verify_identity` | Navigate to `https://` or `http://127.0.0.1` for full UA-CH check |
| Verify repo after code edits | `python3 -m unittest discover -s tests -v` | Pure stdlib offline suite; add `tools/fp-regress.py` when binary is available |

---

## 4. Compact Reference Dictionary

### 4.1 All 16 CLI Subcommands (`lensku_browser.py` / `lensku-browser`)
| Command | Arguments & Flags | Behavior / Exit |
|---|---|---|
| `doctor` | `[--json]` | Inspects Python, OS, `host_timezone`, `home`, `binary_exists`, `websocket_client`, `pillow`, `openssl` |
| `install` | `[--version latest\|vX.Y.Z] [--dest DIR] [--force] [--dry-run] [--json]` | Downloads & SHA-256 verifies Linux x64 tarball to `~/.lensku-browser/bin/` |
| `webui` | `[--port 8760] [--open]` | Starts `127.0.0.1`-only Profile Manager WebUI |
| `mcp` | *(none)* | Starts stdio JSON-RPC 2.0 MCP server (13 tools; env `LENSKU_MCP_PORT`, default `9222`) |
| `lab` | `[--host 127.0.0.1] [--port 8443] [--http] [--cert P] [--key P]` | Starts `tools/lab-server.py` (HTTPS JA3/JA4 + JS lab, or `--http` JS-only) |
| `test-proxy` | `<profile\|url> [--dest example.com:443] [--timeout 8] [--json]` | Protocol probe (HTTP/HTTPS CONNECT, SOCKS5 RFC 1929, SOCKS4); exit 0 pass / 1 fail |
| `presets` | *(none)* | Lists all 6 built-in device presets |
| `create` | `<name> --preset <id> [--proxy URL] [--timezone IANA] [--lang STR] [--force]` | Creates profile with random 16-hex `seed` & `fp_version=1`; rejects running `--force` |
| `list` | *(none)* | Lists profiles with preset, cores, lease state, warning count, masked proxy |
| `show` | `<name> [--reveal-proxy]` | Prints profile JSON + resolved Chromium flags (proxy masked unless `--reveal-proxy`) |
| `update` | `<name> [--proxy URL\|--clear-proxy] [--timezone TZ\|--clear-timezone] [--lang L\|--clear-lang] [--webrtc-policy P]` | Updates mutable runtime fields only (profile must be stopped) |
| `launch` | `<name> [--debug-port N] [--no-sandbox] [-- <extra-chrome-args>]` | Acquires `O_EXCL` lease, starts auth proxy relay if needed, launches Chromium |
| `stop` | `<name>` | Gracefully terminates browser (`SIGTERM`/6s/`SIGKILL` or `taskkill`) + `relay_pid`, removes lease |
| `ps` | *(none)* | Lists active leased instances (`pid`, `uptime`, `cdp`, `relay`) |
| `selfcheck` | `--name <profile> [--debug-port 9222]` | Connects via CDP (`websocket-client`), runs `src/self_verify.py`; exit 0 pass / 1 fail |
| `delete` | `<name> [--remove-udd]` | Deletes profile JSON (rejected while running); preserves `udd/<name>` unless `--remove-udd` |

**Environment Variables:** `LENSKU_BROWSER_BIN` (binary override), `LENSKU_BROWSER_HOME` (default `~/.lensku-browser`), `LENSKU_BROWSER_DEBUG_PORT` (default `9222`), `LENSKU_MCP_PORT` (default `9222`), `HOST`/`PORT`/`LENSKU_LAB_CERT`/`LENSKU_LAB_KEY` (`lab-server.py`).

### 4.2 All 13 MCP Tools (`src/mcp_server.py`, Protocol `2025-06-18`)
| Tool | Required Args | Optional Args | Purpose |
|---|---|---|---|
| `list_profiles` | — | — | Table of profiles, presets, OS, TZ, lang, masked proxy, lease state, warnings |
| `create_profile` | `name`, `preset` | `proxy`, `timezone`, `accept_lang` | Creates profile; returns masked summary + warnings |
| `update_profile` | `name` | `proxy`, `timezone`, `accept_lang`, `webrtc_policy` | Updates mutable fields (null/empty clears); rejects running profile |
| `test_proxy` | `name` or `proxy` | `target_host` (`example.com`), `target_port` (`443`), `timeout` (`8`) | Probes reachability + auth; returns `[PASS\|FAIL]` + latency + masked proxy |
| `open_profile` | `name` | `debug_port` (`9222`), `no_sandbox` (`false`) | Launches profile + auth relay, waits up to 10s for CDP `/json`, fail-closed stops on timeout |
| `close_profile` | `name` | — | Stops browser + proxy relay, clears port mouse/seed cache if matching |
| `list_pages` | — | `debug_port` (`9222`) | Lists open `type=="page"` targets (`targetId \| url \| title`) |
| `verify_identity` | — | `name`, `page`, `debug_port` | Runs `src/self_verify.py` against active profile & tab |
| `human_click` | `selector` or (`x`,`y`) | `page`, `debug_port` | Minimum-jerk trajectory (auto-scrolls via wheel if off-screen) + `force=0.5` click |
| `human_type` | `text` | `selector`, `x`, `y`, `page`, `debug_port` | Clicks target if given; types ASCII with per-seed dwell/flight & valid `code`/`vk`/`modifiers` |
| `human_type_ime` | `pinyin_steps`, `text` | `selector`, `x`, `y`, `page`, `debug_port` | Unpaired `keyUp` + `Input.imeSetComposition` + `Input.insertText` for CJK |
| `human_scroll` | `dy` | `page`, `debug_port` | Multi-notch `mouseWheel` events (120px/notch; positive = down) |
| `human_press_key` | `key` | `page`, `debug_port` | `Enter`, `Tab`, `Escape`, `Backspace`, `ArrowUp`/`Down`/`Left`/`Right` with human dwell |

### 4.3 All 12 Pure-BSD Kernel Patches (`patches/`, Chromium `149.0.7827.200`)
| Patch | Upstream File(s) & License | Switch(es) | Mechanism |
|---|---|---|---|
| `0001-fake-hardware-concurrency.patch` | `navigator_concurrent_hardware.cc` (BSD-3) | `--fp-hardware-concurrency=N` | Overrides shared `Navigator`/`WorkerNavigator` base class |
| `0002-forward-fp-switches-to-renderer.patch` | `render_process_host_impl.cc` (BSD-3) | Forwards 10 `fp-*` switches | Browser-to-renderer IPC allowlist |
| `0003-canvas-fingerprint-noise.patch` | `image_data_buffer.cc` (BSD-3) | `--fp-seed` | Position-dependent sparse `±1` (~1/32 px, channel-independent RGB) on `ToDataURL`/`EncodeImage` |
| `0004-webgl-renderer-vendor.patch` | `webgl_rendering_context_base.cc` (BSD-2) | `--fp-webgl-vendor`, `--fp-webgl-renderer` | Spoofs `UNMASKED_VENDOR_WEBGL` / `UNMASKED_RENDERER_WEBGL` |
| `0005-audio-fingerprint-noise.patch` | `audio_buffer.cc`, `audio_buffer.h` (BSD-3) | `--fp-seed` | Sub-domain `^0x00A0D1051C0FFEEE`; idempotent `±1e-3` on JS `getChannelData`/`copyFromChannel` |
| `0006-os-identity-spoof.patch` | `user_agent_utils.cc`, `navigator_base.cc` (BSD-3) | `--fp-ua-platform`, `--fp-ua-platform-version`, `--fp-ua-arch`, `--fp-ua-bitness` (+ opt `--fp-ua-full-version`, `--fp-platform`) | Single-source browser-process UA-CH (HTTP + JS + Workers) + `"Google Chrome"` brand + derived `navigator.platform` |
| `0007-webrtc-force-policy.patch` | `peer_connection_dependency_factory.cc` (BSD-3) | `--fp-webrtc-policy` | Renderer-level fail-closed ICE policy (`default_public_interface_only` or `kDisableNonProxiedUdp`) |
| `0008-headless-outerwindow-size.patch` | `local_dom_window.cc` (BSD-2) | *(automatic)* | Headless `0x0` `RootWindowRect` falls back to top-level `innerWidth`/`innerHeight` |
| `0010-getimagedata-noise.patch` | `base_rendering_context_2d.cc` (BSD-3) | `--fp-seed` | Absolute-coordinate (`origin + local`) noise matching `0003` bit-for-bit |
| `0011-webgl-readpixels-noise.patch` | `webgl_rendering_context_base.cc` (BSD-2) | `--fp-seed` | Framebuffer-coordinate sparse `±1` noise on `GL_RGBA`/`GL_UNSIGNED_BYTE` `readPixels` |
| `0012-analyser-frequency-noise.patch` | `realtime_analyser.cc` (BSD-2) | `--fp-seed` | Sub-domain `^0x00F7E9A1B3C5D701`; readout-point `±1e-3` on float/byte frequency data |
| `0017-canvas-toblob-noise.patch` | `canvas_async_blob_creator.cc` (BSD-3) | `--fp-seed` | Disables main-thread idle encoding so `toBlob` uses `0003` `EncodeImage` path |

### 4.4 All 6 Built-In Device Presets (`src/device_profiles.py`, `CHROME_VERSION="149.0.0.0"`)
| Preset ID | OS / UA-CH | Cores | `webgl_vendor` | `webgl_renderer` |
|---|---|---|---|---|
| `win-nvidia-rtx3060` | Windows `19.0.0` `x86`/64 | `12` | `Google Inc. (NVIDIA)` | `ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-nvidia-rtx4070` | Windows `19.0.0` `x86`/64 | `16` | `Google Inc. (NVIDIA)` | `ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-intel-uhd630` | Windows `19.0.0` `x86`/64 | `8` | `Google Inc. (Intel)` | `ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-amd-rx6600` | Windows `19.0.0` `x86`/64 | `12` | `Google Inc. (AMD)` | `ANGLE (AMD, AMD Radeon RX 6600 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `mac-apple-m1` | macOS `15.6.1` `arm`/64 | `8` | `Google Inc. (Apple)` | `ANGLE (Apple, ANGLE Metal Renderer: Apple M1, Unspecified Version)` |
| `mac-apple-m2pro` | macOS `15.6.1` `arm`/64 | `10` | `Google Inc. (Apple)` | `ANGLE (Apple, ANGLE Metal Renderer: Apple M2 Pro, Unspecified Version)` |

All presets default to `screen_size="1920x1080"`, `device_pixel_ratio=1.0`, `webrtc_policy="disable_non_proxied_udp"`, `fp_version=1`, and automatically emit `--disable-field-trial-config` and `--disable-accelerated-2d-canvas`. `launch_env()` sets `TZ`, `LANG`, `LC_ALL`, and `LANGUAGE`.

---

## 5. Exact `--json` Output Schemas

### `doctor --json`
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

### `install --json`
- Installed: `{"status":"installed","version":"v0.2.1","destination":"...","binary":".../chrome","sha256":"<64-hex>","bytes":206569472,"files_extracted":16}`
- Already installed: `{"status":"already_installed","version":"latest","destination":"...","binary":".../chrome","platform_supported":true}`
- Dry run: `{"status":"dry_run","version":"v0.2.1","destination":"...","binary":".../chrome","already_installed":false,"platform_supported":true,"tarball_url":"...","sha256_url":"..."}`
- Error (exit 1): `{"status":"error","error":"<reason>"}`

### `test-proxy <target> --json`
```json
{
  "ok": true,
  "scheme": "socks5",
  "connect_ms": 12.4,
  "latency_ms": 48.1,
  "target": "example.com:443",
  "detail": "SOCKS5 handshake + auth + CONNECT succeeded",
  "proxy_masked": "socks5://user:***@proxy.example:1080"
}
```

### WebUI HTTP API (`127.0.0.1:8760`, loopback only)
`GET /api/status` · `GET /api/presets` · `GET /api/profiles` · `POST /api/profiles` · `GET /api/profiles/<name>` · `PATCH /api/profiles/<name>` · `DELETE /api/profiles/<name>[?udd=1]` · `POST /api/profiles/<name>/launch` · `POST /api/profiles/<name>/stop` · `POST /api/profiles/<name>/selfcheck` · `POST /api/profiles/<name>/test-proxy` · `GET /api/profiles/<name>/args` · `POST /api/proxy/test`.

---

## 6. Verification Commands & Lensku Ecosystem Handoff

```bash
# Offline unit tests (Linux / macOS / Windows, zero external deps)
python3 -m unittest discover -s tests -v

# Pure-Python regression groups (no Chromium binary required)
python3 tools/fp-regress.py --only self_verify profile_integrity

# Full binary verification (zero external network; requires Chromium binary + uv sync)
uv run python3 examples/local-verify/run_demo.py
uv run python3 tools/fp-regress.py
uv run python3 tools/golden-snapshot.py
```

- Engine-level JS/WebIDL/network observability → `milesqi88/lensku-lab`
- Babel JS AST deobfuscation & equivalence verification → `milesqi88/lensku-ast`
- Offline Node.js browser environment replay → `milesqi88/lensku-runtime`
