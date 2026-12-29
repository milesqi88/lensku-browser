# Lensku Browser（第一波 / Wave 1）

**基于 Chromium 149 源码的反检测补丁集、多开档案管理器与本地自测验证套件（Source Available）**

[![CI](https://github.com/milesqi88/lensku-browser/actions/workflows/ci.yml/badge.svg)](https://github.com/milesqi88/lensku-browser/actions/workflows/ci.yml)

[English](README.md) · [项目官网](https://lensku.com/browser/) · [更新日志](CHANGELOG.md) · [安全策略](SECURITY.md) · [许可说明](https://lensku.com/license/) · 商业授权联系：`hi@milesqi.com`

> **Source Available 声明（非 OSI 开源协议）**  
> Lensku Browser 原创脚本、Python Profile Manager、验证工具与文档适用 **Lensku Personal Use License 1.0**（[LICENSE](LICENSE)）：个人非商业免费使用；任何组织使用、商业用途及独立/修改版对外分发须事先获得书面授权（`hi@milesqi.com`）。  
> `patches/` 目录下修改上游 Chromium / Blink 的补丁文件各自沿用被修改上游文件的原开源许可（**BSD-2-Clause** / **BSD-3-Clause**，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。  
> Lensku Browser 为独立项目，与 Google LLC 或 Google Chrome **无任何隶属、背书或赞助关系**。

---

## 项目简介

Lensku Browser 将最小化的 Chromium 源码级反检测补丁集（`patches/`）与零外部依赖的 Python 设备档案模型（`src/device_profiles.py`）、单实例租约管理器（`lensku_browser.py` / `src/profile_store.py`）结合在一起。

为什么选择源码级补丁，而不是 JS 注入脚本或黑盒 Fork：
- **单一来源同源一致**：HTTP `Sec-CH-UA*` 请求头、JS `navigator.userAgentData`、`navigator.platform`、Web Worker、Canvas 三路径（`toDataURL` ≡ `getImageData` ≡ `toBlob`）、WebGL、Audio 与 WebRTC ICE 均在 Chromium/Blink 内核层统一生效，不篡改 JS 原型链。
- **极简、可审计**：本仓库**不包含** 47 GB 的 Chromium 上游源码，仅版本控制 12 个纯 BSD 补丁、构建脚本、多开管理工具与零外网依赖的本地验收套件。
- **确定性与自证闭环**：单档案种子跨重启保持确定性输出，并通过 `tools/fp-regress.py` 与 `tools/golden-snapshot.py` 守护指纹漂移。

Wave 1 基本规格：
- **锁定上游 Chromium 版本**：`149.0.7827.200`（Linux Stable / x64）
- **当前支持平台（Wave 1）**：Linux x64（推荐 Ubuntu 22.04 / 24.04；从源码自行编译，Wave 1 不提供预编译安装包）
- **当前公开阶段**：**第一波（Wave 1 / `v0.1.0`）**——12 个纯 BSD 补丁（0 LGPL 文件）、零外网依赖本地验收

```mermaid
flowchart LR
  CLI["lensku_browser.py<br/>多开管理 + 单实例租约"] --> DP["src/device_profiles.py<br/>纯标准库预设 + --fp-* 参数"]
  DP --> BP["Chromium 149 浏览器进程<br/>0002 开关转发 · 0006 UA-CH"]
  BP --> BL["Blink 渲染进程与 Worker<br/>0001 CPU · 0003/0010/0017 Canvas<br/>0004/0011 WebGL · 0005/0012 Audio<br/>0007 WebRTC · 0008 Headless"]
  BL --> VER["零外网本地验证套件<br/>examples/local-verify · fp-regress<br/>golden-snapshot · lab-server (JA4)"]
```

---

## 第一波（Wave 1）已包含范围

### 1. 内核补丁集（`patches/` —— 12 个纯 BSD-2 / BSD-3 补丁）

> 补丁文件名保留了内部原始编号（`0009`、`0013`–`0016` 预留给 Wave 2/3 路线图项），Wave 1 已完整包含下表全部 12 个纯 BSD 补丁，并非漏传。

| 补丁文件 | 覆盖面 | 能力说明 |
|---|---|---|
| [`0001-fake-hardware-concurrency.patch`](patches/0001-fake-hardware-concurrency.patch) | `navigator.hardwareConcurrency` | 按 `--fp-hardware-concurrency=N` 伪造逻辑核心数，主线程与 Worker 一致 |
| [`0002-forward-fp-switches-to-renderer.patch`](patches/0002-forward-fp-switches-to-renderer.patch) | 渲染进程开关转发 | 将 `--fp-*` 命令行参数从浏览器进程转发给 Blink 渲染进程 |
| [`0003-canvas-fingerprint-noise.patch`](patches/0003-canvas-fingerprint-noise.patch) | Canvas `toDataURL` / `EncodeImage` | 位置相关稀疏 `±1` 种子噪声（通道无关，抵抗 `pixel >> 1` 剥离） |
| [`0004-webgl-renderer-vendor.patch`](patches/0004-webgl-renderer-vendor.patch) | WebGL 显卡字符串 | 通过 `--fp-webgl-vendor` / `--fp-webgl-renderer` 伪造 `UNMASKED_VENDOR/RENDERER` |
| [`0005-audio-fingerprint-noise.patch`](patches/0005-audio-fingerprint-noise.patch) | `AudioBuffer` | 基于种子的幂等微扰，`getChannelData` 与 `copyFromChannel` 两路一致 |
| [`0006-os-identity-spoof.patch`](patches/0006-os-identity-spoof.patch) | OS / UA / UA-CH | 浏览器进程单一来源伪装 HTTP `Sec-CH-UA*` 头、JS `navigator.userAgentData` 与 `navigator.platform` |
| [`0007-webrtc-force-policy.patch`](patches/0007-webrtc-force-policy.patch) | WebRTC ICE | 源码级 fail-closed 强制 `--fp-webrtc-policy`，防止非代理 UDP 暴露公网 IP |
| [`0008-headless-outerwindow-size.patch`](patches/0008-headless-outerwindow-size.patch) | Headless 窗口尺寸 | 修复无头模式下 `window.outerWidth / outerHeight === 0`（回退顶层窗口 inner 尺寸） |
| [`0010-getimagedata-noise.patch`](patches/0010-getimagedata-noise.patch) | Canvas `getImageData` | 绝对坐标寻址噪声，与 `toDataURL` 逐像素一致（含子矩形读取） |
| [`0011-webgl-readpixels-noise.patch`](patches/0011-webgl-readpixels-noise.patch) | WebGL `readPixels` | RGBA8 像素回读位置相关稀疏 `±1` 噪声，对齐帧缓冲坐标 |
| [`0012-analyser-frequency-noise.patch`](patches/0012-analyser-frequency-noise.patch) | `AnalyserNode` | 频域读取加噪，`getFloatFrequencyData` 与 `getByteFrequencyData` 自洽 |
| [`0017-canvas-toblob-noise.patch`](patches/0017-canvas-toblob-noise.patch) | Canvas `toBlob` | 主线程 `toBlob` 走种子加噪路径，保证 `toBlob` ≡ `toDataURL` ≡ `getImageData` |

### 2. Profile Manager 与本地验证套件

- **`lensku_browser.py`** 与 **`src/profile_store.py`**：多开档案管理 CLI（`presets` / `create` / `list` / `show` / `update` / `launch` / `ps` / `selfcheck` / `stop` / `delete`），内置原子 `O_EXCL` 单实例租约、`0700/0600` 权限收敛、不可变身份字段保护以及代理串防静默直连校验（拒绝 `user:pass@` 内嵌凭据）。
- **`src/device_profiles.py`**：纯 Python 标准库设备预设（6 套 Windows/macOS 预设），自动附加 `--disable-field-trial-config`，避免非官方构建因加载 `fieldtrial_testing_config.json` 导致 TLS（JA4）与 JS API 表面偏移。
- **`src/fingerprint_version.py`** 与 **`tools/golden-snapshot.py`**：可机检的指纹算法版本契约与黄金快照守护。
- **`src/self_verify.py`**：面向运行中实例的 CDP 内部一致性自证。
- **`examples/local-verify/`**：不依赖任何外部网站的 3 分钟本地双 Profile 验收示例。
- **`tools/fp-regress.py`**、**`tools/lab-server.py`**、**`tools/detection-lab.html`**：Wave 1 自动化回归测试套件与本地 HTTPS + TLS JA3/JA4 检测靶场。

---

## 分批公开路线图（Wave 1 未包含项）

| 批次 | 计划内容 | 状态 |
|---|---|---|
| **Wave 1** | 12 个纯 BSD 核心补丁 + Profile Manager + 构建脚手架 + 3 分钟本地验收示例（纯源码） | **已发布** |
| **Wave 2** | Screen 几何与媒体查询伪装（含独立 LGPL 拆分的 `mouse_event.cc`）、字体枚举守卫与 OFL 优先字体脚本、Geolocation / Speech 语音目录、WebGL 能力矩阵（D3D11/Metal）、`mediaDevices` 被动安全合成、拟人输入驱动、本地 WebUI 与 MCP 服务器 | 规划中 |
| **Wave 3** | Windows D3D12 / Apple Silicon / Intel Mac 全平台 WebGPU 适配器伪装与预编译分发链路（Wave 1 不对预编译包作发布时间承诺） | 规划中 |

---

## 无需编译，1 分钟直接体验

在下载 47 GB Chromium 源码之前，你可以先零依赖体验设备预设、纯 Python 单元测试，以及内置的本地 HTTPS + TLS JA3/JA4 检测靶场：

```bash
# 1. 查看内置设备预设（任意系统可用，Python >= 3.11，零第三方依赖）
python3 lensku_browser.py presets

# 2. 运行纯 Python 断言测试（无需 Chromium 二进制与第三方依赖）
python3 tools/fp-regress.py --only self_verify profile_integrity

# 3. 启动本地 HTTPS + TLS JA3/JA4 + JS 指纹检测靶场（需要本机有 openssl）
python3 tools/lab-server.py
# 启动后用你现有的任意浏览器访问 https://127.0.0.1:8443/（以及 /dashboard）查看实时 JA3/JA4 与 JS 面板
```

---

## 快速开始（完整 Linux x64 源码构建）

### 环境要求

- **操作系统**：Ubuntu 22.04 / 24.04 x64（Debian 系 Linux x64 或 WSL2；上游 `install-build-deps.sh` 面向 Debian/Ubuntu）
- **可用磁盘**：建议 **80–100 GB**（浅克隆源码约 47 GB + `out/Default` 编译产物）
- **内存**：推荐 **32 GB RAM**（16 GB 需配置充足 swap，避免链接阶段 OOM）
- **基础工具**：`git`、`python3`（>= 3.11）、`curl`、`sudo`（首次安装构建依赖）、`openssl`（运行 `tools/lab-server.py` 时需要）

### 1. 拉取 Chromium `149.0.7827.200`、应用补丁并编译

```bash
# 1. 拉取并锁定 Chromium 149.0.7827.200（可选 PROXY=http://...）
bash scripts/pull-chromium.sh

# 2. 按序应用 Wave 1 的 12 个纯 BSD 补丁
bash scripts/apply-patches.sh ~/chromium/src

# 3. 编译（默认自由编解码器、不启用 Widevine）
bash scripts/build.sh ~/chromium/src
```

> **构建与运行注意事项**：
> - `scripts/build.sh` 默认关闭专有编码（`proprietary_codecs=false`、`ffmpeg_branding="Chromium"`、`enable_widevine=false`）。若个人自编译需要 H.264/AAC，可通过 `ENABLE_PROPRIETARY_CODECS=1` 自行开启并自行承担相应专利合规责任；Widevine CDM 严禁随发行包再分发。
> - 非官方构建启动时务必保留 `--disable-field-trial-config`（`DeviceProfile.to_chrome_args()` 已自动附加），否则会加载实验配置导致 TLS JA4 与 JS API 表面与正式版不一致。

### 2. 安装可选 Python 验证工具依赖

`src/device_profiles.py` 仅依赖 Python 标准库；运行完整 CDP 回归测试与 `selfcheck` 时，可用 `uv` 或标准 `venv + pip` 安装可选依赖：

```bash
# 方式 A：使用 uv
uv sync

# 方式 B：使用标准 Python venv + pip（同时注册 `lensku-browser` 命令行入口）
python3 -m venv .venv
.venv/bin/pip install -e .
```

### 3. 运行 3 分钟本地验收示例（零外部网络）

```bash
export LENSKU_BROWSER_BIN=~/chromium/src/out/Default/chrome

# 无头模式验证（CPU、HTTP+JS UA-CH、Worker、Canvas 三路径、Audio、重启确定性）
uv run python3 examples/local-verify/run_demo.py

# 有头模式验证（额外覆盖真机 GPU WebGL 显卡字符串与 readPixels）
uv run python3 examples/local-verify/run_demo.py --headed
```

<details>
<summary>真实终端验收输出示例（Chromium 149.0.7827.200，Linux x64 —— 19/19 演示断言 + 48/48 回归）</summary>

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

# tools/fp-regress.py（全部 10 组）
ALL PASSED (48 checks)
```

</details>

### 4. 管理多开设备档案

```bash
python3 lensku_browser.py presets
python3 lensku_browser.py create acc01 --preset win-nvidia-rtx3060 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py show acc01
python3 lensku_browser.py update acc01 --proxy socks5://127.0.0.1:1080 --timezone Europe/London
python3 lensku_browser.py launch acc01 --debug-port 9222
uv run python3 lensku_browser.py selfcheck --name acc01 --debug-port 9222
python3 lensku_browser.py stop acc01
```

通过 `--debug-port <port>` 启动后，会在 `http://127.0.0.1:<port>` 暴露标准 Chrome DevTools Protocol (CDP) 接口，供外部 CDP 客户端或自动化驱动接管。

### 5. 运行 Wave 1 回归测试与黄金快照比对

```bash
uv run python3 tools/fp-regress.py
uv run python3 tools/golden-snapshot.py
```

环境变量：
- `LENSKU_BROWSER_BIN`：编译产出的 `chrome` 二进制路径（默认 `~/chromium/src/out/Default/chrome`）
- `LENSKU_BROWSER_HOME`：档案 / UDD / 租约根目录（默认 `~/.lensku-browser`）
- `LENSKU_BROWSER_DEBUG_PORT`：`selfcheck` 默认 CDP 端口（默认 `9222`）

---

## 常见问题（FAQ）

- **为什么补丁编号不连续（`0001`–`0008`、`0010`–`0012`、`0017`）？**  
  保留内部编号是为了后续 Wave 2 / Wave 3 补丁按序合入时不破坏既有编号，Wave 1 的 12 个纯 BSD 补丁完整无缺。
- **为什么 Wave 1 仅提供 Linux x64 源码构建？**  
  Wave 1 先确保最小补丁集、许可边界与本地验证链路透明可审计；跨平台能力与预编译分发链路规划在 Wave 2 / Wave 3。
- **`tools/lab-server.py` 如何在无代理的情况下拿到 TLS JA3/JA4？**  
  在把连接交给 Python `ssl.SSLContext` 握手之前，通过 `socket.MSG_PEEK` 直接窥视原始 TLS `ClientHello` 报文并实时计算 JA3/JA4。

---

## 许可与商业授权

- **许可证**：[Lensku Personal Use License 1.0](LICENSE)（**Source Available**，非 OSI 开源）。
- **上游与第三方声明**：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **商业 / 组织 / 独立分发授权**：请联系 `hi@milesqi.com` 或访问 [https://lensku.com/license/](https://lensku.com/license/)。

---

## 开发说明

本项目包含 AI 辅助开发。所有变更均经过真实 Chromium 编译与自动化测试验证。
