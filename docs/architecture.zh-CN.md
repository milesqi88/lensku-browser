# Lensku Browser — 架构与设计原理

> **Lensku Browser**（`milesqi88/lensku-browser`，Apache License 2.0，锁定上游 Chromium `149.0.7827.200`）中文架构参考。
> 配套文档：[`architecture.md`](architecture.md) · [`patches-and-fingerprints.zh-CN.md`](patches-and-fingerprints.zh-CN.md) · [`cli-webui-and-mcp.zh-CN.md`](cli-webui-and-mcp.zh-CN.md) · [`ai-reference.md`](ai-reference.md)。

---

## 1. 设计初衷：一线数据采集工程师的实用主义与开源透明度

Lensku Browser 出发点非常朴素：**站在多年一线数据采集与浏览器自动化工程师的视角，以实用为主；同时把经过实战验证的方案完整开源出来，而不是锁在个人硬盘里或封成黑盒二进制，让更多人可以直接审计、分析、复用与二次开发。**

日常多账号浏览器工程里，真正反复踩坑的往往不是“玄学对抗”，而是一系列具体且可验证的工程矛盾：

- 用 JS 注入脚本改了 `navigator.userAgentData`，但 HTTP `Sec-CH-UA*` 请求头和 Web Worker 仍在暴露宿主机真实系统；
- 改了 Canvas 的 `toDataURL()`，但 `getImageData()` 或主线程 `toBlob()` 吐出的还是未加噪的原始像素，一次交叉比对即穿帮；
- 住宅代理普遍带 `user:pass@`，而 Chromium 原生 `--proxy-server` 会静默丢弃带账密的代理并**直接回退直连**，悄悄暴露宿主机真实 IP；
- 非官方自编译 Chromium 默认加载 `fieldtrial_testing_config.json`，导致 TLS ClientHello（JA4）扩展与正式版 Chrome 出现系统性偏移；
- 多脚本并发启动同一个 `user-data-dir`，把 Cookie 与本地存储直接写坏；
- 朴素 CDP 自动化点击时 `pointerdown.pressure === 0` 且零移动点击、50 个字符十几毫秒瞬间打完，一眼可区分。

基于这些真实痛点，Lensku Browser 以 **Apache License 2.0** 开源全部自研工具链与文档（`patches/` 下的上游补丁沿用各自原 **BSD-2-Clause / BSD-3-Clause** 许可），坚持**小而可审计、单一事实源、fail-closed 防泄漏、零外网离线自证**四项工程纪律。

---

## 2. 为什么选择「12 个最小纯 BSD 补丁 + 零依赖 Python 控制面」

反检测浏览器常见有三种工程路线，Lensku Browser 明确选择了第三种：

| 路线 | 优点 | 典型缺陷 | 本项目取舍 |
|---|---|---|---|
| **JS 注入 / 原型链 Hook** | 零编译成本，套在原版 Chrome 上即可用 | 覆盖不到 HTTP `Sec-CH-UA*`、Web Worker、`toBlob` 编码线程与 WebRTC ICE；`toString`、属性描述符与多路径比对易露馅 | **放弃**（不用于核心指纹面） |
| **维护全量 Chromium Fork（约 47 GB）** | 改什么都自由 | 外部开发者无法审计；升级 Chromium 大版本合并成本极高；容易变成不透明黑盒 | **放弃**（仓库绝不纳入 47 GB 上游源码） |
| **极小纯 BSD 补丁集（`patches/`）+ 纯标准库 Python 控制面（`src/`）** | 内核层单一来源自洽；仅 12 个可读 `.patch` 文件锁定精确版本（`149.0.7827.200`）；升级/审计成本极低；档案/代理/WebUI/MCP 零重型框架依赖 | 首次自编译需较高配置（已通过 Linux x64 预编译包与 `install` 一键安装缓解） | **采用** |

核心取舍原则：**宁可公开面克制但每一面都内部自洽、经得起多路径交叉验证，也不做“覆盖很多面却互相打架”的假伪装。** Wave 1 的全部 12 个补丁均遵循“未传 `--fp-*` 开关时零副作用”原则，便于做严格对照组回归。

---

## 3. 分层系统架构

```mermaid
flowchart TB
  subgraph UX["1. 控制面与交互入口（跨平台 Python >= 3.11，核心零第三方依赖）"]
    CLI["lensku_browser.py（16 个 CLI 子命令）"]
    UI["src/webui.py + src/webui.html<br/>纯回环本地 WebUI（127.0.0.1:8760）"]
    MCP["src/mcp_server.py + src/human_input.py<br/>13 工具 Stdio JSON-RPC 2.0 MCP 服务"]
    INST["src/installer.py<br/>SHA-256 校验 Linux x64 一键安装器"]
  end

  subgraph CORE["2. 档案、租约与网络层"]
    DP["src/device_profiles.py<br/>6 套设备预设 · --fp-* 生成 · TZ/LANG/LANGUAGE"]
    PS["src/profile_store.py<br/>原子 O_EXCL 租约 · 身份不可变 · 0700/0600"]
    PR["src/proxy_relay.py<br/>Asyncio 回环转发（HTTP Basic + SOCKS5 RFC 1929）<br/>仅 stdin 传凭据 · test_proxy() 探活"]
  end

  subgraph KERNEL["3. Chromium 149.0.7827.200 内核层（12 个纯 BSD 补丁）"]
    BP["Browser 浏览器进程<br/>0002 IPC 开关转发 · 0006 单源 UA-CH"]
    BL["Blink 渲染进程与 Worker<br/>0001 CPU · 0003/0010/0017 Canvas 三路一致<br/>0004/0011 WebGL · 0005/0012 Audio<br/>0007 WebRTC fail-closed · 0008 Headless 尺寸"]
  end

  subgraph VERIFY["4. 零外网本地验证与自动化层"]
    SV["src/self_verify.py 与 src/fingerprint_version.py"]
    DEMO["examples/local-verify/ 与 examples/automation/"]
    LAB["tools/fp-regress.py · golden-snapshot.py · lab-server.py（JA3/JA4）"]
  end

  CLI --> PS
  CLI --> INST
  UI --> PS
  MCP --> PS
  PS --> DP
  PS --> PR
  PS --> BP
  PR -. "127.0.0.1:<随机端口>" .-> BP
  BP --> BL
  BL <--> VERIFY
  MCP -. "CDP + per-seed 拟人输入" .-> BL
```

### 各层职责边界
1. **控制面入口层（`lensku_browser.py` / `src/webui.py` / `src/mcp_server.py` / `src/installer.py`）**：人类 CLI、本地 WebUI 与 AI Agent MCP 共用同一套 Python 档案模型与存储层，不引入 Electron/Tauri 跨语言桥接，杜绝校验逻辑分叉。
2. **档案、租约与网络层（`src/device_profiles.py` / `src/profile_store.py` / `src/proxy_relay.py`）**：纯 Python 标准库实现，零第三方运行时依赖；负责设备预设一致性、环境变量注入、跨平台单实例租约、危险额外参数拦截以及账密代理本地转发。
3. **内核补丁层（`patches/`）**：在 Chromium/Blink 原生生成或读取数据的源头落点，确保浏览器进程、渲染进程、Worker、编码线程与网络层同源一致。
4. **零外网验证层（`src/self_verify.py` / `tools/` / `examples/`）**：全部测试与靶场仅访问 `127.0.0.1`，可在离线或 CI 环境下重复验证隔离性、重启确定性、三路径逐像素一致、黄金快照与 TLS JA3/JA4。

---

## 4. 内核层「单一事实源」一致性设计

反检测中最容易暴露的往往不是单个值，而是**跨层/多路径读出不同结果**。Wave 1 的 12 个补丁围绕 6 条核心一致性链路设计：

### 4.1 Browser → Renderer 开关转发（`0002`）
Chromium 启动渲染进程时会过滤非白名单命令行参数。`patches/0002-forward-fp-switches-to-renderer.patch` 在 `content/browser/renderer_host/render_process_host_impl.cc` 的 `PropagateBrowserCommandLineToRenderer` 白名单中显式转发 10 个 `fp-*` 开关：`fp-hardware-concurrency`、`fp-seed`、`fp-webgl-renderer`、`fp-webgl-vendor`、`fp-platform`、`fp-ua-platform`、`fp-ua-platform-version`、`fp-ua-arch`、`fp-ua-bitness`、`fp-webrtc-policy`。仅浏览器进程消费的可选开关（如 `--fp-ua-full-version`）不转发给渲染进程。

### 4.2 Browser 进程单源 OS / UA / UA-CH（`0006`）
若只在 Blink 渲染进程覆盖 `navigator.userAgentData`，会导致 JS 报出完整高熵值，而 HTTP `Sec-CH-UA-*` 请求头全空（因为上游 Chromium 检测到 `--user-agent` 后会直接早退跳过高熵 hints）。

`patches/0006-os-identity-spoof.patch` 在浏览器进程唯一事实源 `components/embedder_support/user_agent_utils.cc` 收口：
- 传入 `--fp-ua-platform` 即激活完整 UA-CH 模式：跳过 `--user-agent` 早退、在非品牌构建下补齐 `"Google Chrome"` 品牌位（保留上游基于主版本号的 GREASE 确定性洗牌）、统一填充 `platform`/`platform_version`/`architecture`/`bitness`/`full_version`（并固定桌面端 `model=""`、`wow64=false`）。
- 导航请求头、子资源请求头、JS `navigator.userAgentData` 及所有 Worker 全部消费同一份 `UserAgentMetadata`，彻底消除跨层矛盾。
- Blink 侧 `navigator_base.cc` 中的 `GetReducedNavigatorPlatform()` 优先读 `--fp-platform`，否则由 `--fp-ua-platform` 自动派生（`Windows` → `Win32`、`macOS` → `MacIntel`、`Linux` → `Linux x86_64`、`Android` → `Linux armv81`）。

### 4.3 Canvas 三路径逐像素一致（`0003`、`0010`、`0017`）
Canvas 交叉检测会同时对比 `toDataURL()`、`toBlob()` 与 `getImageData()`（含子矩形读取）。设计上同时解决三个经典坑：
1. **位置相关稀疏 `±1` 噪声（替代易被剥离的值键 LSB 噪声）**：旧式 `(v & 0xFE) | bit` 会被 `hash(pixel >> 1)` 一行代码完全剥离还原出宿主真画布。本方案用 `FNV-1a(--fp-seed)` + `SplitMix64(seed ^ px*C1 ^ py*C2)` 按画布绝对坐标选中约 1/32（~3.1%）像素做 `±1` 微扰，抵抗 `pixel >> 1` 与 `& 0xFE` 剥离且肉眼不可见。
2. **通道无关（免疫 RGBA / N32-BGRA 字节序错位）**：`getImageData` 内存布局为 RGBA（字节 0 = R），而 x86 下 `ImageDataBuffer::EncodeImage` 的 Skia N32 缓冲为 BGRA（字节 0 = B）。若把字节索引作为通道号送入哈希，两路会把噪声加到不同颜色通道导致数百像素失配。令同一 `(px, py)` 的三颜色通道共用同一命中位与同符号 `±1`（不动 alpha），天然免疫字节序差异。
3. **绝对坐标寻址 + 关闭主线程 idle 渐进编码**：`0010` 将子矩形原点 `(image_data_rect.x(), image_data_rect.y())` 传入加噪函数，使子矩形 `getImageData` 与整图一致；`0017` 在存在 `--fp-seed` 时关闭主线程 idle 编码（该路径直接读 `peekPixels` 绕过 `EncodeImage`），让 `toBlob` 汇入统一加噪路径，达成 `toBlob ≡ toDataURL ≡ getImageData`。配合 `--disable-accelerated-2d-canvas` 走软件 Skia，实现跨重启确定性。

### 4.4 Audio 时域与频域子域隔离（`0005`、`0012`）
- 两者分别用不同异或常量（`AudioBuffer` 为 `0x00A0D1051C0FFEEEULL`，`RealtimeAnalyser` 为 `0x00F7E9A1B3C5D701ULL`）派生独立 PRNG 子域，避免与 Canvas 共用序列。
- `0005` 仅在 JS 绑定入口 `getChannelData(2参)` 与 `copyFromChannel` 触发原地幂等 `±1e-3` 相对微扰（`fp_noise_applied_` 防止多次读取叠加），不触碰内部渲染管线调用的 1 参版本。
- `0012` 刻意在**读出点**（`GetFloatFrequencyData` / `GetByteFrequencyData`）施加微扰，而不是在 `DoFFTAnalysis()` 中改写带帧间平滑反馈的 `magnitude_buffer_`，避免噪声随帧累积漂移，同时保证 float/byte 两条频域路径完全一致。

### 4.5 WebRTC Fail-Closed（`0007`）与 Headless 窗口尺寸（`0008`）
- `0007` 在渲染进程 `PeerConnectionDependencyFactory::CreatePortAllocator` 直接读取 `--fp-webrtc-policy`；除 `default_public_interface_only` 外，任何未知或空值一律 fail-closed 落入 `kDisableNonProxiedUdp`，与上层 `DeviceProfile` 白名单形成双保险。
- `0008` 修复无头模式下 `RootWindowRect` 为 `0x0` 导致的 `window.outerWidth/outerHeight === 0` 暴露：当尺寸为 0 时优先回退至顶层 `LocalFrame` 的 `innerWidth`/`innerHeight`（子框架读取亦与顶层浏览器窗口保持语义一致）。

### 4.6 TLS / JA4 对齐（`--disable-field-trial-config`）
非官方构建（`is_official_build = false`）默认会套用 `testing/variations/fieldtrial_testing_config.json`，开启一批正式版 Chrome 未启用的实验开关并改变 TLS ClientHello 扩展集合（JA4）。`DeviceProfile.to_chrome_args()` 默认自动附加 `--disable-field-trial-config`，使非官方构建的 TLS 与 JS 表面对齐标准发行版。

---

## 5. 控制面架构与安全模型

### 5.1 跨平台 Profile Store（`src/profile_store.py`）
- **数据目录（`LENSKU_BROWSER_HOME`，默认 `~/.lensku-browser`）**：
  - `profiles/<name>.json`：设备身份与运行配置（POSIX 下强制 `0600`，`mkstemp` + `fsync` + `os.replace` 原子写入）
  - `udd/<name>/`：独立 `user-data-dir`（Cookie / LocalStorage / IndexedDB，删除档案默认保留，传 `--remove-udd` 才清理）
  - `run/<name>.json`：运行租约（`pid`、`port`、`started_at`，带认证代理时额外记录 `relay_pid`、`relay_port`）
  - `bin/`：预编译二进制自动探测与安装目录（`~/.lensku-browser/bin/chrome`）
- **原子单实例租约**：`_acquire_lease()` 通过 `os.open(..., O_CREAT | O_EXCL | O_WRONLY)` 先写入 `{"pid": 0, "starting": true}` 占位锁再拉起进程，从文件系统层面杜绝并发双击或并发脚本把同一 UDD 写坏。判活与停机按系统适配：Linux 检查 `/proc/<pid>/stat`（排除僵尸进程）并校验 `/proc/<pid>/cmdline` 中的 `--user-data-dir`；macOS 使用 `os.kill(pid, 0)` + `ps`；Windows 使用 `ctypes` `OpenProcess` + `GetExitCodeProcess(STILL_ACTIVE)` 与 `taskkill /PID <pid> /T`。
- **身份字段不可变 vs 运行态可变**：`update()` 仅允许修改 `proxy`、`webrtc_policy`、`timezone`、`accept_lang` 四项；硬件与 OS 身份字段（`os`、`user_agent`、`webgl_renderer`、`hardware_concurrency`、`seed`、`fp_version` 等）一律不可就地篡改。
- **危险额外参数拦截（`_FORBIDDEN_EXTRA`）**：`--` 后的额外参数归一化单/双横线后做 21 类前缀拦截，防止绕过档案覆盖指纹、代理、语言、特性集、扩展、CDP 或 `--no-sandbox`；默认开启 Chromium 沙箱。

### 5.2 仅 stdin 传凭据的本地认证代理转发器（`src/proxy_relay.py`）
针对 Chromium `--proxy-server` 遇到 `user:pass@` 会静默直连的问题，当档案配置了带账密的 `http(s)://` 或 `socks5(h)://` 代理时：
1. `profile_store._start_proxy_relay()` 拉起独立子进程 `src/proxy_relay.py`，通过 **stdin 单行 JSON** 写入上游代理地址后立刻关闭 stdin——账号密码**绝不出现在命令行参数与 `/proc/<pid>/cmdline` 中**。
2. 转发器纯标准库 `asyncio` 实现，仅监听 `127.0.0.1:0` 随机回环端口，stdout 回传本地无鉴权地址喂给 Chromium。
3. HTTP/HTTPS 上游同时支持 `CONNECT` 隧道与明文 HTTP 请求注入 `Proxy-Authorization: Basic`；SOCKS5/SOCKS5h 上游完成 RFC 1929 账密协商后原样透传客户端请求（保留 `ATYP=0x03` 域名以支持远端 DNS 防泄漏）。
4. **Fail-Closed 生命周期**：转发器启动失败直接中止 `launch()`（绝不回退直连）；租约记录 `relay_pid`，`stop()` 或浏览器异常退出后被 `running()` 自动回收。

### 5.3 本地回环 WebUI 安全模型（`src/webui.py` / `src/webui.html`）
WebUI 无登录鉴权却具备启停浏览器与管理档案的本地副作用，因此执行严格纵深防御：
- **硬性仅绑定 `127.0.0.1`**：刻意不提供 `--host` 参数，避免误绑 `0.0.0.0` 暴露到局域网/公网。
- **三重跨站与 DNS Rebinding 防护（`_check_origin`）**：HTML 页面与 `/api/*` 一视同仁：校验 `Host` 必须为本机回环加精确端口、`Origin`（若有）必须同源、`Sec-Fetch-Site`（若有）必须为 `same-origin` 或 `none`。
- **XSS 与凭据脱敏**：前端所有动态字段经 `esc()` 转义；后端 `_safe_view()` 与 `/args` 响应默认将代理密码脱敏为 `user:***@host:port`。

### 5.4 一键安装器安全边界（`src/installer.py`）
`lensku_browser.py install` 零第三方依赖完成 Linux x64 预编译包下载、SHA-256 摘要强校验、防 tar 路径穿越 / 特殊设备节点 / 越界软硬链接的安全解压，以及带失败回滚备份的原子目录切换。

### 5.5 13 工具 MCP 服务器与 per-seed 拟人输入（`src/mcp_server.py` / `src/human_input.py`）
- **零 MCP SDK 的 stdio JSON-RPC 2.0**：直接实现 `2025-06-18` 协议，档案管理与代理探活零第三方依赖，仅在调用实时 CDP 页面工具时延迟导入 `websocket-client`；业务错误以 `isError: true` 工具结果返回，便于 Agent 自主纠错。
- **与 `chrome-devtools` MCP 的读写分工**：同一 CDP 端口支持多客户端并行连接——读操作（DOM 快照、截图、控制台、网络面板）交给 `chrome-devtools` MCP，隔离档案生命周期、代理测通、身份自证与拟人写操作（`human_click` / `human_type` / `human_type_ime` / `human_scroll` / `human_press_key`）交给 `lensku-browser` MCP。
- **per-seed 行为身份（`BehaviorTraits.from_seed(seed)`）**：参考 Dhakal et al. (CHI 2018, 16.8 万人 1.36 亿次击键统计)，按档案 `seed` 确定性派生鼠标轮询率（125/500/1000 Hz）、按键停留/三段重尾间隔、过冲回调概率与抖动系数，并补齐 `force=0.5` 与完整键盘 `code`/`windowsVirtualKeyCode`，做到跨档案各异、同档案跨会话稳定。

---

## 6. 开源许可与合规打包管线

- **仓库许可**：全部原创脚本、Python 模块、WebUI、MCP 服务、测试与文档适用 **Apache License 2.0**（[`LICENSE`](../LICENSE) + [`NOTICE`](../NOTICE)）；`patches/` 沿用各自上游文件的 **BSD-2-Clause / BSD-3-Clause**（[`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)）。
- **构建与打包合规门禁（`scripts/build.sh` / `scripts/package-release.sh`）**：
  - `is_chrome_branded = false`（非品牌 Chromium 构建，规避 Google Chrome 商标风险）。
  - 默认 `proprietary_codecs = false`、`ffmpeg_branding = "Chromium"`（仅自由编解码器 VP8/VP9/AV1/Opus/Vorbis；个人本地自编译可显式设 `ENABLE_PROPRIETARY_CODECS=1`）。
  - `enable_widevine = false`（绝不包含或再分发 Widevine CDM）。
  - **LGPL FFmpeg 重新链接合规**：自编译默认 `is_component_build = true`；公开预编译包使用 `is_component_build = false` + `is_component_ffmpeg = true`，保持单体 `chrome` 的同时保留动态链接 `libffmpeg.so`。
  - `scripts/package-release.sh` 打包前强校验 `args.gn` 三项合规开关，自动打入 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`，并生成仅含文件名的 `.sha256` 校验文件。

---

## 7. 安全边界与诚实限制

- **`self_verify` 验证的是“内部自洽”，不是“绝对隐身”**：通过全部自检意味着 Wave 1 覆盖面之间没有自相矛盾，不代表对任意第三方风控不可检测。
- **Canvas 噪声残余**：位置相关稀疏 `±1` 噪声能抵抗 `pixel >> 1` 剥离并保证三路径逐像素一致，但对 `getImageData → putImageData → 再读` 往返不再幂等，也无法阻止针对纯色区域的粗粒度中值/感知哈希还原。
- **平台运行时边界**：CLI、WebUI、代理转发、检测靶场与 MCP 服务均为全平台（**Linux / macOS / Windows**）；预编译二进制（`lensku_browser.py install`）目前提供 **Linux x64**（原生 Linux、WSL2 或 Docker）。
- **Lensku 生态协作边界**：
  - 引擎级 JS/WebIDL/网络观测 → `milesqi88/lensku-lab`
  - Babel JS AST 反混淆与等价验证 → `milesqi88/lensku-ast`
  - 离线 Node.js 浏览器环境复现 → `milesqi88/lensku-runtime`
