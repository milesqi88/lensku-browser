# Lensku Browser（第一波 / Wave 1）

**基于 Chromium 149 源码的反检测补丁集、多开档案管理器与本地自测验证套件（Source Available）**

[English](README.md) · [项目官网](https://lensku.com/browser/) · [许可说明](https://lensku.com/license/) · 商业与组织授权联系：`hi@milesqi.com`

> **Source Available 声明（非 OSI 开源协议）**  
> Lensku Browser 原创脚本、Python Profile Manager、验证工具与文档适用 **Lensku Personal Use License 1.0**（[LICENSE](LICENSE)）：个人非商业免费使用；任何组织使用、商业用途及独立/修改版对外分发须事先获得书面授权（`hi@milesqi.com`）。  
> `patches/` 目录下修改上游 Chromium / Blink 的补丁文件各自沿用被修改上游文件的原开源许可（**BSD-2-Clause** / **BSD-3-Clause**，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)）。  
> Lensku Browser 为独立项目，与 Google LLC 或 Google Chrome **无任何隶属、背书或赞助关系**。

---

## 项目简介

Lensku Browser 将最小化的 Chromium 源码级反检测补丁集（`patches/`）与零外部依赖的 Python 设备档案模型（`src/device_profiles.py`）、单实例租约管理器（`lensku_browser.py` / `src/profile_store.py`）结合在一起。

本仓库**不包含** 47 GB 的 Chromium 上游源码，仅版本控制补丁、构建脚本、多开管理工具与零外网依赖的本地验收套件：

- **锁定上游 Chromium 版本**：`149.0.7827.200`（Linux Stable / x64）
- **当前支持平台（Wave 1）**：Linux x64（从源码自行编译；Wave 1 不提供预编译安装包）
- **当前公开阶段**：**第一波（Wave 1）**——12 个纯 BSD 补丁（0 LGPL 文件）、零外网依赖本地验收

---

## 第一波（Wave 1）已包含范围

### 1. 内核补丁集（`patches/` —— 12 个纯 BSD-2 / BSD-3 补丁）

| 补丁文件 | 覆盖面 | 能力说明 |
|---|---|---|
| `0001-fake-hardware-concurrency.patch` | `navigator.hardwareConcurrency` | 按 `--fp-hardware-concurrency=N` 伪造逻辑核心数，主线程与 Worker 一致 |
| `0002-forward-fp-switches-to-renderer.patch` | 渲染进程开关转发 | 将 `--fp-*` 命令行参数从浏览器进程转发给 Blink 渲染进程 |
| `0003-canvas-fingerprint-noise.patch` | Canvas `toDataURL` / `EncodeImage` | 位置相关稀疏 `±1` 种子噪声（通道无关，抵抗 `pixel >> 1` 剥离） |
| `0004-webgl-renderer-vendor.patch` | WebGL 显卡字符串 | 通过 `--fp-webgl-vendor` / `--fp-webgl-renderer` 伪造 `UNMASKED_VENDOR/RENDERER` |
| `0005-audio-fingerprint-noise.patch` | `AudioBuffer` | 基于种子的幂等微扰，`getChannelData` 与 `copyFromChannel` 两路一致 |
| `0006-os-identity-spoof.patch` | OS / UA / UA-CH | 浏览器进程单一来源伪装 HTTP `Sec-CH-UA*` 头、JS `navigator.userAgentData` 与 `navigator.platform` |
| `0007-webrtc-force-policy.patch` | WebRTC ICE | 源码级 fail-closed 强制 `--fp-webrtc-policy`，防止非代理 UDP 暴露公网 IP |
| `0008-headless-outerwindow-size.patch` | Headless 窗口尺寸 | 修复无头模式下 `window.outerWidth / outerHeight === 0`（回退顶层窗口 inner 尺寸） |
| `0010-getimagedata-noise.patch` | Canvas `getImageData` | 绝对坐标寻址噪声，与 `toDataURL` 逐像素一致（含子矩形读取） |
| `0011-webgl-readpixels-noise.patch` | WebGL `readPixels` | RGBA8 像素回读位置相关稀疏 `±1` 噪声，对齐帧缓冲坐标 |
| `0012-analyser-frequency-noise.patch` | `AnalyserNode` | 频域读取加噪，`getFloatFrequencyData` 与 `getByteFrequencyData` 自洽 |
| `0017-canvas-toblob-noise.patch` | Canvas `toBlob` | 主线程 `toBlob` 走种子加噪路径，保证 `toBlob` ≡ `toDataURL` ≡ `getImageData` |

### 2. Profile Manager 与本地验证套件

- **`lensku_browser.py`** 与 **`src/profile_store.py`**：多开档案管理 CLI（`presets` / `create` / `list` / `show` / `launch` / `ps` / `selfcheck` / `stop` / `delete`），内置原子 `O_EXCL` 单实例租约、`0700/0600` 权限收敛、不可变身份字段保护以及代理串防静默直连校验（拒绝 `user:pass@` 内嵌凭据）。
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

## 快速开始

### 1. 拉取 Chromium `149.0.7827.200`、应用补丁并编译

```bash
# 1. 拉取并锁定 Chromium 149.0.7827.200（约 47 GB 磁盘；可选 PROXY=http://...）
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

`src/device_profiles.py` 仅依赖 Python 标准库；运行回归测试与 `selfcheck` 时安装可选依赖：

```bash
uv sync
```

### 3. 运行 3 分钟本地验收示例（零外部网络）

```bash
export LENSKU_BROWSER_BIN=~/chromium/src/out/Default/chrome

# 无头模式验证（CPU、HTTP+JS UA-CH、Worker、Canvas 三路径、Audio、重启确定性）
uv run python3 examples/local-verify/run_demo.py

# 有头模式验证（额外覆盖真机 GPU WebGL 显卡字符串与 readPixels）
uv run python3 examples/local-verify/run_demo.py --headed
```

### 4. 管理多开设备档案

```bash
python3 lensku_browser.py presets
python3 lensku_browser.py create acc01 --preset win-nvidia-rtx3060 --timezone America/New_York --lang en-US,en
python3 lensku_browser.py show acc01
python3 lensku_browser.py launch acc01 --debug-port 9222
uv run python3 lensku_browser.py selfcheck --name acc01 --debug-port 9222
python3 lensku_browser.py stop acc01
```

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

## 许可与商业授权

- **许可证**：[Lensku Personal Use License 1.0](LICENSE)（**Source Available**，非 OSI 开源）。
- **上游与第三方声明**：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **商业 / 组织 / 独立分发授权**：请联系 `hi@milesqi.com` 或访问 [https://lensku.com/license/](https://lensku.com/license/)。

---

## 开发说明

本项目的架构设计、补丁方案与发布决策均由作者主导，开发与文档过程中采用 AI 辅助工程协作，所有变更均经过真实 Chromium 编译与自动化回归测试验证。
