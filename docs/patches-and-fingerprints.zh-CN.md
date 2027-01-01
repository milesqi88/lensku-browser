# Lensku Browser — 12 个纯 BSD 补丁、指纹面与本地验证套件全鉴

> **Lensku Browser**（Chromium `149.0.7827.200`）全部 12 个纯 BSD 补丁、6 套设备预设、TLS/JA4 关键参数与零外网验证套件中文全鉴。
> 配套文档：[`patches-and-fingerprints.md`](patches-and-fingerprints.md) · [`architecture.zh-CN.md`](architecture.zh-CN.md) · [`cli-webui-and-mcp.zh-CN.md`](cli-webui-and-mcp.zh-CN.md) · [`ai-reference.md`](ai-reference.md)。

---

## 1. 12 个纯 BSD 补丁逐项拆解（13 个上游文件，0 LGPL）

Wave 1 包含 **12 个最小补丁**，仅修改 **13 个上游 Chromium/Blink 文件**，全部沿用原上游 **BSD-2-Clause / BSD-3-Clause** 许可（完整矩阵见 [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)）。编号保留内部原始顺序（`0009`、`0013`–`0016` 预留给后续 Wave 2/3 路线图）。

所有补丁均遵守**无开关零副作用**原则：未传入对应 `--fp-*` 开关时回退上游默认行为（`0008` 仅在无头模式窗口矩形为 `0x0` 时自动生效）。

### 1.1 `patches/0001-fake-hardware-concurrency.patch`
- **上游文件**：`third_party/blink/renderer/core/frame/navigator_concurrent_hardware.cc`（`BSD-3-Clause`）
- **开关**：`--fp-hardware-concurrency=<正整数>`
- **作用面**：`navigator.hardwareConcurrency`（主线程与 Web Worker）
- **实现细节**：修改 `Navigator` 与 `WorkerNavigator` 共同基类的 `hardwareConcurrency()`，经 `base::StringToUint` 解析正整数返回，未设或非法时回退 `base::SysInfo::NumberOfProcessors()`，主线程与 Worker 天然同值。

### 1.2 `patches/0002-forward-fp-switches-to-renderer.patch`
- **上游文件**：`content/browser/renderer_host/render_process_host_impl.cc`（`BSD-3-Clause`）
- **开关**：Browser → Renderer 白名单转发 10 个 `fp-*` 开关
- **实现细节**：在 `PropagateBrowserCommandLineToRenderer()` 的 `kSwitchNames[]` 中加入：`fp-hardware-concurrency`、`fp-seed`、`fp-webgl-renderer`、`fp-webgl-vendor`、`fp-platform`、`fp-ua-platform`、`fp-ua-platform-version`、`fp-ua-arch`、`fp-ua-bitness`、`fp-webrtc-policy`。

### 1.3 `patches/0003-canvas-fingerprint-noise.patch`
- **上游文件**：`third_party/blink/renderer/platform/graphics/image_data_buffer.cc`（`BSD-3-Clause`）
- **开关**：`--fp-seed=<字符串>`
- **作用面**：2D Canvas `toDataURL()` 与 `ImageDataBuffer::EncodeImage()`（`0017` 亦汇入此路径）
- **实现细节**：
  - 对 `--fp-seed` 做 64 位 FNV-1a 哈希（offset `1469598103934665603ULL`、prime `1099511628211ULL`，非零兜底 `1ULL`）。
  - 对每个 32bpp 像素按画布绝对坐标 `(x, y)` 计算 `h = SplitMix64(seed ^ (x * 0x9E3779B97F4A7C15ULL) ^ (y * 0xC2B2AE3D27D4EB4FULL))`。
  - 仅在 `(h & 0x1Fu) == 0u`（约 1/32 ≈ 3.1% 像素）时，对三个颜色字节施加**同符号** `(h & 0x20u) ? +1 : -1` 并钳制在 `[0, 255]`，不动 alpha。
  - 在 `MaybeFarbleCopy` 拷贝副本上通过 `base::span<uint8_t>` 加噪，不修改原始像素缓冲。
- **设计要点**：位置相关稀疏 `±1` 可抵抗 `pixel >> 1` / `& 0xFE` 一行剥离；通道无关彻底规避 RGBA 与 x86 N32-BGRA 字节序错位。

### 1.4 `patches/0004-webgl-renderer-vendor.patch`
- **上游文件**：`third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc`（`BSD-2-Clause`）
- **开关**：`--fp-webgl-vendor=<字符串>`、`--fp-webgl-renderer=<字符串>`
- **作用面**：`WEBGL_debug_renderer_info`（`UNMASKED_VENDOR_WEBGL` / `UNMASKED_RENDERER_WEBGL`）
- **实现细节**：在 `getParameter()` 对应分支读取非空 UTF-8 开关值覆盖，未设时回退底层 `ContextGL()->GetString(...)`。

### 1.5 `patches/0005-audio-fingerprint-noise.patch`
- **上游文件**：`third_party/blink/renderer/modules/webaudio/audio_buffer.cc`、`audio_buffer.h`（`BSD-3-Clause`）
- **开关**：`--fp-seed=<字符串>`
- **作用面**：`AudioBuffer.getChannelData()` 与 `AudioBuffer.copyFromChannel()`（时域音频指纹）
- **实现细节**：
  - 将 FNV-1a 种子与 `0x00A0D1051C0FFEEEULL` 异或区分子域。
  - 仅拦截 JS 绑定入口 `getChannelData(2参)` 与 `copyFromChannel`，不触碰内部音频渲染管线调用的 1 参版本。
  - 由 `fp_noise_applied_` 保障原地加噪严格幂等：对各声道样本乘以 `(1.0 + unit * 1e-3)`（相对幅度 `±0.1%`），0 保持为 0，重复读取与两路比对逐位一致。

### 1.6 `patches/0006-os-identity-spoof.patch`
- **上游文件**：`components/embedder_support/user_agent_utils.cc`、`third_party/blink/renderer/core/execution_context/navigator_base.cc`（`BSD-3-Clause`）
- **开关**：`--fp-ua-platform`、`--fp-ua-platform-version`、`--fp-ua-arch`、`--fp-ua-bitness`（可选浏览器进程开关 `--fp-ua-full-version` 与渲染进程开关 `--fp-platform`）
- **作用面**：HTTP `Sec-CH-UA*` 请求头、JS `navigator.userAgentData`、Web Worker、`navigator.platform`
- **实现细节**：
  - **浏览器进程单源（`user_agent_utils.cc`）**：传入 `--fp-ua-platform` 时跳过自定义 `--user-agent` 早退，在非品牌构建下补齐 `"Google Chrome"` 品牌位并沿用上游确定性 GREASE 洗牌，统一填充高熵字段（校验 `--fp-ua-full-version` 主版本与二进制一致，桌面端固定 `model=""`、`wow64=false`）。
  - **渲染进程（`navigator_base.cc`）**：优先读 `--fp-platform`，否则由 `--fp-ua-platform` 派生（`Windows` → `Win32`、`macOS`/`Mac OS X` → `MacIntel`、`Linux` → `Linux x86_64`、`Android` → `Linux armv81`）。

### 1.7 `patches/0007-webrtc-force-policy.patch`
- **上游文件**：`third_party/blink/renderer/modules/peerconnection/peer_connection_dependency_factory.cc`（`BSD-3-Clause`）
- **开关**：`--fp-webrtc-policy=disable_non_proxied_udp | default_public_interface_only`
- **作用面**：WebRTC ICE 端口分配器策略
- **实现细节**：在 `CreatePortAllocator()` 直接读取开关强制覆写；仅 `"default_public_interface_only"` 映射为对应策略，其余任何未知或空取值一律 **fail-closed 兜底 `kDisableNonProxiedUdp`**。

### 1.8 `patches/0008-headless-outerwindow-size.patch`
- **上游文件**：`third_party/blink/renderer/core/frame/local_dom_window.cc`（`BSD-2-Clause`）
- **开关**：自动生效（仅当 `RootWindowRect` 宽高 `<= 0` 时触发）
- **作用面**：无头模式下的 `window.outerWidth` / `window.outerHeight`
- **实现细节**：当 `RootWindowRect` 返回 0 时，从顶层 `LocalFrame` 读取 `innerWidth()`/`innerHeight()` 返回（子框架读到与顶层一致的浏览器窗口尺寸；跨进程 OOPIF 不可达时退回当前帧）。

### 1.9 `patches/0010-getimagedata-noise.patch`
- **上游文件**：`third_party/blink/renderer/modules/canvas/canvas2d/base_rendering_context_2d.cc`（`BSD-3-Clause`）
- **开关**：`--fp-seed=<字符串>`
- **作用面**：`CanvasRenderingContext2D.getImageData()`（整图与子矩形）
- **实现细节**：在 `getImageDataInternal()` 读回像素后执行与 `0003` 逐位一致的噪声算法，并传入子矩形原点 `(image_data_rect.x(), image_data_rect.y())` 计算绝对坐标，保证子矩形与整图及 `toDataURL()` 在同一物理像素上结果完全相同。

### 1.10 `patches/0011-webgl-readpixels-noise.patch`
- **上游文件**：`third_party/blink/renderer/modules/webgl/webgl_rendering_context_base.cc`（`BSD-2-Clause`）
- **开关**：`--fp-seed=<字符串>`
- **作用面**：WebGL1 / WebGL2 `readPixels()`
- **实现细节**：在 `ReadPixelsHelper()` 中仅处理 `format == GL_RGBA && type == GL_UNSIGNED_BYTE`（避免破坏浮点/半浮点渲染管线），按帧缓冲绝对坐标 `(x + local_x, y + local_y)` 施加等价稀疏 `±1` 噪声。注：WebGL 帧缓冲为下原点坐标系，与 2D Canvas 上原点分属不同像素空间，WebGL 内部任意重叠子矩形回读严格一致。

### 1.11 `patches/0012-analyser-frequency-noise.patch`
- **上游文件**：`third_party/blink/renderer/modules/webaudio/realtime_analyser.cc`（`BSD-2-Clause`）
- **开关**：`--fp-seed=<字符串>`
- **作用面**：`AnalyserNode.getFloatFrequencyData()` 与 `getByteFrequencyData()`
- **实现细节**：子域异或常量 `0x00F7E9A1B3C5D701ULL`，在读出点转分贝前对线性幅度做按 bin 寻址的 `±1e-3` 相对微扰（0 仍为 0），避免破坏 `DoFFTAnalysis` 帧间平滑状态并确保 float/byte 两路频谱自洽。

### 1.12 `patches/0017-canvas-toblob-noise.patch`
- **上游文件**：`third_party/blink/renderer/core/html/canvas/canvas_async_blob_creator.cc`（`BSD-3-Clause`）
- **开关**：`--fp-seed=<字符串>`
- **作用面**：主线程 `HTMLCanvasElement.toBlob()`（PNG / JPEG）
- **实现细节**：存在 `--fp-seed` 时强制 `use_idle_encoding = false`，关闭绕过 `ImageDataBuffer::EncodeImage` 的主线程 idle 渐进编码路径，令 `toBlob` 汇入 `0003` 加噪编码，实现 `toBlob ≡ toDataURL ≡ getImageData`。

---

## 2. 6 套设备预设与一致性规则（`src/device_profiles.py`）

`src/device_profiles.py` 为 **100% Python 标准库**，`CHROME_VERSION = "149.0.0.0"` 与锁定上游主版本 `149.0.7827.200` 对齐。

| 预设 ID | OS | `ua_platform` / `version` | 架构 / 位数 | 核心数 | `webgl_vendor` | `webgl_renderer` |
|---|---|---|---|---|---|---|
| `win-nvidia-rtx3060` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `12` | `Google Inc. (NVIDIA)` | `ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-nvidia-rtx4070` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `16` | `Google Inc. (NVIDIA)` | `ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-intel-uhd630` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `8` | `Google Inc. (Intel)` | `ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `win-amd-rx6600` | `windows` | `Windows` / `19.0.0` | `x86` / `64` | `12` | `Google Inc. (AMD)` | `ANGLE (AMD, AMD Radeon RX 6600 Direct3D11 vs_5_0 ps_5_0, D3D11)` |
| `mac-apple-m1` | `macos` | `macOS` / `15.6.1` | `arm` / `64` | `8` | `Google Inc. (Apple)` | `ANGLE (Apple, ANGLE Metal Renderer: Apple M1, Unspecified Version)` |
| `mac-apple-m2pro` | `macos` | `macOS` / `15.6.1` | `arm` / `64` | `10` | `Google Inc. (Apple)` | `ANGLE (Apple, ANGLE Metal Renderer: Apple M2 Pro, Unspecified Version)` |

### 关键启动参数与环境变量不变量
- `--disable-field-trial-config`：**非官方构建必带**，避免加载 `fieldtrial_testing_config.json` 引入实验性 TLS 扩展导致 JA4 与正式版偏移。
- `--disable-accelerated-2d-canvas`：强制 2D Canvas 走软件 Skia，保证同一 `seed` 跨重启指纹恒定。
- `--window-size`：默认按 `screen_size`（`1920x1080`）派生为 `1920,1040`，显式配置亦钳制在屏幕范围内。
- `launch_env()`：同时注入 `TZ`、`LANG`、`LC_ALL` 与 `LANGUAGE`，防止非英文 Linux 桌面宿主（如 `LANGUAGE=zh_CN:zh`）串味到 Chromium `Intl` 默认 locale。
- `geo_consistency_warnings()`：静态提醒三类配置风险——无代理却改写非宿主机时区、有代理却未设 `--timezone`、以及 `fp_version` 与当前 `FP_ALGO_VERSION`（`1`）不一致。

---

## 3. 零外网本地验证套件

所有验证工具均仅访问 `127.0.0.1`，不产生任何外部网络请求：

| 工具 | 定位 | 依赖 | 覆盖内容 |
|---|---|---|---|
| `examples/local-verify/run_demo.py` | 3 分钟双档案对比验收（`demo_win` vs `demo_mac` + 重启） | 标准库（可选 `pillow` 做 PNG 解码比对） | **19 项断言**：OS/CPU/Canvas/Audio/WebGL 隔离、重启确定性、HTTP `Sec-CH-UA*` ≡ JS `userAgentData`、Worker ≡ 主线程、Canvas 三路径 0 像素差异、Audio 两路一致、`webdriver === false`、`outerWidth/Height > 0` |
| `tools/fp-regress.py` | Wave 1 全量回归套件（`--only <组名>`） | `websocket-client`、`pillow`（纯 Python 组**零依赖**） | **10 组 48 项检查**：`canvas`、`webgl`、`audio`、`audiobuffer`、`identity`、`uach`、`webrtc`、`version`、`self_verify`、`profile_integrity`，覆盖一致性、确定性、抗剥离（`pixel >> 1` / `& 0xFE`）与无害性 |
| `tools/golden-snapshot.py` | 算法版本契约守护（`FP_ALGO_VERSION = 1`） | Chromium 二进制 | 固定种子运行 3 套预设并比对 `tools/golden-fingerprint.json` 的 8 个指纹面，未升级版本号发生漂移即报红 |
| `tools/lab-server.py` + `tools/detection-lab.html` | 本地全栈检测靶场 + `/dashboard` | 标准库（HTTPS 需 `openssl`；`--http` 零依赖） | 握手前通过 `socket.MSG_PEEK` 无 MITM 窥视真实 `ClientHello` 计算 **JA3 / JA4 / `ja4_r` / `ja4_ro`**，页面同步执行 88 项 JS 检查 |
| `src/self_verify.py` | 在线 CDP 内部自证（被 `selfcheck`、WebUI 与 MCP `verify_identity` 共用） | `websocket-client` | 校验 `navigator.platform`、安全上下文 UA-CH、WebGL 字符串、CPU 核心数、Canvas 重复读稳定性、`outerWidth/Height > 0`、`webdriver === false` 与 `fp_version` |
| `tests/` | 跨平台离线单元测试（`python3 -m unittest discover -s tests -v`） | 纯标准库 | 覆盖 `installer`、`proxy_relay`、`profile_store`、`webui`、`mcp_server` 与 `human_input`，接入 Linux + Windows 双平台 CI |

---

## 4. Wave 1 公开版边界与未覆盖面（路线图）

为保持边界清晰，Wave 1（`v0.1.0` / `v0.2.x`）聚焦上述 12 个纯 BSD 核心补丁，以下能力尚未包含在当前公开版中（规划在后续 Wave 2 / Wave 3）：
- 屏幕几何与 CSS 媒体查询伪装（`screen.*`、`device-width`、`color` 位深、鼠标事件屏幕坐标）
- 字体枚举隔离与按 OS 区分的字体包
- Geolocation 地理坐标与 `SpeechSynthesis` 语音目录
- WebGL 数值上限与扩展能力矩阵夹低
- `navigator.mediaDevices.enumerateDevices()` 被动安全合成
- WebGPU 适配器伪装
- 原生 Windows / macOS 预编译 Chromium 二进制（CLI / WebUI / MCP / 代理转发已全平台可用；当前预编译包面向 Linux x64 / WSL2 / Docker）
