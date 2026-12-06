# agy-multi-model-collab

**Multi-Model Expert Team Orchestrator & Interactive Quota Dashboard for Google Antigravity.**

一套面向 [Google Antigravity](https://antigravity.google) 的多模型协作与额度监控插件（MCP Server + MCP App UI + Global Skill）。让你在 Antigravity 里用主控模型做“总指挥”，一键召唤多个异构外部模型按角色并行交叉审查代码、公式与论文，并在右侧边栏 / 左侧导航栏实时查看各平台剩余额度与消耗日志。

---

## 核心特性 / Features

- **7 支带角色分工的预设专家团队（`run_team`）**：`core`（三巨头核心团）、`paper`（5 专家论文审稿团）、`code`（4 专家代码与 Bug 猎人团）、`redteam`（6 家族红队压测团）、`fast`（极速 3 人团）、`credits`（WorkBuddy 消积分团）、`daily_free`（魔搭每日重置白嫖团）。
- **原生 Antigravity MCP App 交互额度窗口（`open_quota_panel`）**：
  - 同时挂载在右侧边栏 **`+` 菜单** 与左侧导航栏全屏入口（标题：**多模型额度**）；
  - 自动跟随亮/暗主题，支持窗口内一键热刷新；
  - 统一展示 **DeepSeek 官方实时余额**、**ChatGPT / Codex CLI 5h/7d 滚动窗口进度条**、**WorkBuddy 积分与临期过期预警**、**`our-free-model` 本地网关渠道状态**、**官方免费池（ModelScope / 阿里云百炼等）** 以及 **桥接调用日志与团队速查**。
- **SSE 流式传输 + 超时保底不丢字**：全链路流式接收，即使长文审稿达到时限，也会保留已流式接收的正文内容而非整段丢弃归零；支持 `reasoning_effort` 控档与预算安全自动容灾回退。
- **多后端统一接入**：
  - **ChatGPT / OpenAI Codex CLI**（可选，只读沙箱 `codex exec`；⚠️ **不推荐**直接将 ChatGPT / GPT 个人订阅接入 Antigravity 作为日常后端使用，详见下方风险提示）
  - **DeepSeek 官方 API**（支持实时 `/user/balance` 余额查询）
  - **阿里云百炼 DashScope**（`qwen4-max`、`deepseek-v4-pro`、`kimi-k3.1-pro`、`glm-5.4` 等）
  - **魔搭社区 ModelScope API-Inference**（每日免费重置：`DeepSeek-V4-Pro-0813`、`Intern-S2-Preview`、`Qwen4-35B-A3B` 等）
  - **[WorkBuddy2API (`wb2api-panel`)](https://github.com/misakano7545/workbuddy2api-panel)**（本地 `127.0.0.1:7863`，内置并发信号量保护与积分到期追踪；亦兼容 [yreidev/workbuddy2api-panel](https://github.com/yreidev/workbuddy2api-panel) 等分支）
  - **DeepSeek Harness [`our-free-model`](https://github.com/Ebony-Vinyl/dsh-our-free-model) 本地转发网关**（本地 `127.0.0.1:18326`，基于 [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)）
  - **更多 OpenAI 兼容免费档即插即用**：智谱 AI、硅基流动 SiliconFlow、火山方舟、GroqCloud、NVIDIA NIM、OpenRouter。
- **本地密钥安全**：所有密钥仅保存在本机 `bridge.env`（已加入 `.gitignore`），每次调用动态读取、改完即生效，且绝不在工具输出中回显密钥。

---

## 快速安装 / Installation

### 1. 安装 Python 依赖（Python 3.10+）

```bash
pip install -r scripts/requirements.txt
```

### 2. 作为 Antigravity 插件安装

直接克隆到 Antigravity 全局插件目录即可自动发现，无需额外注册：

```bash
# Windows (PowerShell)
git clone https://github.com/WANG123-A11Y/agy-multi-model-collab.git "$HOME\.gemini\config\plugins\agy-multi-model-collab"

# macOS / Linux
git clone https://github.com/WANG123-A11Y/agy-multi-model-collab.git ~/.gemini/config/plugins/agy-multi-model-collab
```

> 若系统里 Python 命令为 `python3`（macOS/Linux）或位于特定虚拟环境，请按需调整 `mcp_config.json` 中的 `command` 字段。

### 3. 填写本地密钥（`bridge.env`）

插件首次启动时会自动把 `scripts/bridge.env.example` 复制到 `${PLUGIN_DATA}/bridge.env`（也可通过环境变量 `BRIDGE_ENV_PATH` 指定路径）。只需填写你实际使用的平台 API Key，留空的平台会自动跳过：

- **DeepSeek 官方**：`DEEPSEEK_API_KEY`
- **阿里云百炼 DashScope**：`DASHSCOPE_API_KEY`（建议在百炼控制台开启「免费额度用完即停」）
- **魔搭社区 ModelScope**：`MODELSCOPE_API_KEY`（需在魔搭网页端绑定阿里云账号）
- **WorkBuddy2API (`wb2api`)**：`WB2API_BASE_URL`、`WB2API_API_KEY`、可选 `WB2API_DIR`
- **DeepSeek Harness `our-free-model`**：`OURFREEMODEL_BASE_URL`、`OURFREEMODEL_API_KEY`
- **其他平台**：`ZHIPU_API_KEY`、`SILICONFLOW_API_KEY`、`VOLCENGINE_API_KEY`、`GROQ_API_KEY`、`NVIDIA_API_KEY`、`OPENROUTER_API_KEY`
- **ChatGPT / Codex CLI（可选，不推荐直接接入）**：虽支持在安装 `@openai/codex` 并 `codex login` 后复用登录态，但**不推荐直接将 GPT / ChatGPT 个人订阅桥接到 Antigravity 中日常使用**。

> [!WARNING]
> **关于 ChatGPT / GPT 接入的风险提示（重要）**
> **不推荐直接将 GPT / ChatGPT 个人订阅接入 Antigravity 中作为高频或日常主力模型使用。**
> 1. **风控与限流风险**：通过第三方工具/跨端桥接高频调用个人订阅态，容易快速耗尽 5h/7d 滚动窗口额度，并可能触发平台风控或账号异常提醒；
> 2. **默认隔离设计**：本插件的所有 7 支预设专家团默认**均不包含** GPT / Codex，仅保留手动显式触发入口（`include_codex=True` / `ask_codex`）；
> 3. **替代建议**：日常多模型联审建议优先使用 **DeepSeek 官方 API、阿里云百炼 DashScope、魔搭社区 ModelScope** 等正规 API 渠道；如需使用 GPT，建议直接在官方客户端/网页或独立终端中使用。

---

## 日常用法 / Usage

在 Antigravity 任意对话里直接说：

- **打开额度窗口**：“看下额度” / “打开多模型额度窗口”（也可在右侧辅助栏点 **`+` → 多模型额度** 或左侧导航栏打开）
- **一键召唤预设团队**：
  - `用核心团审一下 @某文件`（`core`）
  - `用论文审稿团查一下 @paper.tex`（`paper`）
  - `用代码团给 @solver.py 找 bug`（`code`）
  - `用红队团做终极压测`（`redteam`）
  - `用极速团给个第二意见`（`fast`）
  - `用白嫖团 / 魔搭团审一下`（`daily_free`）
  - `用消积分团审一下`（`credits`）
- **叠加本地 Codex 仓库审计（可选，不推荐日常直接接入 GPT）**：仅在确有需要时，可在团队口令后显式加一句“顺便叫上 Codex”。

---

## 目录结构 / Project Layout

```text
agy-multi-model-collab/
├── plugin.json                        # Antigravity 插件清单
├── mcp_config.json                    # MCP 服务配置（使用 ${PLUGIN_ROOT} 与 ${PLUGIN_DATA}）
├── assets/logo.svg                    # 插件图标
├── skills/multi-model-collab/SKILL.md # Antigravity 协作技能说明
├── scripts/
│   ├── server.py                      # FastMCP 服务端 + SSE 流式调度 + MCP App 资源
│   ├── quota_app.html                 # 预构建单文件交互额度看板（开箱即用）
│   ├── bridge.env.example             # 密钥配置模板（无真实密钥）
│   └── requirements.txt               # Python 依赖
└── ui/
    ├── package.json                   # @modelcontextprotocol/ext-apps + esbuild
    ├── app.ts                         # 额度看板前端源码
    └── build.mjs                      # 单文件打包脚本
```

### 重新构建前端 UI（仅二次开发需要）

`scripts/quota_app.html` 已预打包，普通用户无需安装 Node.js。修改 `ui/app.ts` 后重新打包：

```bash
cd ui
npm install
npm run build
```

---

## 安全说明 / Security

- 严禁将包含真实密钥的 `bridge.env` 或 `usage_log.jsonl` 提交至代码仓库。
- 所有对本机回环地址（`127.0.0.1` / `localhost`）的请求默认绕过系统 HTTP 代理（`trust_env=False`），防止本地代理软件拦截导致 `502 Bad Gateway`。
- **不推荐直接将 ChatGPT / GPT 个人订阅接入 Antigravity 日常使用**（存在限流、风控及订阅条款风险）；如需保留隔离，请勿配置或调用 `ask_codex` / `include_codex=True`。
- `ask_codex` 如被显式手动触发，默认运行在只读沙箱（`-s read-only --ephemeral`）下，不会未经确认修改你的工作区文件。

---

## 上游项目与致谢 / Upstream & Acknowledgements

本项目为 Antigravity 侧的 **MCP 多模型编排桥接层与交互额度看板**，在多渠道免费模型与本地网关适配中直接对接并受益于以下优秀开源上游项目，特此致谢并明确标注出处：

| 项目 | 上游仓库 | 在本插件中的角色 |
| :--- | :--- | :--- |
| **our-free-model (`dsh-our-free-model`)** | [Ebony-Vinyl/dsh-our-free-model](https://github.com/Ebony-Vinyl/dsh-our-free-model) | 提供本地 OpenAI 兼容通道网关（默认 `127.0.0.1:18326`）与多平台免费/聚合模型接入，供本插件 `ask_ourfreemodel`、`list_ourfreemodel_models` 及多支预设团队调用与看板状态展示 |
| **DeepSeek Harness (`dsh`)** | [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness) | `dsh-our-free-model` 所依赖的开源插件化 Agent 运行时宿主 |
| **WorkBuddy2API Panel (`wb2api-panel`)** | [misakano7545/workbuddy2api-panel](https://github.com/misakano7545/workbuddy2api-panel) / [yreidev/workbuddy2api-panel](https://github.com/yreidev/workbuddy2api-panel)（上游：[linguo2625469/workbuddy2api-panel](https://github.com/linguo2625469/workbuddy2api-panel) · [HanawaBanana/workbuddy2api](https://github.com/HanawaBanana/workbuddy2api)） | 提供本地多账号 OpenAI 兼容网关（默认 `127.0.0.1:7863`）与积分状态文件，供 `ask_wb2api`、`list_wb2api_models`、`credits` 团队及额度看板的临期积分追踪对接 |
| **MCP Python SDK (`FastMCP`)** | [modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk) | 驱动本插件的 MCP 服务端与工具注册 |
| **MCP Apps SDK (`@modelcontextprotocol/ext-apps`)** | [modelcontextprotocol/ext-apps](https://github.com/modelcontextprotocol/ext-apps) | 驱动 Antigravity 侧边栏/全屏原生交互式「多模型额度」窗口 |
| **OpenAI Codex CLI** | [openai/codex](https://github.com/openai/codex) | 可选本地只读仓库审计后端（默认不启用，且不推荐将个人订阅直接桥接进 Antigravity 日常使用） |

> **独立性声明**：本仓库**不包含、不内置也不重新分发**上述 `dsh-our-free-model`、`deepseek-harness` 或 `workbuddy2api-panel` 的任何源码或二进制产物，仅通过标准 OpenAI 兼容 HTTP 接口与本地配置约定进行可选对接。如需使用对应后端，请前往上述上游仓库按其开源协议与合规条款自行部署。

## License

[MIT](./LICENSE)
