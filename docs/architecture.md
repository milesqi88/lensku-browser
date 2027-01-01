# Lensku Browser — Architecture & Design Rationale

> Canonical English architecture reference for **Lensku Browser** (`milesqi88/lensku-browser`, Apache License 2.0, pinned upstream Chromium `149.0.7827.200`).
> See also: [`architecture.zh-CN.md`](architecture.zh-CN.md) · [`patches-and-fingerprints.md`](patches-and-fingerprints.md) · [`cli-webui-and-mcp.md`](cli-webui-and-mcp.md) · [`ai-reference.md`](ai-reference.md).

---

## 1. Engineering Philosophy: Pragmatism & Open Auditability

Lensku Browser was born out of years of day-to-day **data collection and browser automation engineering**. When you run multi-account browser workloads in production, the failures that actually cost you time are rarely exotic zero-days—they are concrete, repeatable engineering defects:

- A JS shim spoofs `navigator.userAgentData`, but HTTP `Sec-CH-UA*` headers and Web Workers still report the host OS.
- A Canvas hook perturbs `toDataURL()`, yet `getImageData()` or main-thread `toBlob()` returns raw unperturbed pixels—immediately exposing a cross-path contradiction.
- Chromium's `--proxy-server` silently ignores `user:pass@` embedded credentials and falls back to a direct connection, leaking the host's real IP.
- Non-official Chromium builds silently load `fieldtrial_testing_config.json`, shifting TLS ClientHello extensions (JA4) away from release browsers.
- Two scripts accidentally launch the same `user-data-dir` concurrently and corrupt cookies and session databases.
- Naive CDP automation clicks with `pointerdown.pressure === 0` and zero prior `mousemove` events, or types 50 characters in 18 ms.

Instead of leaving these solutions buried on a private workstation or hiding them inside a closed black-box binary, Lensku Browser is released under the **Apache License 2.0** (with all upstream Chromium/Blink patches remaining under their original **BSD-2-Clause / BSD-3-Clause** licenses) so any engineer, researcher, or AI agent can **inspect every patch line, reproduce every build, verify every invariant offline, and adapt the stack to their own workflows**.

---

## 2. Why 12 Minimal Pure-BSD Patches + External Stdlib Control Plane?

Three architectures are commonly attempted for anti-detection browsers. Lensku Browser intentionally chooses the middle path:

| Approach | Strengths | Failure Modes | Lensku Browser Verdict |
|---|---|---|---|
| **JS Injection / Prototype Monkey-Patching** | Zero compile cost; easy to ship on stock Chrome | Breaks across Web Workers, HTTP `Sec-CH-UA*` headers, `toBlob` encoder threads, and WebRTC ICE; `Function.prototype.toString`, descriptor checks, and cross-path diffs expose hooks | **Rejected** for core fingerprint surfaces |
| **Full Monolithic Chromium Fork (~47 GB)** | Total control over internals | Impossible for users to audit; painful to rebase across Chromium major releases; opaque binary trust model | **Rejected** — repo version-controls patches only |
| **Minimal Pure-BSD Patch Set (`patches/`) + Zero-Dep Python Control Plane (`src/`)** | Single-source consistency inside Chromium/Blink; ~12 small, readable `.patch` files against a pinned tag (`149.0.7827.200`); easy rebasing; zero-dep profile/proxy/WebUI/MCP management | Requires compiling Chromium once per release (mitigated by prebuilt Linux x64 release tarballs & `install` CLI) | **Adopted** |

Key architectural trade-off: **Lensku Browser prefers smaller, internally self-consistent, verifiable coverage over wide but contradictory spoofing.** Every patch in Wave 1 is designed to be **inert when its `--fp-*` switch is omitted**, ensuring zero side effects on unconfigured launches and straightforward differential testing.

---

## 3. Layered System Architecture

```mermaid
flowchart TB
  subgraph UX["1. Control Plane & Interfaces (Cross-Platform Python >= 3.11, Stdlib-Only Core)"]
    CLI["lensku_browser.py (16 CLI Subcommands)"]
    UI["src/webui.py + src/webui.html<br/>Loopback-Only WebUI (127.0.0.1:8760)"]
    MCP["src/mcp_server.py + src/human_input.py<br/>13-Tool Stdio JSON-RPC 2.0 MCP Server"]
    INST["src/installer.py<br/>SHA-256 Verified Linux x64 Installer"]
  end

  subgraph CORE["2. Profile, Lease & Network Layer"]
    DP["src/device_profiles.py<br/>6 Presets · --fp-* Flags · TZ/LANG/LANGUAGE"]
    PS["src/profile_store.py<br/>Atomic O_EXCL Leases · Immutable Identity · 0700/0600"]
    PR["src/proxy_relay.py<br/>Asyncio Loopback Relay (HTTP Basic + SOCKS5 RFC 1929)<br/>Stdin-Only Credentials · test_proxy()"]
  end

  subgraph KERNEL["3. Chromium 149.0.7827.200 Kernel (12 Pure-BSD Patches)"]
    BP["Browser Process<br/>0002 IPC Switch Forwarding · 0006 Single-Source UA-CH"]
    BL["Blink Renderer & Workers<br/>0001 CPU · 0003/0010/0017 Canvas 3-Path<br/>0004/0011 WebGL · 0005/0012 Audio<br/>0007 WebRTC Fail-Closed · 0008 Headless Geometry"]
  end

  subgraph VERIFY["4. Zero-External-Network Verification & Automation"]
    SV["src/self_verify.py & src/fingerprint_version.py"]
    DEMO["examples/local-verify/ & examples/automation/"]
    LAB["tools/fp-regress.py · golden-snapshot.py · lab-server.py (JA3/JA4)"]
  end

  CLI --> PS
  CLI --> INST
  UI --> PS
  MCP --> PS
  PS --> DP
  PS --> PR
  PS --> BP
  PR -. "127.0.0.1:<ephemeral>" .-> BP
  BP --> BL
  BL <--> VERIFY
  MCP -. "CDP + Per-Seed HumanInput" .-> BL
```

### Layer Responsibilities
1. **Control Plane (`lensku_browser.py`, `src/webui.py`, `src/mcp_server.py`, `src/installer.py`)**: All human and AI entry points share a single Python storage/profile layer. There is no Electron/Tauri cross-language bridge duplicating validation rules or losing nullable defaults.
2. **Profile & Lease Layer (`src/device_profiles.py`, `src/profile_store.py`, `src/proxy_relay.py`)**: Pure Python standard library (zero third-party runtime dependencies). Owns preset consistency, environment variables (`TZ`, `LANG`, `LC_ALL`, `LANGUAGE`), exclusive process leases, flag allowlists, and credential-safe proxy relaying.
3. **Patched Chromium Kernel (`patches/`)**: Enforces fingerprint surfaces where Chromium constructs or reads them natively—browser process for UA-CH, IPC propagation for `--fp-*`, Blink renderer/Workers for hardware, Canvas, WebGL, Audio, WebRTC, and headless window geometry.
4. **Offline Verification Layer (`src/self_verify.py`, `tools/`, `examples/`)**: Verifies isolation, restart determinism, cross-path parity, golden snapshot stability, and TLS JA3/JA4 shape on `127.0.0.1` with zero external network dependencies.

---

## 4. Single-Source Consistency Design Inside Chromium

Anti-detection failures usually come from **cross-layer contradictions**, not raw values. Lensku Browser enforces single-source propagation across six critical chains:

### 4.1 Browser-to-Renderer Switch Propagation (`0002`)
Chromium strips unrecognized command-line switches when spawning renderer processes. `patches/0002-forward-fp-switches-to-renderer.patch` registers an explicit allowlist of 10 `fp-*` switches inside `RenderProcessHostImpl::PropagateBrowserCommandLineToRenderer` (`content/browser/renderer_host/render_process_host_impl.cc`):
- `fp-hardware-concurrency`, `fp-seed`, `fp-webgl-renderer`, `fp-webgl-vendor`, `fp-platform`, `fp-ua-platform`, `fp-ua-platform-version`, `fp-ua-arch`, `fp-ua-bitness`, `fp-webrtc-policy`.

Browser-only switches (such as optional `--fp-ua-full-version`) are intentionally excluded from renderer forwarding because Blink never reads them directly.

### 4.2 Single-Source OS, UA & Client Hints (`0006`)
Patching `navigator.userAgentData` in the renderer creates a fatal split: JS reports Windows/x86/64 while HTTP `Sec-CH-UA-Platform-Version`, `Sec-CH-UA-Arch`, and `Sec-CH-UA-Bitness` headers remain empty (because upstream Chromium short-circuits high-entropy hints whenever `--user-agent` is supplied).

`patches/0006-os-identity-spoof.patch` solves this at the **browser-process source** (`components/embedder_support/user_agent_utils.cc`):
- When `--fp-ua-platform` is present, `GetUserAgentMetadata()` bypasses the custom-`--user-agent` early return, injects `"Google Chrome"` into the non-branded brand list (preserving Chromium's deterministic GREASE shuffle), and populates `platform`, `platform_version`, `architecture`, `bitness`, `full_version`, `model=""`, and `wow64=false`.
- Because `GetUserAgentMetadata()` feeds HTTP navigation/subresource headers, `navigator.userAgentData`, and Web Workers from the same structure, all three surfaces match byte-for-byte.
- In Blink (`third_party/blink/renderer/core/execution_context/navigator_base.cc`), `GetReducedNavigatorPlatform()` derives `navigator.platform` directly from `--fp-platform` (if set) or `--fp-ua-platform` (`Windows` → `Win32`, `macOS` → `MacIntel`, `Linux` → `Linux x86_64`, `Android` → `Linux armv81`).

### 4.3 Canvas Three-Path Pixel Parity (`0003`, `0010`, `0017`)
A classic Canvas detection test compares `toDataURL()`, `toBlob()`, and `getImageData()` (including sub-rectangles) on the same canvas. Three distinct traps must be closed simultaneously:
1. **Position-dependent sparse `±1` noise (not value-keyed LSB noise)**: Earlier value-keyed LSB perturbation (`(v & 0xFE) | bit`) can be stripped in one line via `hash(pixel >> 1)`. Lensku Browser uses `FNV-1a(--fp-seed)` → `SplitMix64(seed ^ px*C1 ^ py*C2)` to perturb ~1/32 (~3.1%) of pixels by `±1`, resisting `pixel >> 1` and `& 0xFE` stripping while remaining visually imperceptible.
2. **Channel independence (RGBA vs N32-BGRA immunity)**: `getImageData` operates on RGBA buffers (byte 0 = R), while `ImageDataBuffer::EncodeImage` on x86 operates on Skia N32 BGRA buffers (byte 0 = B). Keying noise by channel index causes R and B to diverge across the two paths. By applying the same `(px, py)` selection bit and `±1` sign to all three RGB channels (leaving alpha untouched), both byte orders yield identical physical pixels.
3. **Absolute coordinates & main-thread `toBlob` routing**: `0010` passes the sub-rectangle origin `(image_data_rect.x(), image_data_rect.y())` so sub-rect `getImageData` matches full-canvas reads. `0017` disables Chromium's main-thread idle progressive encoder (`use_idle_encoding = false` when `--fp-seed` is active), which otherwise bypasses `ImageDataBuffer::EncodeImage` and leaks raw unperturbed PNG/JPEG pixels on `toBlob()`.

Combined with `--disable-accelerated-2d-canvas` (software Skia path), Canvas fingerprints are both **pixel-identical across `toDataURL` ≡ `toBlob` ≡ `getImageData`** and **deterministic across browser restarts**.

### 4.4 Audio Time-Domain & Frequency-Domain Domain Separation (`0005`, `0012`)
Both audio patches derive independent sub-domain seeds from `--fp-seed` via distinct XOR constants (`0x00A0D1051C0FFEEEULL` for `AudioBuffer`, `0x00F7E9A1B3C5D701ULL` for `RealtimeAnalyser`) so PRNG streams never collide with Canvas:
- `0005` hooks only the JS-bound `AudioBuffer::getChannelData(index, exception_state)` and `copyFromChannel(...)` (never the 1-arg internal pipeline getter), applying an in-place idempotent `±1e-3` relative perturbation guarded by `fp_noise_applied_`.
- `0012` intentionally hooks the **readout points** (`GetFloatFrequencyData` and `GetByteFrequencyData`) rather than `DoFFTAnalysis()`. Perturbing `magnitude_buffer_` inside `DoFFTAnalysis()` would feed noise back into the smoothing recurrence (`k*old + (1-k)*new`) and cause frame-to-frame drift.

### 4.5 WebRTC Fail-Closed Policy (`0007`) & Headless Geometry (`0008`)
- `0007` reads `--fp-webrtc-policy` directly inside `PeerConnectionDependencyFactory::CreatePortAllocator`. Any unrecognized or empty value falls back fail-closed to `kDisableNonProxiedUdp`—a second line of defense behind `DeviceProfile`'s `WEBRTC_POLICIES` allowlist.
- `0008` patches `LocalDOMWindow::outerWidth()` and `outerHeight()` so headless mode (where `RootWindowRect` is `0x0`) falls back to the top-level frame's `innerWidth()` / `innerHeight()` (keeping iframe reads aligned with the top window).

### 4.6 TLS / JA4 Alignment (`--disable-field-trial-config`)
Non-official Chromium builds (`is_official_build = false`) load `testing/variations/fieldtrial_testing_config.json` by default, enabling experimental TLS extensions and JS features that real Chrome release builds do not send. `DeviceProfile.to_chrome_args()` unconditionally emits `--disable-field-trial-config`, aligning TLS ClientHello (JA4) with standard release Chromium/Chrome.

---

## 5. Control-Plane Architecture & Security Model

### 5.1 Cross-Platform Profile Store (`src/profile_store.py`)
- **Storage layout (`LENSKU_BROWSER_HOME`, default `~/.lensku-browser`)**:
  - `profiles/<name>.json` — profile identity + mutable runtime config (POSIX `0600`, atomic `mkstemp` + `fsync` + `os.replace`)
  - `udd/<name>/` — isolated Chromium `user-data-dir` (cookies, localStorage, IndexedDB; preserved on profile delete unless `--remove-udd` is passed)
  - `run/<name>.json` — active lease (`pid`, `port`, `started_at`, optional `relay_pid`, `relay_port`)
  - `bin/` — auto-detected prebuilt binary destination (`~/.lensku-browser/bin/chrome`)
- **Atomic Single-Instance Leases**: `_acquire_lease()` uses `os.open(..., os.O_CREAT | os.O_EXCL | os.O_WRONLY)` to write a `{"pid": 0, "starting": true}` placeholder before `Popen`, preventing concurrent launches (e.g., double-clicking in WebUI or parallel scripts) from racing on the same `user-data-dir`. Liveness checks adapt per OS: Linux inspects `/proc/<pid>/stat` (rejecting zombies) and verifies `--user-data-dir=<udd>` in `/proc/<pid>/cmdline`; macOS uses `os.kill(pid, 0)` + `ps -o state=,command=`; Windows uses `ctypes` `OpenProcess` + `GetExitCodeProcess(STILL_ACTIVE)` and `taskkill /PID <pid> /T`.
- **Immutable Identity vs Mutable Runtime Config**: `update()` strictly allows only `{"proxy", "webrtc_policy", "timezone", "accept_lang"}`. Hardware/OS identity fields (`os`, `user_agent`, `webgl_renderer`, `hardware_concurrency`, `seed`, `fp_version`, etc.) are immutable in place—rotating hardware identity requires creating a new profile (or `create --force`).
- **Extra-Flag Guard (`_FORBIDDEN_EXTRA`)**: Extra arguments passed after `--` are normalized (`-fp-seed` → `--fp-seed`) and rejected if they attempt to override identity, proxy, locale, features, extensions, CDP, `--disable-field-trial-config`, or `--no-sandbox`.
- **Sandbox by Default**: `launch()` keeps Chromium's user-namespace sandbox **enabled by default** (`no_sandbox=False`).

### 5.2 Stdin-Only Authenticated Proxy Relay (`src/proxy_relay.py`)
Chromium's `--proxy-server` rejects embedded `user:pass@` credentials and silently falls back to direct connections. When a profile specifies an authenticated `http://`, `https://`, `socks5://`, or `socks5h://` proxy:
1. `profile_store._start_proxy_relay()` spawns `src/proxy_relay.py` as a detached child process and writes `{"upstream": prof.proxy}\n` over **stdin only** (closing stdin immediately). Credentials **never appear in CLI arguments** or `/proc/<pid>/cmdline`.
2. The `asyncio` relay binds strictly to `127.0.0.1:0` (ephemeral loopback port), prints `{"port", "scheme", "local_proxy"}` to stdout, and launches Chromium with `--proxy-server=http://127.0.0.1:<port>` or `socks5://127.0.0.1:<port>`.
3. For HTTP/HTTPS upstreams, the relay injects `Proxy-Authorization: Basic ...` on both `CONNECT` tunnels and plain HTTP requests. For SOCKS5/SOCKS5h upstreams, it performs RFC 1929 username/password negotiation and forwards Chromium's exact request (including `ATYP=0x03` domain names for remote DNS) verbatim.
4. **Fail-Closed Lifecycle**: If relay startup fails, `launch()` aborts instead of launching Chromium directly. `relay_pid` is recorded in `run/<name>.json`, terminated by `stop()`, and automatically reaped by `running()` if the browser exits unexpectedly.

### 5.3 Local Loopback WebUI Security (`src/webui.py`, `src/webui.html`)
Because the local WebUI can create/delete profiles and launch local processes without login credentials, its security boundary is strict:
- **Loopback-only binding**: Hardcoded to `127.0.0.1` (deliberately no `--host` flag so users cannot accidentally bind `0.0.0.0`).
- **Three-layer CSRF & DNS-rebinding defense (`_check_origin`)**: Applied to **both** HTML (`/`, `/index.html`) and `/api/*`:
  1. `Host` must exactly match `127.0.0.1:<port>`, `localhost:<port>`, or `[::1]:<port>` (blocks DNS rebinding).
  2. `Origin` (when present) must match `http://<allowed_host>` (blocks cross-origin `fetch`/POST).
  3. `Sec-Fetch-Site` (when present) must be `same-origin` or `none` (blocks cross-site GET probes).
- **XSS & Credential Redaction**: All API data rendered in `webui.html` passes through `esc()`; `_safe_view()` and `/api/profiles/<name>/args` mask proxy passwords (`user:***@host:port`) before leaving the server.

### 5.4 Prebuilt Binary Installer (`src/installer.py`)
`lensku_browser.py install` downloads official Linux x64 release tarballs from GitHub Releases with zero third-party dependencies:
- Resolves `latest` (or explicit `--version v0.2.1`), fetches the `.sha256` file first, verifies the full SHA-256 digest before extraction, blocks `..` / absolute paths / special device nodes / escaping symlinks or hardlinks during extraction, and atomically swaps the staging directory into `~/.lensku-browser/bin/` (preserving rollback backup on rename failure).

### 5.5 13-Tool MCP Server & Per-Seed Human Input (`src/mcp_server.py`, `src/human_input.py`)
- **Zero-SDK Stdio JSON-RPC 2.0**: Implements MCP protocol `2025-06-18` directly over `stdin`/`stdout` with Python stdlib (`websocket-client` is imported lazily only for live CDP page tools). Tool errors are returned as structured `isError: true` tool results so AI agents can self-correct.
- **Division of Labor with `chrome-devtools` MCP**: CDP supports multiple clients on the same port (`default 9222`, env `LENSKU_MCP_PORT`). Use `chrome-devtools` MCP for read-heavy inspection (DOM snapshots, screenshots, console, network) and `lensku-browser` MCP for isolated profile lifecycle, proxy verification, identity self-check, and human-like write actions.
- **Per-Seed Behavioral Identity (`BehaviorTraits.from_seed(seed)`)**: Calibrated to Dhakal et al. (CHI 2018, 136M keystrokes across 168k users). Each profile seed deterministically derives mouse polling rate (`125`/`500`/`1000` Hz), dwell mean/SD, 3-regime heavy-tailed flight timing (`burst`/`word`/`think`), overshoot tendency, and jitter—making different profiles behave like distinct humans while keeping a single profile consistent across sessions.

---

## 6. Compliance & Release Packaging Pipeline

Lensku Browser separates open-source tooling licensing from upstream browser build compliance:

- **Repository License**: Original scripts, Python modules, WebUI, MCP server, tests, and docs are **Apache License 2.0** (`LICENSE` + `NOTICE`). Upstream patches under `patches/` remain **BSD-2-Clause / BSD-3-Clause** (`THIRD_PARTY_NOTICES.md`).
- **Build & Packaging Compliance Guard (`scripts/build.sh`, `scripts/package-release.sh`)**:
  - `is_chrome_branded = false` (non-branded Chromium build; no Google Chrome trademark misuse).
  - `proprietary_codecs = false` and `ffmpeg_branding = "Chromium"` by default (royalty-free VP8/VP9/AV1/Opus/Vorbis only; optional `ENABLE_PROPRIETARY_CODECS=1` for private local self-builds).
  - `enable_widevine = false` (Widevine CDM is never bundled or redistributed).
  - **LGPL FFmpeg relinking compliance**: Self-builds default to `is_component_build = true`, while standalone release bundles use `is_component_build = false` + `is_component_ffmpeg = true` so `libffmpeg.so` remains dynamically linked and user-replaceable.
  - `scripts/package-release.sh` refuses to package any build whose `args.gn` does not explicitly set `is_chrome_branded = false`, `proprietary_codecs = false`, and `enable_widevine = false`, embeds `LICENSE` and `THIRD_PARTY_NOTICES.md` inside the tarball, and generates a basename `.sha256` checksum.

---

## 7. Security Boundaries & Honest Limitations

- **`self_verify` checks internal consistency, not universal invisibility**: Passing all checks proves there are no self-contradictions across the Wave 1 surface; it does not guarantee bypassing arbitrary third-party telemetry.
- **Residual Canvas trade-off**: Position-dependent sparse `±1` noise defeats `pixel >> 1` stripping and maintains 3-path parity, but is intentionally non-idempotent on `getImageData` → `putImageData` → re-read round-trips and cannot stop coarse perceptual/median hashing on solid-color regions.
- **Platform runtime boundary**: Profile Manager CLI, WebUI, proxy relay, detection lab, and MCP server are cross-platform (**Linux / macOS / Windows**). Prebuilt Chromium binaries (`lensku_browser.py install`) currently target **Linux x64** (native Linux, WSL2, or Docker).
- **Lensku Ecosystem Boundaries**:
  - Engine-level JS/WebIDL/network observability → `milesqi88/lensku-lab`
  - Babel JS AST deobfuscation & equivalence verification → `milesqi88/lensku-ast`
  - Offline Node.js browser environment replay → `milesqi88/lensku-runtime`
