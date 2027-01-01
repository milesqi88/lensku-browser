# Lensku Browser — CLI、WebUI、代理转发、自动化与 13 工具 MCP 手册

> **Lensku Browser**（`v0.2.x`，Apache License 2.0）完整中文操作与集成手册。
> 配套文档：[`cli-webui-and-mcp.md`](cli-webui-and-mcp.md) · [`architecture.zh-CN.md`](architecture.zh-CN.md) · [`patches-and-fingerprints.zh-CN.md`](patches-and-fingerprints.zh-CN.md) · [`ai-reference.md`](ai-reference.md)。

---

## 1. 安装与运行环境

### 1.1 Linux x64 / WSL2 免编译一键安装（推荐）

```bash
git clone https://github.com/milesqi88/lensku-browser.git
cd lensku-browser

# 1. 环境诊断与二进制自动探测
python3 lensku_browser.py doctor --json

# 2. 自动下载、校验 SHA-256 并解压预编译 Chromium 149 至 ~/.lensku-browser/bin/
python3 lensku_browser.py install

# 3. （可选）安装 CDP 验证依赖（websocket-client、pillow）并注册 lensku-browser 命令
uv sync
# 或使用标准虚拟环境：
# python3 -m venv .venv && .venv/bin/pip install -e .
```

### 1.2 Docker / WSL2 一键启动（Linux / macOS / Windows）

```bash
# 构建包含 Python 3.12 + Chromium Linux 运行时库 + CLI/WebUI 的容器
docker compose up --build
# 在宿主机浏览器打开 http://127.0.0.1:8760/
```

- `docker-compose.yml` 采用 `network_mode: host` 与 `shm_size: "2gb"`，保持 WebUI（`127.0.0.1:8760`）与 CDP（`127.0.0.1:9222`）仅监听本机回环。
- 将解压后的 Linux x64 预编译包挂载到容器 `/opt/lensku-browser:ro` 即可在容器内直接启动浏览器。
- 国内网络加速镜像构建：`docker build --build-arg APT_MIRROR=mirrors.ustc.edu.cn -t lensku-browser:local .`

### 1.3 Windows 双击启动脚本
Windows 原生即可运行全套档案 CRUD、WebUI、`test-proxy`、账密代理转发、检测靶场与 13 工具 MCP：
- [`scripts/start-webui.bat`](../scripts/start-webui.bat) — 自动探测 `.venv`、`py -3` 或 `python`，一键打开本地 WebUI。
- [`scripts/start-lab.bat`](../scripts/start-lab.bat) — 自动探测系统与 Git for Windows 的 `openssl.exe`，未找到时自动降级 `tools/lab-server.py --http`。

---

## 2. 全量 16 个 CLI 子命令参考

可通过 `python3 lensku_browser.py <子命令>` 或安装后的 `lensku-browser <子命令>` 调用。

### 环境变量
| 变量名 | 默认值 | 说明 |
|---|---|---|
| `LENSKU_BROWSER_BIN` | 自动探测（`~/.lensku-browser/bin/chrome` → `./dist/lensku-browser/chrome` → `~/chromium/src/out/Default/chrome`） | 显式指定 Chromium 可执行文件路径 |
| `LENSKU_BROWSER_HOME` | `~/.lensku-browser` | 档案（`profiles/`）、登录态（`udd/`）、租约（`run/`）与 `bin/` 根目录 |
| `LENSKU_BROWSER_DEBUG_PORT` | `9222` | `selfcheck` 默认 CDP 端口 |
| `LENSKU_MCP_PORT` | `9222` | `mcp` 服务器默认 CDP 端口 |
| `HOST` / `PORT` / `LENSKU_LAB_CERT` / `LENSKU_LAB_KEY` | `127.0.0.1` / `8443` / `tools/_lab_cert.crt` / `tools/_lab_key.key` | `lab` / `tools/lab-server.py` 默认绑定与证书路径 |

### 子命令速查表

| 子命令 | 用法 | 说明 |
|---|---|---|
| `doctor` | `lensku_browser.py doctor [--json]` | 检查 Python >= 3.11、OS/架构、宿主机时区、数据目录、二进制探测及 `websocket-client`/`pillow`/`openssl` 状态 |
| `install` | `lensku_browser.py install [--version latest\|v0.2.1] [--dest DIR] [--force] [--dry-run] [--json]` | 下载官方 Linux x64 发行包并强校验 SHA-256 后原子解压安装 |
| `webui` | `lensku_browser.py webui [--port 8760] [--open]` | 启动仅监听 `127.0.0.1` 的本地可视化档案管理面板 |
| `mcp` | `lensku_browser.py mcp` | 启动零 MCP SDK 依赖的 stdio JSON-RPC 2.0 服务器（13 工具） |
| `lab` | `lensku_browser.py lab [--host 127.0.0.1] [--port 8443] [--http] [--cert P] [--key P]` | 启动本地 HTTPS JA3/JA4 + 88 项 JS 检测靶场（`--http` 免 OpenSSL 跑 JS 检查） |
| `test-proxy` | `lensku_browser.py test-proxy <档案名\|代理URL> [--dest example.com:443] [--timeout 8] [--json]` | 实测代理连通性、鉴权（HTTP 407 / SOCKS5 RFC 1929）与建链延迟；密码自动脱敏；成功退出 `0`，失败退出 `1` |
| `presets` | `lensku_browser.py presets` | 列出全部 6 套内置设备预设 |
| `create` | `lensku_browser.py create <name> --preset <id> [--proxy URL] [--timezone IANA] [--lang STR] [--force]` | 生成随机 16 位十六进制 `seed` 与 `fp_version=1` 的新档案；`--force` 在停止状态下轮换 seed 并保留 `udd/<name>` |
| `list` | `lensku_browser.py list` | 列出所有档案、预设、核心数、租约状态（`pid N`/`idle`）、告警数与脱敏代理 |
| `show` | `lensku_browser.py show <name> [--reveal-proxy]` | 打印档案 JSON 与解析后的 Chromium 启动参数；默认遮蔽代理密码，显式传 `--reveal-proxy` 才显示原文 |
| `update` | `lensku_browser.py update <name> [--proxy URL\|--clear-proxy] [--timezone TZ\|--clear-timezone] [--lang L\|--clear-lang] [--webrtc-policy P]` | 仅修改停止态档案的可变运行配置（硬件身份与 `seed` 不可变） |
| `launch` | `lensku_browser.py launch <name> [--debug-port N] [--no-sandbox] [-- <额外参数>]` | 原子 `O_EXCL` 占锁、带账密代理自动拉起本地转发器、默认开启沙箱启动 Chromium |
| `stop` | `lensku_browser.py stop <name>` | 优雅停止浏览器（`SIGTERM` → 6s → `SIGKILL`，Windows 走 `taskkill /T`）及附带 `relay_pid`，清理租约 |
| `ps` | `lensku_browser.py ps` | 列出当前活跃租约实例（`pid`、`uptime`、`cdp=N`、`relay=:M`） |
| `selfcheck` | `lensku_browser.py selfcheck --name <档案名> [--debug-port 9222]` | 通过 CDP 运行 `src/self_verify.py` 内部自证；0 个 `fail` 退出 `0`，否则退出 `1` |
| `delete` | `lensku_browser.py delete <name> [--remove-udd]` | 删除档案 JSON（运行中拒绝）；默认保留 `udd/<name>` 登录态，传 `--remove-udd` 一并清除 |

### `--json` 返回结构契约

- **`doctor --json`**：包含 `platform`、`machine`、`python`、`python_ok`、`host_timezone`、`home`、`profiles_count`、`running_count`、`binary`、`binary_exists`、`binary_candidates`、`deps`（`websocket_client` / `pillow` / `openssl`）。
- **`install --json`**：
  - 成功：`{"status":"installed","version":"v0.2.1","destination":"...","binary":".../chrome","sha256":"<64位>","bytes":...,"files_extracted":...}`
  - 已安装：`{"status":"already_installed","version":"latest","destination":"...","binary":".../chrome","platform_supported":true}`
  - 预演：`{"status":"dry_run","version":"v0.2.1","destination":"...","binary":".../chrome","already_installed":false,"platform_supported":true,"tarball_url":"...","sha256_url":"..."}`
  - 失败（退出码 1）：`{"status":"error","error":"..."}`
- **`test-proxy <目标> --json`**：`{"ok":true,"scheme":"socks5","connect_ms":12.4,"latency_ms":48.1,"target":"example.com:443","detail":"...","proxy_masked":"socks5://user:***@proxy.example:1080"}`。

---

## 3. 本地 WebUI 与内置认证代理转发

### 3.1 WebUI 使用说明
运行 `python3 lensku_browser.py webui --open`（或 `python3 tools/webui.py --port 8760 --open`）：
- **顶部状态栏**：实时显示内核就绪状态、档案总数与运行实例数、新建与刷新按钮。
- **详情操作区**：启动 / 启动+CDP（可自定义端口）/ 停止 / 编辑可变配置 / **Test Proxy（测代理）** / **Run Self-Check（在线自证）** / **Automation Code（一键复制 Playwright、Puppeteer、Raw CDP 代码片段）** / 查看启动参数 / 删除。
- **新建表单内置测代理**：保存前即可点 **Test Proxy**（`POST /api/proxy/test`）验证代理账密与延迟。
- **安全约束**：硬性绑定 `127.0.0.1`、`Host`/`Origin`/`Sec-Fetch-Site` 三重防跨站与 DNS Rebinding、全量 XSS 转义及全响应密码脱敏。

### 3.2 账密代理转发（`src/proxy_relay.py`）
- 无账密直连：`http://`、`https://`、`socks5://`、`socks5h://`、`socks4://`（不启转发器）。
- 带账密自动转发：`http://user:pass@host:port`、`https://user:pass@host:port`、`socks5://user:pass@host:port`、`socks5h://user:pass@host:port`（`socks4` 不支持密码鉴权会被拒绝）。凭据仅经 stdin JSON 传入转发子进程，命令行不可见。

---

## 4. 自动化接入（Playwright / Puppeteer / 原生 CDP）

先以 `--debug-port 9222` 启动档案，再由外部自动化框架接管（完整脚本见 [`examples/automation/README.md`](../examples/automation/README.md)）：

- **Playwright (Python)**：[`examples/automation/playwright_connect.py`](../examples/automation/playwright_connect.py) — 使用 `p.chromium.connect_over_cdp("http://127.0.0.1:9222")` 接管已有上下文与标签页。
- **Puppeteer Core (Node.js ESM)**：[`examples/automation/puppeteer_connect.mjs`](../examples/automation/puppeteer_connect.mjs) — 使用 `puppeteer.connect({ browserURL: "http://127.0.0.1:9222", defaultViewport: null })`，结束时调用 `browser.disconnect()`。
- **原生 CDP (Python)**：[`examples/automation/cdp_minimal.py`](../examples/automation/cdp_minimal.py) — 仅需 `websocket-client`，执行 `uv run python3 examples/automation/cdp_minimal.py --port 9222 --url https://example.com`。

---

## 5. 13 工具 MCP 服务器与 per-seed 拟人输入

通过 `python3 lensku_browser.py mcp` 或 `python3 tools/mcp-server.py` 启动（Claude Desktop / Cursor / Antigravity / Codex 完整配置见 [`examples/mcp/README.md`](../examples/mcp/README.md)）。

### 与 `chrome-devtools` MCP 的推荐协同方式
1. 先调 Lensku Browser MCP 的 `open_profile` 拉起隔离档案（默认开放 `127.0.0.1:9222`，可用 `LENSKU_MCP_PORT` 覆盖）。
2. 将 `chrome-devtools` MCP（`--browserUrl http://127.0.0.1:9222`）用于**读操作**（DOM 快照、截图、控制台、网络请求）。
3. 将 Lensku Browser MCP 用于**档案生命周期、代理测通、身份自证（`verify_identity`）与拟人写操作（`human_*`）**。

### 13 个工具逐项说明

| 工具名 | 参数（`*` 为必填） | 返回与行为 |
|---|---|---|
| `list_profiles` | 无 | 列出全部档案、预设、OS、时区、语言、脱敏代理（`[auth]`）与运行租约状态 |
| `create_profile` | `name`*、`preset`*、`proxy?`、`timezone?`、`accept_lang?` | 创建新档案并返回脱敏摘要与一致性告警 |
| `update_profile` | `name`*、`proxy?`、`timezone?`、`accept_lang?`、`webrtc_policy?` | 修改停止态档案的可变配置（传 `null`/空串即清空） |
| `test_proxy` | `name?` 或 `proxy?`、`target_host?`、`target_port?`、`timeout?` | 探测代理连通性与鉴权，返回 `[PASS\|FAIL]`、延迟与脱敏地址 |
| `open_profile` | `name`*、`debug_port?`（`9222`）、`no_sandbox?`（`false`） | 占锁拉起浏览器与认证代理转发，最多等 10s 待 CDP `/json` 就绪，超时自动停机（fail-closed） |
| `close_profile` | `name`* | 优雅停止实例及转发器，并清理匹配端口的鼠标坐标与种子缓存 |
| `list_pages` | `debug_port?`（`9222`） | 列出打开的页面标签（`targetId \| url \| title`） |
| `verify_identity` | `name?`、`page?`、`debug_port?` | 调用 `src/self_verify.py` 检查当前实例内部一致性 |
| `human_click` | `selector?` 或 (`x?`,`y?`)、`page?`、`debug_port?` | 元素在视口外先用滚轮拟人滚入，再沿最小急动度曲线（含过冲与抖动）移动并以 `force=0.5` 点击 |
| `human_type` | `text`*、`selector?`、`x?`、`y?`、`page?`、`debug_port?` | 给目标则先拟人点击聚焦；逐字补齐 US 键盘 `code`/`windowsVirtualKeyCode`/`modifiers`，按档案 `seed` 派生停留/重尾间隔 |
| `human_type_ime` | `pinyin_steps`*（字符串数组）、`text`*、`selector?`、`x?`、`y?`、`page?`、`debug_port?` | 走不配对 `keyUp` + `Input.imeSetComposition` + `Input.insertText` 模拟真实中文输入法 |
| `human_scroll` | `dy`*（整数，正数向下）、`page?`、`debug_port?` | 按真实滚轮 120px/格拆分多次 `mouseWheel` 事件 |
| `human_press_key` | `key`*（`Enter`/`Tab`/`Escape`/`Backspace`/`ArrowUp/Down/Left/Right`）、`page?`、`debug_port?` | 下发 `rawKeyDown` + 真人按住时长（50–120 ms）+ `keyUp` |

---

## 6. 常见排错指南

| 现象 | 常见原因 | 解决方案 |
|---|---|---|
| `install` 提示 `Prebuilt binaries are currently Linux x64 only` | 当前系统为 macOS 或 Windows | 使用 `docker compose up --build`（Docker / WSL2）或在 Linux 编译；CLI/WebUI/MCP/代理测通本机仍可直接使用 |
| `Cannot reach CDP port 9222` | 未带 `--debug-port 9222` 启动或端口被占用 | 先跑 `lensku_browser.py ps` 确认端口，或换用空闲端口启动 |
| `Profile <name> is already running` | `run/<name>.json` 持有活跃单实例租约 | 先执行 `lensku_browser.py stop <name>`（已死进程的陈旧租约会在 `ps`/`running` 时自动回收） |
| `HTTP 407` 或 `SOCKS5 authentication failed` | 代理账号密码错误、未加白名单或密码含特殊字符未编码 | 用 `lensku_browser.py test-proxy <name> --json` 复测；特殊字符需 URL 编码（`@` → `%40`、`:` → `%3A`） |
| Windows 下启动 `lab` 报找不到 `openssl` | 未安装 OpenSSL 或不在默认 Git for Windows 路径 | 改用 `python3 lensku_browser.py lab --http`（或双击 `scripts\start-lab.bat`）跑 JS 检测；需 HTTPS JA3/JA4 时安装 Git for Windows 或 OpenSSL |
| `selfcheck` 或 MCP 页面工具报缺少 `websocket-client` | 未安装可选 Python CDP 依赖 | 运行 `uv sync` 或 `pip install -e .` |
| WebUI 返回 `403 Rejected Host/Origin` | 通过非回环域名或反向代理访问 | 直接在浏览器打开 `http://127.0.0.1:8760/`（本地安全防护限制） |
| `selfcheck` 中 UA-CH 显示非安全上下文跳过 | 当前标签页停在 `about:blank` 或非回环 `http://` | 先导航到 `https://...` 或 `http://127.0.0.1:...` 再执行 `selfcheck` |
