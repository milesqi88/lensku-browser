# Lensku Browser (Wave 1)

**Source-Available Chromium 149 Anti-Detection Patch Set, Profile Manager & Local Verification Suite**

[简体中文](README.zh-CN.md) · [Homepage](https://lensku.com/browser/) · [License Policy](https://lensku.com/license/) · Commercial & Organizational Inquiries: `hi@milesqi.com`

> **Source Available — Not OSI Open Source**  
> Lensku Browser's original scripts, Python Profile Manager, verification tooling, and documentation are licensed under the **Lensku Personal Use License 1.0** ([LICENSE](LICENSE)): free for personal, non-commercial use; organizational use, commercial use, and standalone redistribution require a separate written license (`hi@milesqi.com`).  
> All Chromium/Blink patches under `patches/` remain governed strictly by their respective upstream open-source licenses (**BSD-2-Clause** / **BSD-3-Clause**; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).  
> Lensku Browser is an independent project and is **not** affiliated with, endorsed by, or sponsored by Google LLC or Google Chrome.

---

## Overview

Lensku Browser provides source-level Chromium patches (`patches/`) paired with a zero-dependency Python device profile model (`src/device_profiles.py`) and lease-enforced Profile Manager (`lensku_browser.py` / `src/profile_store.py`).

Rather than shipping a 47 GB Chromium fork, this repository version-controls **only** the minimal patch set, build scripts, profile manager, and self-contained local verification tools against a pinned upstream release:

- **Pinned Upstream Chromium:** `149.0.7827.200` (Linux Stable / x64)
- **Target Platform (Wave 1):** Linux x64 (self-build from Chromium source; prebuilt binaries are not included in Wave 1)
- **Current Release Stage:** **Wave 1** (12 pure BSD patches, 0 LGPL patches, zero external network dependency for verification)

---

## Wave 1 Scope (Included in This Release)

### 1. Kernel Patches (`patches/` — 12 Pure BSD-2 / BSD-3 Patches)

| Patch | Surface | Behavior |
|---|---|---|
| `0001-fake-hardware-concurrency.patch` | `navigator.hardwareConcurrency` | Per-profile `--fp-hardware-concurrency=N`, consistent across main thread and Workers |
| `0002-forward-fp-switches-to-renderer.patch` | Renderer IPC | Forwards `--fp-*` switches from browser process to Blink renderers |
| `0003-canvas-fingerprint-noise.patch` | Canvas `toDataURL` / `EncodeImage` | Position-dependent sparse `±1` seed noise (channel-independent, resists `pixel >> 1` stripping) |
| `0004-webgl-renderer-vendor.patch` | WebGL `UNMASKED_VENDOR/RENDERER` | Spoofs GPU vendor & renderer strings via `--fp-webgl-vendor` / `--fp-webgl-renderer` |
| `0005-audio-fingerprint-noise.patch` | `AudioBuffer` | Seed-derived idempotent perturbation consistent across `getChannelData` and `copyFromChannel` |
| `0006-os-identity-spoof.patch` | OS / UA / UA-CH | Single-source browser-process UA Client Hints (`Sec-CH-UA*` HTTP headers + JS `navigator.userAgentData` + `navigator.platform`) |
| `0007-webrtc-force-policy.patch` | WebRTC ICE | Source-level fail-closed enforcement of `--fp-webrtc-policy` (blocks non-proxied UDP leaks) |
| `0008-headless-outerwindow-size.patch` | Headless Window Geometry | Prevents `window.outerWidth / outerHeight === 0` in headless mode (falls back to top-level inner size) |
| `0010-getimagedata-noise.patch` | Canvas `getImageData` | Absolute-coordinate noise matching `toDataURL` pixel-for-pixel (including sub-rectangles) |
| `0011-webgl-readpixels-noise.patch` | WebGL `readPixels` | Position-dependent sparse `±1` RGBA8 readback noise aligned to framebuffer coordinates |
| `0012-analyser-frequency-noise.patch` | `AnalyserNode` | Consistent frequency-domain perturbation across `getFloatFrequencyData` and `getByteFrequencyData` |
| `0017-canvas-toblob-noise.patch` | Canvas `toBlob` | Routes main-thread `toBlob` through the seeded encoding path so `toBlob` == `toDataURL` == `getImageData` |

### 2. Profile Manager & Verification Tooling

- **`lensku_browser.py`** & **`src/profile_store.py`**: Isolated multi-profile CLI (`presets`, `create`, `list`, `show`, `launch`, `ps`, `selfcheck`, `stop`, `delete`), atomic `O_EXCL` single-instance leases, `0700/0600` storage permissions, immutable identity fields on `update()`, and strict proxy validation (rejects `user:pass@` embedded credentials that Chromium silently ignores).
- **`src/device_profiles.py`**: Pure Python stdlib device presets (`win-nvidia-rtx3060`, `win-nvidia-rtx4070`, `win-intel-uhd630`, `win-amd-rx6600`, `mac-apple-m1`, `mac-apple-m2pro`). Automatically adds `--disable-field-trial-config` so non-official builds match release TLS (JA4) and JS API surfaces.
- **`src/fingerprint_version.py`** & **`tools/golden-snapshot.py`**: Machine-checkable fingerprint algorithm version contract.
- **`src/self_verify.py`**: CDP-based internal consistency self-check for running instances.
- **`examples/local-verify/`**: 3-minute zero-external-network synthetic HTML verification demo comparing two isolated profiles.
- **`tools/fp-regress.py`**, **`tools/lab-server.py`**, **`tools/detection-lab.html`**: Local regression suite and HTTPS + TLS JA3/JA4 inspection lab.

---

## Phased Public Roadmap (Not Yet Included in Wave 1)

| Wave | Planned Additions | Status |
|---|---|---|
| **Wave 1** | 12 pure BSD patches + Profile Manager + build scripts + 3-minute local verification demo (source-only) | **Published** |
| **Wave 2** | Screen geometry & media query spoofing (with LGPL `mouse_event.cc` cleanly split), font enumeration guard & OFL-first font script, Geolocation & Speech catalog, WebGL capability matrix (D3D11/Metal), `mediaDevices` passive synthesis, human-like CDP input driver, local WebUI & MCP server | Planned |
| **Wave 3** | Full WebGPU adapter spoofing across Windows D3D12 / Apple Silicon / Intel Mac + prebuilt binary release pipeline (no release date or binary commitment in Wave 1) | Planned |

---

## Quick Start

### 1. Fetch Chromium `149.0.7827.200`, Apply Patches & Build

```bash
# 1. Fetch & pin Chromium 149.0.7827.200 (~47 GB disk space; optional PROXY=http://...)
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

`src/device_profiles.py` requires **no** third-party packages. To run the regression suite or `selfcheck`:

```bash
uv sync
```

### 3. Run the 3-Minute Local Verification Demo (Zero External Network)

```bash
export LENSKU_BROWSER_BIN=~/chromium/src/out/Default/chrome

# Headless verification (CPU, OS/UA-CH HTTP+JS, Worker, Canvas 3-path, Audio, restart determinism)
uv run python3 examples/local-verify/run_demo.py

# Headed verification (also exercises hardware WebGL vendor/renderer & readPixels)
uv run python3 examples/local-verify/run_demo.py --headed
```

### 4. Manage Isolated Profiles

```bash
python3 lensku_browser.py presets
python3 lensku_browser.py create acc01 --preset win-nvidia-rtx3060 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py show acc01
python3 lensku_browser.py launch acc01 --debug-port 9222
uv run python3 lensku_browser.py selfcheck --name acc01 --debug-port 9222
python3 lensku_browser.py stop acc01
```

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

## License & Commercial Inquiries

- **License:** [Lensku Personal Use License 1.0](LICENSE) (**Source Available**, not OSI Open Source).
- **Upstream & Third-Party Notices:** [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Commercial / Organizational / Redistribution Licensing:** Contact `hi@milesqi.com` or visit [https://lensku.com/license/](https://lensku.com/license/).

---

## Development Note

Architecture, patch design, and release decisions are human-directed, developed with AI-assisted engineering workflows and validated through real Chromium builds and automated regression tests.
