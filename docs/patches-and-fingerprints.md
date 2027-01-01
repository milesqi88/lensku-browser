# Lensku Browser — 12 Patches, Fingerprint Surfaces & Verification Suite

> Canonical English reference for all 12 pure-BSD Chromium `149.0.7827.200` patches, 6 device presets, TLS/JA4 flags, and the zero-external-network verification suite.
> See also: [`patches-and-fingerprints.zh-CN.md`](patches-and-fingerprints.zh-CN.md) · [`architecture.md`](architecture.md) · [`cli-webui-and-mcp.md`](cli-webui-and-mcp.md) · [`ai-reference.md`](ai-reference.md).

---

## 1. Complete 12-Patch Matrix (Pure BSD-2 / BSD-3, 13 Upstream Files)

Wave 1 ships **12 minimal patches** touching **13 unique upstream Chromium/Blink files** with **0 LGPL files** (see [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)). Patch numbering preserves internal numbering (`0009`, `0013`–`0016` are reserved for future Wave 2/3 milestones).

Every patch follows the **zero-side-effect default**: when its corresponding `--fp-*` switch is omitted, Chromium executes upstream logic unchanged (except `0008`, which activates only when `RootWindowRect` is `0x0` in headless mode).

### 1.1 `patches/0001-fake-hardware-concurrency.patch`
- **Upstream file**: `third_party/blink/renderer/core/frame/navigator_concurrent_hardware.cc` (`BSD-3-Clause`)
- **Switch**: `--fp-hardware-concurrency=<positive_int>`
- **Surface**: `navigator.hardwareConcurrency` (main window + Web Workers)
- **Implementation**: Hooks `NavigatorConcurrentHardware::hardwareConcurrency()`—the shared base class inherited by both `Navigator` and `WorkerNavigator`. Parses `--fp-hardware-concurrency` via `base::StringToUint`; if `value > 0`, returns `value`, otherwise falls back to `base::SysInfo::NumberOfProcessors()`. Main thread and Workers automatically stay consistent without JS hooks.

### 1.2 `patches/0002-forward-fp-switches-to-renderer.patch`
- **Upstream file**: `content/browser/renderer_host/render_process_host_impl.cc` (`BSD-3-Clause`)
- **Switch**: Browser → Renderer IPC allowlist (10 switches)
- **Surface**: Renderer command-line propagation
- **Implementation**: Appends 10 `fp-*` switch names to `kSwitchNames[]` inside `RenderProcessHostImpl::PropagateBrowserCommandLineToRenderer()`:
  - `fp-hardware-concurrency`, `fp-seed`, `fp-webgl-renderer`, `fp-webgl-vendor`, `fp-platform`, `fp-ua-platform`, `fp-ua-platform-version`, `fp-ua-arch`, `fp-ua-bitness`, `fp-webrtc-policy`.

### 1.3 `patches/0003-canvas-fingerprint-noise.patch`
- **Upstream file**: `third_party/blink/renderer/platform/graphics/image_data_buffer.cc` (`BSD-3-Clause`)
- **Switch**: `--fp-seed=<string>`
- **Surface**: 2D Canvas `toDataURL()` and `ImageDataBuffer::EncodeImage()` (shared by `toBlob` via `0017`)
- **Implementation**:
  - Hashes `--fp-seed` with 64-bit FNV-1a (`offset=1469598103934665603ULL`, `prime=1099511628211ULL`, non-zero floor `1ULL`).
  - For each 32bpp pixel at canvas coordinate `(x, y)`, computes `h = SplitMix64(seed ^ (x * 0x9E3779B97F4A7C15ULL) ^ (y * 0xC2B2AE3D27D4EB4FULL))`.
  - If `(h & 0x1Fu) == 0u` (~1/32 ≈ 3.1% of pixels), shifts all three color channels (`bytes[off..off+2]`) by the **same sign** `(h & 0x20u) ? +1 : -1`, clamped to `[0, 255]`, leaving alpha (`bytes[off+3]`) untouched.
  - Operates on a copy (`MaybeFarbleCopy`) via `base::span<uint8_t>` without mutating the source backing store.
- **Why position-dependent & channel-independent**:
  - Defeats `hash(pixel >> 1)` and `pixel & 0xFE` stripping that breaks value-keyed LSB perturbation.
  - Channel independence prevents R/B channel mismatch between RGBA (`getImageData`) and x86 N32 BGRA (`ImageDataBuffer`).

### 1.4 `patches/0004-webgl-renderer-vendor.patch`
- **Upstream file**: `third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc` (`BSD-2-Clause`)
- **Switches**: `--fp-webgl-vendor=<string>`, `--fp-webgl-renderer=<string>`
- **Surface**: `WEBGL_debug_renderer_info` (`UNMASKED_VENDOR_WEBGL`, `UNMASKED_RENDERER_WEBGL`)
- **Implementation**: Inside `WebGLRenderingContextBase::getParameter()`, when `WEBGL_debug_renderer_info` is enabled, returns the UTF-8 switch string if non-empty; otherwise delegates to `ContextGL()->GetString(GL_VENDOR / GL_RENDERER)`.

### 1.5 `patches/0005-audio-fingerprint-noise.patch`
- **Upstream files**: `third_party/blink/renderer/modules/webaudio/audio_buffer.cc`, `audio_buffer.h` (`BSD-3-Clause`)
- **Switch**: `--fp-seed=<string>`
- **Surface**: `AudioBuffer.getChannelData()` and `AudioBuffer.copyFromChannel()` (time-domain audio fingerprinting)
- **Implementation**:
  - Derives an audio-only sub-domain seed by XORing the FNV-1a seed with `0x00A0D1051C0FFEEEULL`.
  - Hooks the JS-bound `getChannelData(channel_index, exception_state)` and `copyFromChannel(...)` (never the internal 1-argument `getChannelData(channel_index)` used by the audio rendering pipeline).
  - Applies an in-place **idempotent** perturbation (`fp_noise_applied_` boolean guard) across all channels: `sample *= (1.0 + unit * 1e-3)` where `unit ∈ [-1, 1)` comes from `SplitMix64Audio(seed ^ ((channel << 40) ^ (i * 0x9E3779B97F4A7C15ULL)))`. Zero samples remain zero; repeated `getChannelData` and `copyFromChannel` reads match bit-for-bit.

### 1.6 `patches/0006-os-identity-spoof.patch`
- **Upstream files**: `components/embedder_support/user_agent_utils.cc`, `third_party/blink/renderer/core/execution_context/navigator_base.cc` (`BSD-3-Clause`)
- **Switches**: `--fp-ua-platform`, `--fp-ua-platform-version`, `--fp-ua-arch`, `--fp-ua-bitness` (plus optional browser-only `--fp-ua-full-version` and optional renderer `--fp-platform`)
- **Surface**: HTTP `Sec-CH-UA*` headers, JS `navigator.userAgentData` (low + high entropy), Web Workers, and `navigator.platform`
- **Implementation**:
  - **Browser process (`user_agent_utils.cc`)**: When `--fp-ua-platform` is present, `GetUserAgentMetadata()` bypasses the `--user-agent` early return, injects `"Google Chrome"` into the non-branded brand list (keeping Chromium's deterministic GREASE generation), and fills `platform`, `platform_version`, `architecture`, `bitness`, `full_version` (validating major-version prefix match when `--fp-ua-full-version` is used), `model=""`, and `wow64=false`.
  - **Renderer (`navigator_base.cc`)**: `GetReducedNavigatorPlatform()` prefers explicit `--fp-platform`; otherwise maps `--fp-ua-platform` (`Windows` → `Win32`, `macOS`/`Mac OS X` → `MacIntel`, `Linux` → `Linux x86_64`, `Android` → `Linux armv81`).

### 1.7 `patches/0007-webrtc-force-policy.patch`
- **Upstream file**: `third_party/blink/renderer/modules/peerconnection/peer_connection_dependency_factory.cc` (`BSD-3-Clause`)
- **Switch**: `--fp-webrtc-policy=disable_non_proxied_udp | default_public_interface_only`
- **Surface**: WebRTC ICE `PortAllocator` IP handling policy
- **Implementation**: Directly overrides `webrtc_ip_handling_policy` inside `CreatePortAllocator()`. Only `"default_public_interface_only"` maps to `kDefaultPublicInterfaceOnly`; any other non-matching or empty switch value fails closed to `kDisableNonProxiedUdp`.

### 1.8 `patches/0008-headless-outerwindow-size.patch`
- **Upstream file**: `third_party/blink/renderer/core/frame/local_dom_window.cc` (`BSD-2-Clause`)
- **Switch**: Automatic (activates only when `RootWindowRect` dimension is `<= 0`)
- **Surface**: `window.outerWidth` and `window.outerHeight` in headless mode
- **Implementation**: When headless mode reports `0` from `ChromeClient::RootWindowRect()`, falls back to the top-level `LocalFrame`'s `innerWidth()` / `innerHeight()` (or current frame if cross-process OOPIF top frame is unreachable).

### 1.9 `patches/0010-getimagedata-noise.patch`
- **Upstream file**: `third_party/blink/renderer/modules/canvas/canvas2d/base_rendering_context_2d.cc` (`BSD-3-Clause`)
- **Switch**: `--fp-seed=<string>`
- **Surface**: `CanvasRenderingContext2D.getImageData()` (full canvas and sub-rectangles)
- **Implementation**: Mirrors `0003`'s exact FNV-1a + SplitMix64 + channel-independent `±1` algorithm inside `getImageDataInternal()`, passing `(image_data_rect.x(), image_data_rect.y())` as the absolute coordinate origin so sub-rectangle reads match full-canvas `toDataURL()` pixel-for-pixel.

### 1.10 `patches/0011-webgl-readpixels-noise.patch`
- **Upstream file**: `third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc` (`BSD-2-Clause`)
- **Switch**: `--fp-seed=<string>`
- **Surface**: `WebGLRenderingContext.readPixels()` / `WebGL2RenderingContext.readPixels()`
- **Implementation**: Inside `ReadPixelsHelper()`, filters strictly on `format == GL_RGBA && type == GL_UNSIGNED_BYTE` (avoiding float/half-float GPU compute buffers), applying the same sparse `±1` transform keyed by absolute framebuffer coordinates `(x + local_x, y + local_y)`. Note: WebGL framebuffer coordinates are bottom-origin, whereas 2D canvas coordinates are top-origin; overlapping WebGL sub-rect reads stay consistent with full WebGL reads.

### 1.11 `patches/0012-analyser-frequency-noise.patch`
- **Upstream file**: `third_party/blink/renderer/modules/webaudio/realtime_analyser.cc` (`BSD-2-Clause`)
- **Switch**: `--fp-seed=<string>`
- **Surface**: `AnalyserNode.getFloatFrequencyData()` and `getByteFrequencyData()`
- **Implementation**: Uses sub-domain XOR `0x00F7E9A1B3C5D701ULL` and perturbs linear bin magnitudes by `±1e-3` at readout time (before `LinearToDecibels`), preserving silence (`0.0` stays `0.0`), preventing smoothing-feedback drift, and keeping float and byte paths aligned.

### 1.12 `patches/0017-canvas-toblob-noise.patch`
- **Upstream file**: `third_party/blink/renderer/core/html/canvas/canvas_async_blob_creator.cc` (`BSD-3-Clause`)
- **Switch**: `--fp-seed=<string>`
- **Surface**: Main-thread `HTMLCanvasElement.toBlob()` (PNG / JPEG)
- **Implementation**: Forces `use_idle_encoding = false` inside `ScheduleAsyncBlobCreation()` whenever `--fp-seed` is set. Upstream's idle progressive path reads raw `peekPixels` and bypasses `ImageDataBuffer::EncodeImage`; disabling it routes `toBlob` through `EncodeImageOnEncoderThread` → `0003`'s `EncodeImage`, guaranteeing exact byte parity with `toDataURL()`.

---

## 2. Device Presets, Flags & Consistency Rules (`src/device_profiles.py`)

`src/device_profiles.py` is **100% Python stdlib** and aligns `CHROME_VERSION = "149.0.0.0"` (reduced UA format) with Chromium `149.0.7827.200`.

### 2.1 Built-In Presets (6)

| Preset ID | OS | `ua_platform` / `version` | Arch / Bitness | Cores | `webgl_vendor` | `webgl_renderer` |
|---|---|---|---|---|---|---|
| `win-nvidia-rtx3060` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `12` | `Google Inc. (NVIDIA)` | `ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-nvidia-rtx4070` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `16` | `Google Inc. (NVIDIA)` | `ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-intel-uhd630` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `8` | `Google Inc. (Intel)` | `ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-amd-rx6600` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `12` | `Google Inc. (AMD)` | `ANGLE (AMD, AMD Radeon RX 6600 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `mac-apple-m1` | `macos` | `macOS` / `15.6.1` | `arm` / `64` | `8` | `Google Inc. (Apple)` | `ANGLE (Apple, ANGLE Metal Renderer: Apple M1, Unspecified Version)` |
| `mac-apple-m2pro` | `macos` | `macOS` / `15.6.1` | `arm` / `64` | `10` | `Google Inc. (Apple)` | `ANGLE (Apple, ANGLE Metal Renderer: Apple M2 Pro, Unspecified Version)` |

### 2.2 Emitted Flags & Environment Variables
`DeviceProfile.to_chrome_args(user_data_dir, proxy_override=None)` emits:
- Identity & patch flags: `--user-data-dir`, `--user-agent`, `--fp-seed`, `--fp-hardware-concurrency`, `--fp-webgl-vendor`, `--fp-webgl-renderer`, `--fp-ua-platform`, `--fp-ua-platform-version`, `--fp-ua-arch`, `--fp-ua-bitness`, `--force-webrtc-ip-handling-policy`, `--fp-webrtc-policy`.
- Stability & release-shape flags:
  - `--disable-accelerated-2d-canvas` — forces software Skia 2D Canvas for restart determinism.
  - `--disable-field-trial-config` — **critical for non-official builds**: suppresses `fieldtrial_testing_config.json`, preventing extra experimental TLS extensions from distorting JA4 fingerprints and JS API surfaces.
  - `--accept-lang`, `--window-size` (clamped inside `screen_size`, defaulting to `width, height - 40`), `--force-device-scale-factor`, and optional `--proxy-server` (replaced with local loopback relay URL when credentials are present).
- Environment variables (`launch_env()`): sets `TZ`, `LANG`, `LC_ALL`, and `LANGUAGE` (so non-English desktop hosts like `LANGUAGE=zh_CN:zh` never bleed into Chromium's `Intl` default locale).
- Static consistency warnings (`geo_consistency_warnings()`): warns if a direct (no-proxy) profile overrides timezone away from `host_timezone()`, if a proxied profile omits `--timezone`, or if `fp_version` mismatches `FP_ALGO_VERSION` (`1`).

---

## 3. Zero-External-Network Verification Suite

Every verification tool runs exclusively against `127.0.0.1` with zero external network calls:

| Tool | Purpose | Dependencies | Key Checks |
|---|---|---|---|
| `examples/local-verify/run_demo.py` | 3-minute end-to-end demo (`demo_win` vs `demo_mac` + `demo_win` restart) | Stdlib (+ optional `pillow` for PNG decode parity) | **19 assertions**: OS/CPU/Canvas/Audio/WebGL isolation, restart determinism, HTTP `Sec-CH-UA*` ≡ JS `userAgentData` ≡ profile, Worker ≡ main thread, Canvas 3-path pixel parity (`0` mismatched pixels), Audio `getChannelData` ≡ `copyFromChannel`, `webdriver === false`, `outerWidth/Height > 0` |
| `tools/fp-regress.py` | Full Wave 1 regression suite (`--only <groups>`) | `websocket-client`, `pillow` (pure-Python groups need **zero** deps) | **10 groups (48 checks)**: `canvas`, `webgl`, `audio`, `audiobuffer`, `identity`, `uach`, `webrtc`, `version`, `self_verify`, `profile_integrity` — covering consistency, determinism, non-strippability (`pixel >> 1` & `& 0xFE`), and harmlessness |
| `tools/golden-snapshot.py` | Fingerprint algorithm version contract (`src/fingerprint_version.py`, `FP_ALGO_VERSION = 1`) | Chromium binary | Compares 3 fixed-seed profiles (`win-nvidia-rtx3060`, `win-amd-rx6600`, `mac-apple-m1`) across 8 surfaces against `tools/golden-fingerprint.json`; fails if hashes drift without bumping `FP_ALGO_VERSION` |
| `tools/lab-server.py` + `tools/detection-lab.html` | Interactive full-stack HTTPS/HTTP detection lab + live `/dashboard` | Stdlib (+ `openssl` for HTTPS; `--http` fallback needs zero deps) | Uses `socket.MSG_PEEK` on raw TLS `ClientHello` before `ssl.SSLContext.wrap_socket` to compute real **JA3**, **JA4**, `ja4_r`, `ja4_ro`, ALPN, GREASE without MITM; runs 88 JS checks in-browser |
| `src/self_verify.py` | Live CDP internal consistency self-check (used by `lensku_browser.py selfcheck`, WebUI, and MCP `verify_identity`) | `websocket-client` | Verifies `navigator.platform`, UA-CH (in secure contexts), WebGL vendor/renderer, `hardwareConcurrency`, repeated Canvas stability, `outerWidth/Height > 0`, `webdriver === false`, and `fp_version` |
| `tests/` | Cross-platform offline unit & loopback integration tests (`python3 -m unittest discover -s tests -v`) | Stdlib only | Covers `installer.py`, `proxy_relay.py`, `profile_store.py`, `webui.py`, `mcp_server.py`, and `human_input.py` on both Linux and Windows CI |

---

## 4. Wave 1 Public Boundaries & Uncovered Surfaces (Roadmap)

To keep expectations transparent, Wave 1 (`v0.1.0` / `v0.2.x`) covers the 12 core pure-BSD patches above and **does not yet include**:
- Screen geometry & CSS media-query spoofing (`screen.*`, `device-width`, `color` depth, mouse event screen coordinates)
- Font enumeration guards & OS-specific font packs
- Geolocation spoofing & `SpeechSynthesis` voice catalogs
- WebGL numeric limit / extension capability matrix clamping
- `navigator.mediaDevices.enumerateDevices()` passive synthesis
- WebGPU adapter spoofing
- Native Windows / macOS prebuilt Chromium binaries (CLI/WebUI/MCP/proxy relay run natively on all OSes; prebuilt binaries currently target Linux x64 / WSL2 / Docker)
