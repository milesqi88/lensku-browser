# Changelog

All notable public releases of **Lensku Browser** are documented in this file.

## [0.1.0] — 2026-12-29 (Wave 1 Release)

Initial **Source Available** public release (`Lensku Personal Use License 1.0`, personal non-commercial use free; commercial/organizational licensing via `hi@milesqi.com`).

### Included in Wave 1
- **12 Pure-BSD Chromium `149.0.7827.200` Patches (`patches/`, 0 LGPL files):**
  - `0001-fake-hardware-concurrency.patch`: Per-profile `navigator.hardwareConcurrency` across main thread and Workers.
  - `0002-forward-fp-switches-to-renderer.patch`: Browser-to-renderer `--fp-*` switch forwarding infrastructure.
  - `0003-canvas-fingerprint-noise.patch`, `0010-getimagedata-noise.patch`, `0017-canvas-toblob-noise.patch`: Position-dependent sparse `±1` Canvas noise consistent pixel-for-pixel across `toDataURL`, `getImageData`, and `toBlob`, resisting `pixel >> 1` / `& 0xFE` stripping.
  - `0004-webgl-renderer-vendor.patch`, `0011-webgl-readpixels-noise.patch`: WebGL `UNMASKED_VENDOR/RENDERER` spoofing and position-dependent RGBA8 `readPixels` noise.
  - `0005-audio-fingerprint-noise.patch`, `0012-analyser-frequency-noise.patch`: Seeded idempotent `AudioBuffer` (`getChannelData` ≡ `copyFromChannel`) and `AnalyserNode` frequency-domain noise.
  - `0006-os-identity-spoof.patch`: Single-source browser-process OS/UA/UA-CH spoofing (`Sec-CH-UA*` HTTP headers, JS `navigator.userAgentData`, and `navigator.platform`).
  - `0007-webrtc-force-policy.patch`: Source-level fail-closed WebRTC IP handling policy enforcement.
  - `0008-headless-outerwindow-size.patch`: Headless `window.outerWidth` / `outerHeight` non-zero fallback to top-level inner dimensions.
- **Profile Manager & Core Model (`lensku_browser.py`, `src/`):**
  - Zero-dependency stdlib `src/device_profiles.py` with 6 consistent Windows/macOS presets and automatic `--disable-field-trial-config`.
  - Lease-enforced `src/profile_store.py` (`O_EXCL` atomic single-instance leases, `0700`/`0600` permissions, immutable identity fields on `update()`, proxy credential guard & masking).
  - Full CLI lifecycle: `presets`, `create`, `list`, `show`, `update`, `launch`, `ps`, `selfcheck`, `stop`, `delete`.
  - Fingerprint version contract (`src/fingerprint_version.py`) and CDP internal consistency self-check (`src/self_verify.py`).
- **Build Scaffold (`scripts/`):**
  - `pull-chromium.sh`, `apply-patches.sh`, and `build.sh` with Wave 1 compliance defaults (`is_chrome_branded=false`, `proprietary_codecs=false`, `ffmpeg_branding="Chromium"`, `enable_widevine=false`).
- **Self-Contained Local Verification (`examples/local-verify/`, `tools/`):**
  - 3-minute zero-external-network verification demo (`examples/local-verify/run_demo.py` + `probe.html`).
  - Wave 1 regression suite (`tools/fp-regress.py`), golden snapshot guardian (`tools/golden-snapshot.py` + `golden-fingerprint.json`), and local HTTPS + TLS JA3/JA4 detection lab (`tools/lab-server.py` + `detection-lab.html`).
- **Legal, Docs & CI:**
  - `LICENSE`, `THIRD_PARTY_NOTICES.md`, `SECURITY.md`, bilingual `README.md` / `README.zh-CN.md`, GitHub Issue templates, and GitHub Actions CI.

### Deferred to Wave 2 / Wave 3
- Wave 2: Screen/media-query spoofing (with LGPL `mouse_event.cc` cleanly split), font guard & OFL-first font script, Geolocation, Speech catalog, WebGL capability matrix, `mediaDevices` passive synthesis, human-like CDP input, local WebUI, and MCP server.
- Wave 3: Multi-vendor WebGPU adapter spoofing and prebuilt binary release pipeline.
