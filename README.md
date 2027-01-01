<p align="center">
  <a href="https://lensku.com/browser/">
    <img src="https://raw.githubusercontent.com/milesqi88/lensku/main/brand/banners/social-preview-browser-1280x640.png" alt="Lensku Browser" width="100%" />
  </a>
</p>

# Lensku Browser

**Open-Source (Apache-2.0) Chromium 149 Anti-Detection Patch Set, Cross-Platform Profile Manager, Local WebUI & Verification Suite**

[![CI](https://github.com/milesqi88/lensku-browser/actions/workflows/ci.yml/badge.svg)](https://github.com/milesqi88/lensku-browser/actions/workflows/ci.yml)

[简体中文](README.zh-CN.md) · [Docs](docs/README.md) · [AI `.txt`](https://lensku.com/llms/browser.txt) · [Homepage](https://lensku.com/browser/) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [License](LICENSE) · Contact: `hi@milesqi.com`

> **Open Source — Apache License 2.0**  
> Lensku Browser's original scripts, Python Profile Manager, WebUI, MCP server, verification tooling, and documentation are licensed under the **Apache License 2.0** ([LICENSE](LICENSE) · [NOTICE](NOTICE)) — free for personal and commercial use, modification, and distribution. The `Lensku` name and logo remain trademarks of Miles Qi / Lensku (Apache-2.0 Section 6).  
> All Chromium/Blink patches under `patches/` remain governed strictly by their respective upstream open-source licenses (**BSD-2-Clause** / **BSD-3-Clause**; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).  
> Lensku Browser is an independent project and is **not** affiliated with, endorsed by, or sponsored by Google LLC or Google Chrome.

---

## Start with Your AI Agent (Recommended — 1-Click Copy)

The fastest way to use **Lensku Browser** is through your AI coding agent (**Claude Code, Codex, Cursor, or Antigravity**). Click the **Copy** icon in the top-right corner of the box below and paste it directly into your agent — it starts from `git clone` and handles setup end to end:

```text
Clone https://github.com/milesqi88/lensku-browser.git into ./lensku-browser and read its AGENTS.md and skills/lensku-browser/SKILL.md.
Then:
1. Run `python3 lensku_browser.py doctor --json`.
2. If I am on Linux x64 / WSL2 and `binary_exists` is false, run `python3 lensku_browser.py install --json` to download and SHA-256 verify the prebuilt Chromium 149 binary.
3. Create an isolated profile (`demo-win`, preset `win-nvidia-rtx3060`) and help me either launch the local WebUI (`python3 lensku_browser.py webui --open`) or wire up the 13-tool MCP server (`tools/mcp-server.py`).
Report the setup status and wait for my next browser task.
```

> Built-in agent files: [`AGENTS.md`](AGENTS.md) · [`llms.txt`](llms.txt) · [`docs/ai-reference.md`](docs/ai-reference.md) ([online `.txt`](https://lensku.com/llms/browser.txt)) · [`skills/lensku-browser/SKILL.md`](skills/lensku-browser/SKILL.md) · Deep docs: [`docs/README.md`](docs/README.md) · 13-tool stdio MCP: [`examples/mcp/README.md`](examples/mcp/README.md)

<p align="center">
  <img src="https://raw.githubusercontent.com/milesqi88/lensku/main/brand/screenshots/browser-webui.png" alt="Lensku Browser Local Profile Manager WebUI" width="96%" />
</p>

<details>
<summary><strong>Manual Quick Start (CLI / Docker / MCP Config)</strong></summary>

```bash
git clone https://github.com/milesqi88/lensku-browser.git
cd lensku-browser

# Linux x64 / WSL2: download, SHA-256 verify & install prebuilt Chromium 149
python3 lensku_browser.py install

# Launch local Profile Manager WebUI (127.0.0.1:8760 — Linux / macOS / Windows)
python3 lensku_browser.py webui --open
```

- **Docker / macOS / Windows (Zero Local Build):** `docker compose up --build`
- **MCP Client Config (`mcpServers`):**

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

</details>

---

## Overview

Lensku Browser provides source-level Chromium patches (`patches/`) paired with a zero-dependency Python device profile model (`src/device_profiles.py`) and lease-enforced Profile Manager (`lensku_browser.py` / `src/profile_store.py`).

Why source-level patches instead of JS injection or an opaque fork:
- **Single-source consistency:** HTTP `Sec-CH-UA*` headers, JS `navigator.userAgentData`, `navigator.platform`, Web Workers, Canvas (`toDataURL` ≡ `getImageData` ≡ `toBlob`), WebGL, Audio, and WebRTC ICE are enforced inside Chromium/Blink — no JS prototype monkey-patching.
- **Small & auditable:** Rather than shipping a 47 GB Chromium fork, this repository version-controls **only** 12 minimal pure-BSD patches, build scripts, profile tooling, and zero-external-network verification against a pinned release.
- **Deterministic & self-verifying:** Per-profile seeds survive browser restarts, and `tools/fp-regress.py` + `tools/golden-snapshot.py` catch cross-path drift automatically.

Key release facts:
- **Pinned Upstream Chromium:** `149.0.7827.200` (12 pure-BSD kernel patches, 0 LGPL patches)
- **Profile Manager, WebUI & Proxy Relay:** Cross-platform (**Linux / macOS / Windows**, pure Python stdlib, Python >= 3.11)
- **Browser Build / Runtime Target:** Linux x64 (self-build via `scripts/build.sh`, runtime tarball via `scripts/package-release.sh`, or Docker / WSL2 via `docker compose up`)
- **Current Version:** **`v0.2.1`** (User Channel + MCP Server Release on Wave 1 pure-BSD kernel base)

```mermaid
flowchart LR
  UI["CLI / Local WebUI<br/>lensku_browser.py · webui · doctor"] --> PS["Cross-Platform Profile Store<br/>Leases + Local Auth Proxy Relay"]
  PS --> BP["Chromium 149 Browser Process<br/>0002 IPC Forward · 0006 UA-CH"]
  BP --> BL["Blink Renderer & Workers<br/>0001 CPU · 0003/0010/0017 Canvas<br/>0004/0011 WebGL · 0005/0012 Audio<br/>0007 WebRTC · 0008 Headless"]
  BL --> VER["Verification & Automation<br/>local-verify · fp-regress · lab-server<br/>Playwright · Puppeteer · CDP"]
```

---

## Wave 1 Scope (Included in This Release)

### 1. Kernel Patches (`patches/` — 12 Pure BSD-2 / BSD-3 Patches)

> Patch numbers preserve internal numbering (`0009`, `0013`–`0016` are reserved for Wave 2/3 roadmap patches). Wave 1 includes all 12 pure-BSD patches listed below.

| Patch | Surface | Behavior |
|---|---|---|
| [`0001-fake-hardware-concurrency.patch`](patches/0001-fake-hardware-concurrency.patch) | `navigator.hardwareConcurrency` | Per-profile `--fp-hardware-concurrency=N`, consistent across main thread and Workers |
| [`0002-forward-fp-switches-to-renderer.patch`](patches/0002-forward-fp-switches-to-renderer.patch) | Renderer IPC | Forwards `--fp-*` switches from browser process to Blink renderers |
| [`0003-canvas-fingerprint-noise.patch`](patches/0003-canvas-fingerprint-noise.patch) | Canvas `toDataURL` / `EncodeImage` | Position-dependent sparse `±1` seed noise (channel-independent, resists `pixel >> 1` stripping) |
| [`0004-webgl-renderer-vendor.patch`](patches/0004-webgl-renderer-vendor.patch) | WebGL `UNMASKED_VENDOR/RENDERER` | Spoofs GPU vendor & renderer strings via `--fp-webgl-vendor` / `--fp-webgl-renderer` |
| [`0005-audio-fingerprint-noise.patch`](patches/0005-audio-fingerprint-noise.patch) | `AudioBuffer` | Seed-derived idempotent perturbation consistent across `getChannelData` and `copyFromChannel` |
| [`0006-os-identity-spoof.patch`](patches/0006-os-identity-spoof.patch) | OS / UA / UA-CH | Single-source browser-process UA Client Hints (`Sec-CH-UA*` HTTP headers + JS `navigator.userAgentData` + `navigator.platform`) |
| [`0007-webrtc-force-policy.patch`](patches/0007-webrtc-force-policy.patch) | WebRTC ICE | Source-level fail-closed enforcement of `--fp-webrtc-policy` (blocks non-proxied UDP leaks) |
| [`0008-headless-outerwindow-size.patch`](patches/0008-headless-outerwindow-size.patch) | Headless Window Geometry | Prevents `window.outerWidth / outerHeight === 0` in headless mode (falls back to top-level inner size) |
| [`0010-getimagedata-noise.patch`](patches/0010-getimagedata-noise.patch) | Canvas `getImageData` | Absolute-coordinate noise matching `toDataURL` pixel-for-pixel (including sub-rectangles) |
| [`0011-webgl-readpixels-noise.patch`](patches/0011-webgl-readpixels-noise.patch) | WebGL `readPixels` | Position-dependent sparse `±1` RGBA8 readback noise aligned to framebuffer coordinates |
| [`0012-analyser-frequency-noise.patch`](patches/0012-analyser-frequency-noise.patch) | `AnalyserNode` | Consistent frequency-domain perturbation across `getFloatFrequencyData` and `getByteFrequencyData` |
| [`0017-canvas-toblob-noise.patch`](patches/0017-canvas-toblob-noise.patch) | Canvas `toBlob` | Routes main-thread `toBlob` through the seeded encoding path so `toBlob` == `toDataURL` == `getImageData` |

### 2. Cross-Platform Profile Manager, WebUI, Proxy Relay & Verification Tooling

- **`lensku_browser.py`** & **`src/profile_store.py`**: Cross-platform multi-profile CLI (`doctor`, `webui`, `presets`, `create`, `list`, `show`, `update`, `launch`, `ps`, `selfcheck`, `stop`, `delete`), atomic `O_EXCL` single-instance leases, immutable identity fields on `update()`, automatic binary discovery, and default proxy credential redaction.
- **`src/webui.py`** & **`src/webui.html`** (`lensku-browser webui --open` or `python3 tools/webui.py`): Zero-dependency local Profile Manager WebUI bound strictly to `127.0.0.1` with Host/Origin/Sec-Fetch-Site protection, inline profile editing, one-click launch/stop, and inline CDP self-check.
- **`src/proxy_relay.py`**: Built-in pure-stdlib `asyncio` loopback relay for authenticated upstream proxies (`http://user:pass@host:port`, `https://...`, `socks5://user:pass@host:port`, `socks5h://...`). Credentials are passed over stdin only (never CLI args) and relays stop automatically with the profile lease.
- **`src/device_profiles.py`**: Pure Python stdlib device presets (`win-nvidia-rtx3060`, `win-nvidia-rtx4070`, `win-intel-uhd630`, `win-amd-rx6600`, `mac-apple-m1`, `mac-apple-m2pro`). Automatically adds `--disable-field-trial-config` so non-official builds match release TLS (JA4) and JS API surfaces.
- **`src/mcp_server.py`** & **`src/human_input.py`** (`lensku-browser mcp` or `python3 tools/mcp-server.py`): Zero-MCP-SDK stdio JSON-RPC 2.0 MCP server with 13 tools for AI agents (profile lifecycle, proxy probe, identity self-check, and per-seed human-like CDP click/type/IME/scroll). See [`examples/mcp/README.md`](examples/mcp/README.md).
- **`examples/automation/`**: Minimal CDP, Playwright (`connect_over_cdp`), and Puppeteer (`puppeteer.connect`) integration templates. Also available as 1-click copyable snippets inside the WebUI.
- **`scripts/start-webui.bat`** & **`scripts/start-lab.bat`**: Windows double-click launchers for the local WebUI and Detection Lab.
- **`examples/local-verify/`**, **`tools/fp-regress.py`**, **`tools/golden-snapshot.py`**, **`tools/lab-server.py`**: Zero-external-network verification suite and local HTTPS/HTTP TLS JA3/JA4 + JS detection lab.
- **`scripts/package-release.sh`**, **`Dockerfile`**, **`docker-compose.yml`**: Compliance-checked Linux runtime tarball packager and Docker/WSL2 setup.

---

## Phased Public Roadmap

| Stage | Scope | Status |
|---|---|---|
| **Wave 1 (`v0.1.0`)** | 12 pure BSD patches + Linux Profile Manager + build scripts + 3-minute local verification demo | **Published** |
| **User Channel (`v0.2.x`)** | Cross-platform CLI (Linux/macOS/Windows) + Local WebUI (with proxy test & code snippets) + Built-in Auth Proxy Relay + `doctor` / `test-proxy` + MCP Server & human-like CDP input + Playwright/Puppeteer/CDP examples + Windows launchers + Linux packager & Docker/WSL2 setup | **Published** |
| **Wave 2** | Screen geometry & media query spoofing (with LGPL `mouse_event.cc` cleanly split), font enumeration guard & OFL-first font script, Geolocation & Speech catalog, WebGL capability matrix (D3D11/Metal), `mediaDevices` passive synthesis | Planned |
| **Wave 3** | Full WebGPU adapter spoofing across Windows D3D12 / Apple Silicon / Intel Mac + native Windows portable binary pipeline | Planned |

---

## Try in 1 Minute (Any OS — Linux, macOS, or Windows, No Chromium Build Required)

Before fetching 47 GB of Chromium source, you can immediately run environment diagnostics, manage profiles in the local WebUI, test the built-in proxy relay, and explore the detection lab on **Windows, macOS, or Linux**:

```bash
# 1. Check local environment, binary discovery & optional deps
python3 lensku_browser.py doctor

# 2. Launch the local Profile Manager WebUI (127.0.0.1:8760, zero third-party deps)
python3 lensku_browser.py webui --open

# 3. Run pure-Python profile & self-verify unit assertions (zero external deps)
python3 tools/fp-regress.py --only self_verify profile_integrity

# 4. Launch the local TLS JA3/JA4 + JS fingerprint detection lab
python3 tools/lab-server.py          # HTTPS + TLS JA3/JA4 (auto-detects openssl / Git for Windows)
python3 tools/lab-server.py --http   # Plain HTTP fallback for JS checks when openssl is unavailable
```

### Prebuilt Linux x64 Binary (Zero Compile — Linux / WSL2 / Docker)

Run `python3 lensku_browser.py install` for one-command download + SHA-256 verification + extraction, or install manually from [GitHub Releases](https://github.com/milesqi88/lensku-browser/releases/latest) (197 MB, free codecs, dynamic LGPL `libffmpeg.so`, `enable_widevine=false`, `is_chrome_branded=false`):

```bash
curl -LO https://github.com/milesqi88/lensku-browser/releases/download/v0.2.1/lensku-browser-linux-x64.tar.gz
curl -LO https://github.com/milesqi88/lensku-browser/releases/download/v0.2.1/lensku-browser-linux-x64.tar.gz.sha256
sha256sum -c lensku-browser-linux-x64.tar.gz.sha256
mkdir -p ~/.lensku-browser/bin
tar -xzf lensku-browser-linux-x64.tar.gz --strip-components=1 -C ~/.lensku-browser/bin

# Auto-detected immediately by CLI and WebUI — no LENSKU_BROWSER_BIN needed:
python3 lensku_browser.py doctor
python3 lensku_browser.py webui --open
```

### Docker / WSL2 Quick Start

```bash
# Runs the Profile Manager WebUI + Linux Chromium runtime environment on 127.0.0.1:8760
# (Optionally pass --build-arg APT_MIRROR=mirrors.ustc.edu.cn for faster Debian mirror builds)
docker compose up --build
```

To package a clean Linux x64 runtime tarball from a local build (verifies `proprietary_codecs=false`, `enable_widevine=false`, `is_chrome_branded=false`):

```bash
bash scripts/package-release.sh ~/chromium/src/out/Default dist/lensku-browser-linux-x64.tar.gz
```

---

## Quick Start (Full Linux x64 Source Build)

### Prerequisites

- **OS:** Ubuntu 22.04 / 24.04 x64 (or Debian-based Linux x64 / WSL2; `install-build-deps.sh` targets Debian/Ubuntu)
- **Disk:** **80–100 GB** free space (~47 GB shallow Chromium source + `out/Default` build artifacts)
- **Memory:** **32 GB RAM** recommended (16 GB requires sufficient swap to avoid linker OOM)
- **Tools:** `git`, `python3` (>= 3.11), `curl`, `sudo` (first-time Chromium build deps), `openssl` (optional, for `tools/lab-server.py`)

### 1. Fetch Chromium `149.0.7827.200`, Apply Patches & Build

```bash
# 1. Fetch & pin Chromium 149.0.7827.200 (optional PROXY=http://...)
bash scripts/pull-chromium.sh

# 2. Apply the 12 Wave 1 pure BSD patches
bash scripts/apply-patches.sh ~/chromium/src

# 3. Build (defaults to royalty-free codecs & enable_widevine=false)
bash scripts/build.sh ~/chromium/src
```

> **Build Notes:**
> - `scripts/build.sh` defaults to `proprietary_codecs=false`, `ffmpeg_branding="Chromium"`, and `enable_widevine=false`. If you opt in locally via `ENABLE_PROPRIETARY_CODECS=1`, you are solely responsible for any H.264/AAC patent licensing obligations. Widevine CDM is never bundled or redistributed.
> - Always launch non-official builds with `--disable-field-trial-config` (automatically included by `DeviceProfile.to_chrome_args()`). Without it, Chromium loads `fieldtrial_testing_config.json`, altering TLS extensions (JA4) and JS APIs.

### 2. Install Optional Python Tooling Dependencies

`src/device_profiles.py` requires **no** third-party packages. To run the full CDP regression suite or `selfcheck`, install with either `uv` or standard `venv` + `pip`:

```bash
# Option A: uv
uv sync

# Option B: standard Python venv + pip (also installs the `lensku-browser` CLI entry point)
python3 -m venv .venv
.venv/bin/pip install -e .
```

### 3. Run the 3-Minute Local Verification Demo (Zero External Network)

```bash
export LENSKU_BROWSER_BIN=~/chromium/src/out/Default/chrome

# Headless verification (CPU, OS/UA-CH HTTP+JS, Worker, Canvas 3-path, Audio, restart determinism)
uv run python3 examples/local-verify/run_demo.py

# Headed verification (also exercises hardware WebGL vendor/renderer & readPixels)
uv run python3 examples/local-verify/run_demo.py --headed
```

<details>
<summary>Sample real verification output (Chromium 149.0.7827.200, Linux x64 — 19/19 demo + 48/48 regression)</summary>

```text
=== 1. Isolation (demo_win vs demo_mac) ===
  [PASS] OS platform isolated — win=Win32 mac=MacIntel
  [PASS] CPU hardwareConcurrency isolated — win=12 mac=8
  [PASS] Canvas fingerprint isolated across seeds — win=82ab0d946dbb mac=ef9fcd12498b
  [PASS] Audio time & frequency fingerprints isolated across seeds — time 02ce8590a8 vs df2ad3eac9
  [PASS] WebGL renderer isolated and matches presets — win=Google Inc. (NVIDIA) / mac=Google Inc. (Apple)
  [PASS] WebGL readPixels fingerprint isolated across seeds — win=0738a90f2987 mac=378222bf2655

=== 2. Restart Determinism (demo_win run #1 vs run #2) ===
  [PASS] Canvas fingerprint stable across browser restart — 82ab0d946dbb == 82ab0d946dbb
  [PASS] Audio time & frequency fingerprints stable across restart — 02ce8590a823 == 02ce8590a823
  [PASS] WebGL readPixels fingerprint stable across restart — 0738a90f2987 == 0738a90f2987

=== 3. Internal Consistency (HTTP / JS / Worker / Canvas / Audio) ===
  [PASS] demo_win: HTTP Sec-CH-UA headers == JS userAgentData == profile — platform='Windows' arch='x86' bitness='64'
  [PASS] demo_win: Worker matches main thread (cores + platform) — worker={'hc': 12, 'platform': 'Win32'}
  [PASS] demo_win: Canvas 3-path pixel parity — mismatched pixels=0 / 13200 (toDataURL==toBlob==getImageData)
  [PASS] demo_win: Audio getChannelData == copyFromChannel — 02ce8590a823
  [PASS] demo_win: webdriver=false and outerWidth/Height > 0 — webdriver=False outer=1920x1040
  ...
ALL PASSED: 19/19 local verification assertions passed.

# tools/fp-regress.py (10 groups: canvas, webgl, audio, audiobuffer, identity, uach, webrtc, version, self_verify, profile_integrity)
ALL PASSED (48 checks)
```

</details>

### 4. Manage Isolated Profiles (CLI or WebUI) & Attach Automation

```bash
# Visual local WebUI (http://127.0.0.1:8760/)
python3 lensku_browser.py webui --open

# Or manage via CLI (authenticated HTTP/SOCKS5 proxies are relayed locally automatically)
python3 lensku_browser.py presets
python3 lensku_browser.py create acc01 --preset win-nvidia-rtx3060 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py update acc01 --proxy socks5://user:pass@proxy.example:1080 --timezone Europe/London
python3 lensku_browser.py show acc01
python3 lensku_browser.py launch acc01 --debug-port 9222
uv run python3 lensku_browser.py selfcheck --name acc01 --debug-port 9222
python3 lensku_browser.py stop acc01
```

Launching with `--debug-port <port>` exposes standard Chrome DevTools Protocol (CDP) on `http://127.0.0.1:<port>`. See [`examples/automation/`](examples/automation/README.md) for minimal **Playwright**, **Puppeteer**, and raw **CDP** examples.

### 5. Run Full Wave 1 Regression & Golden Snapshot Guard

```bash
uv run python3 tools/fp-regress.py
uv run python3 tools/golden-snapshot.py
```

Environment variables:
- `LENSKU_BROWSER_BIN`: path to compiled `chrome` binary (default `~/chromium/src/out/Default/chrome`)
- `LENSKU_BROWSER_HOME`: profile/UDD/lease storage directory (default `~/.lensku-browser`)
- `LENSKU_BROWSER_DEBUG_PORT`: default CDP port for `selfcheck` (default `9222`)

---

## FAQ

- **Why are patch numbers non-contiguous (`0001`–`0008`, `0010`–`0012`, `0017`)?**  
  Wave 1 keeps our internal numbering so upcoming Wave 2/3 patches slot in cleanly without renumbering existing patches. Nothing is missing from Wave 1.
- **Why Linux x64 source-only in Wave 1?**  
  Wave 1 prioritizes transparent, reproducible, pure-BSD patches and local verification first. Cross-platform profiles and prebuilt binary pipelines are planned for Wave 2 / Wave 3.
- **How does `tools/lab-server.py` inspect TLS JA3/JA4 without a proxy or MITM?**  
  It peeks at the raw TLS `ClientHello` record via `socket.MSG_PEEK` before handing the socket to Python's `ssl.SSLContext`, computing JA3/JA4 directly from the real client handshake.

---

## License & Support

- **License:** [Apache License 2.0](LICENSE) ([NOTICE](NOTICE)) — OSI-approved Open Source.
- **Upstream & Third-Party Notices:** [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Commercial Support & Custom Builds:** Contact `hi@milesqi.com` or visit [https://lensku.com/license/](https://lensku.com/license/).

---

## Development Note

This project involves AI-assisted development. All changes are verified through real Chromium builds and automated tests.
