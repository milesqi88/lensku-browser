# Third-Party Notices & Upstream License Matrix

Lensku Browser (`https://lensku.com/browser/`) is distributed as **Source Available** under the **Lensku Personal Use License 1.0** (see `LICENSE`). That license applies **only** to original Lensku-authored scripts, Python modules, tooling, and documentation.

All upstream Chromium/Blink modifications in `patches/` and all third-party dependencies remain governed strictly by their respective original licenses as detailed below.

---

## 1. Upstream Chromium Base (Not Bundled in This Repository)

- **Component:** Chromium `149.0.7827.200` (Linux Stable)
- **Source:** `https://chromium.googlesource.com/chromium/src` (fetched by user via `scripts/pull-chromium.sh`)
- **License:** BSD-3-Clause (with third-party components in the Chromium tree governed by their respective licenses as enumerated in Chromium's `about:credits` / `CREDITS.html`).
- **Build Defaults in Wave 1 (`scripts/build.sh`):**
  - `is_chrome_branded = false`
  - `proprietary_codecs = false` (free/royalty-free codecs only by default)
  - `ffmpeg_branding = "Chromium"` (upstream Chromium FFmpeg is LGPL-2.1+; `is_component_build = true` links `libffmpeg.so` dynamically)
  - `enable_widevine = false` (Widevine CDM is **not** included and **must never** be redistributed)
  - `google_api_key`, `google_default_client_id`, `google_default_client_secret` are all unset (`""`)

---

## 2. Wave 1 Upstream Patches (`patches/`) — Pure BSD-2 / BSD-3 Matrix

Wave 1 contains **12 patches** touching **13 unique upstream Chromium/Blink files** (0 LGPL files). Each patch modifies an upstream file and remains governed by that upstream file's original license:

| Patch File | Modified Upstream File | Original Upstream License & Copyright Holders |
|---|---|---|
| `patches/0001-fake-hardware-concurrency.patch` | `third_party/blink/renderer/core/frame/navigator_concurrent_hardware.cc` | **BSD-3-Clause** — Copyright 2014 The Chromium Authors |
| `patches/0002-forward-fp-switches-to-renderer.patch` | `content/browser/renderer_host/render_process_host_impl.cc` | **BSD-3-Clause** — Copyright 2012 The Chromium Authors |
| `patches/0003-canvas-fingerprint-noise.patch` | `third_party/blink/renderer/platform/graphics/image_data_buffer.cc` | **BSD-3-Clause** — Copyright 2008 Google Inc.; 2009 Dirk Schulze; 2010 Torch Mobile (Beijing) Co. Ltd. |
| `patches/0004-webgl-renderer-vendor.patch` | `third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc` | **BSD-2-Clause** — Copyright 2009 Apple Inc. |
| `patches/0005-audio-fingerprint-noise.patch` | `third_party/blink/renderer/modules/webaudio/audio_buffer.cc`<br>`third_party/blink/renderer/modules/webaudio/audio_buffer.h` | **BSD-3-Clause** — Copyright 2010 Google Inc. |
| `patches/0006-os-identity-spoof.patch` | `components/embedder_support/user_agent_utils.cc`<br>`third_party/blink/renderer/core/execution_context/navigator_base.cc` | **BSD-3-Clause** — Copyright 2021 The Chromium Authors |
| `patches/0007-webrtc-force-policy.patch` | `third_party/blink/renderer/modules/peerconnection/peer_connection_dependency_factory.cc` | **BSD-3-Clause** — Copyright 2014 The Chromium Authors |
| `patches/0008-headless-outerwindow-size.patch` | `third_party/blink/renderer/core/frame/local_dom_window.cc` | **BSD-2-Clause** — Copyright 2006–2010 Apple Inc.; 2010 Nokia Corporation |
| `patches/0010-getimagedata-noise.patch` | `third_party/blink/renderer/modules/canvas/canvas2d/base_rendering_context_2d.cc` | **BSD-3-Clause** — Copyright 2016 The Chromium Authors |
| `patches/0011-webgl-readpixels-noise.patch` | `third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc` | **BSD-2-Clause** — Copyright 2009 Apple Inc. |
| `patches/0012-analyser-frequency-noise.patch` | `third_party/blink/renderer/modules/webaudio/realtime_analyser.cc` | **BSD-2-Clause** — Copyright 2010 Google Inc. |
| `patches/0017-canvas-toblob-noise.patch` | `third_party/blink/renderer/core/html/canvas/canvas_async_blob_creator.cc` | **BSD-3-Clause** — Copyright 2015 The Chromium Authors |

---

## 3. Python Tooling Dependencies (`pyproject.toml`)

`src/device_profiles.py` uses **only the Python standard library** (zero external dependencies). The optional verification & regression tools (`tools/fp-regress.py`, `lensku_browser.py selfcheck`) use the following third-party packages:

| Package | Version Spec | License | Purpose |
|---|---|---|---|
| `websocket-client` | `>=1.7` | **Apache-2.0** | Chrome DevTools Protocol (CDP) WebSocket client for local verification and regression tests |
| `pillow` | `>=10.0` | **MIT-CMU (HPND)** | PNG decoding for pixel-by-pixel Canvas `toDataURL` vs `getImageData` verification in `tools/fp-regress.py` |

Local HTML verification pages (`examples/local-verify/probe.html`, `tools/detection-lab.html`) are self-contained with **zero** external CDN scripts or stylesheets.

---

## 4. Non-Distribution & Trademark Disclaimers

1. **No Widevine CDM Redistribution:** This repository does not include, download, or redistribute Widevine CDM binaries. `enable_widevine` defaults to `false` in `scripts/build.sh`.
2. **Patent-Encumbered Codecs Disabled by Default:** `scripts/build.sh` defaults to `proprietary_codecs = false` and `ffmpeg_branding = "Chromium"`. Users who opt in to building H.264/AAC locally are solely responsible for complying with any applicable codec patent licenses (e.g., MPEG-LA / Via LA) in their jurisdiction.
3. **Trademark Non-Affiliation:** Lensku Browser is an independent project and is **not** affiliated with, endorsed by, or sponsored by Google LLC, Apple Inc., Microsoft Corporation, NVIDIA Corporation, AMD, or Intel Corporation.
   - Note regarding `patches/0006-os-identity-spoof.patch`: When the user explicitly enables User-Agent Client Hints spoofing via `--fp-ua-platform`, the patch aligns the `Sec-CH-UA` brand list format with standard Chromium/Chrome User-Agent Client Hints headers for browser-compatibility and anti-detection consistency testing. This does not imply any affiliation with or endorsement by Google LLC.
