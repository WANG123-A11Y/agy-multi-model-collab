# agy-multi-model-collab

**Multi-Model Expert Team Orchestrator & Interactive Quota Dashboard for Google Antigravity.**

一套面向 [Google Antigravity](https://antigravity.google) 的多模型协作与额度监控插件（MCP Server + MCP App UI + Global Skill）。让你在 Antigravity 里用主控模型做“总指挥”，一键召唤多个异构外部模型按角色并行交叉审查代码、公式与论文，并在右侧边栏 / 左侧导航栏实时查看各平台剩余额度与消耗日志。

---

## 核心特性 / Features

- **Antigravity 主控（推荐 Gemini）主导 + 一键自动选团审核（`team="auto"`）**：
  - 推荐以 **Antigravity Gemini** 担任总指挥负责拆需求、改文件、跑测试与实证核验，外部专家团专注交叉审稿、数学推导与反例挑刺；
  - `run_team` 默认支持 `team="auto"` 与 `output_format="auto"`，根据代码文件、`git_diff`、论文文件或任务意图**自动选择最合适的专家团**（`code` / `paper` / `fast` / `redteam` / `daily_free` / `credits` / `core`），无需手动记口令；
  - 内置 7 支角色分工团队，并支持 `${PLUGIN_DATA}/teams.json` 热自定义团队与多级备线，按本机已配置 API Key **自动动态选路降级**。
- **主动额度与限流预警（Proactive Quota Alert）**：
  - 每次 `run_team` / `multi_model_review` / 单模型调用结束后，毫秒级自检 **DeepSeek 余额阈值（默认 ≤ 5 CNY）**、**WorkBuddy 积分偏低（≤ 300）或临期过期（≤ 72h）**、**当日高用量阈值** 以及 **HTTP 402/429/529 限流缺额报错**；
  - 平时额度充足完全静默零打扰；一旦偏低或限流，立刻在返回顶部与「多模型额度」看板顶部弹出醒目告警横幅并推荐切换至 `daily_free` 等免费池（全部阈值可在 `bridge.env` 自定义或关闭）。
- **原生 Antigravity MCP App 交互额度窗口（`open_quota_panel`）**：
  - 同时挂载在右侧边栏 **`+` 菜单** 与左侧导航栏全屏入口（标题：**多模型额度**）；
  - 自动跟随亮/暗主题，支持窗口内一键热刷新；
  - 默认**自动隐藏未配置/已禁用的后端卡片**（右上角提供「显示全部 / 仅看已配置」切换），界面清爽无报错红条；
  - 统一展示 **DeepSeek 官方实时余额**、**Anthropic Messages API (Claude)**、**WorkBuddy 积分与临期过期预警**、**`our-free-model` 本地网关渠道状态**、**官方免费池（ModelScope / 阿里云百炼等）** 以及 **桥接调用日志与团队速查**。
- **SSE 流式传输 + TTFB 首字熔断 + 超时保底不丢字**：
  - 主路线超过 30s 无首字输出自动熔断切换下一条可用备线，避免卡死耗尽预算；
  - 已流式接收的正文即使触及总超时上限也会完整保留；
  - 内置 `429/502/503` 轻量退避重试、全平台 `stream_options` 真实 Token 统计（自动兼容不支持该字段的网关）。
- **专业级审校闭环 Skill 协议 + LLM Council 匿名互评 + 按需剧本（`references/playbooks.md`）**：
  - **默认只读防误改 & 反阿谀 4 步实证链**：审查请求默认 `Review-Only` 不擅自改文件；强制 `READ → VERIFY → EVALUATE → EXECUTE`，区分「全票共识（2+ 模型）」与「独苗发现（单模型独特洞察，必须本地实证、绝不按多数票误删）」；
  - **可选三阶段 LLM Council 匿名互评（`peer_review=True`）**：重磅决策或高分歧时，Stage 2 自动隐去所有模型与角色名（化名 `专家 A / B / C`）进行盲审交叉挑刺，再由主控（Chairman）做最终实证裁决；
  - **两轮封顶防死循环 & 跨轮状态追踪**：第 1 轮深度联审修完 P0/P1 后，仅核心改动触发 `fast + git_diff` 限定回归复检并逐条标注 `RESOLVED / PARTIAL / OPEN / REGRESSED`；
  - **按需加载 6 套剧本**（数模公式、代码上线审计、Reviewer #2 模拟审稿、架构选型辩论、二轮回归、匿名质证），精简主 `SKILL.md`（含清晰 `DO NOT USE` 防误触发边界，不浪费日常上下文）；
  - 支持 **`save_report_path`** 安全落盘完整原始审稿日志（自动拦截敏感路径），并在长审 2 轮后温和提醒 `/compact`。
- **代码与论文审查增强**：
  - `file_paths` 支持 **`path:start-end` 行号切片**与 UTF-8 安全截断（不劈开多字节中文字符）；
  - 支持 **`git_diff=True`** 直接审查工作区暂存/未暂存改动；
  - 支持 **`output_format="structured"`** 强制输出 `[P0/P1/P2 | 定位 | 证据 | 改法]` 规范化报告；
  - 内置 **敏感文件防外泄拦截**（自动拒绝向外部模型发送 `.env*`、`bridge.env`、`*.pem`、`*.key`、`auths/*` 等凭据文件）。
- **多后端统一接入**：
  - **Anthropic Messages API (`ask_anthropic` / `anthropic:<model>`)**（支持官方 Claude API 及任何标准 Anthropic 兼容网关）
  - **DeepSeek 官方 API**（支持实时 `/user/balance` 余额查询）
  - **阿里云百炼 DashScope**（`qwen4-max`、`deepseek-v4-pro`、`kimi-k3.1-pro`、`glm-5.4` 等）
  - **魔搭社区 ModelScope API-Inference**（每日免费重置：`DeepSeek-V4-Pro-0813`、`Intern-S2-Preview`、`Qwen4-35B-A3B` 等）
  - **[WorkBuddy2API (`wb2api-panel`)](https://github.com/misakano7545/workbuddy2api-panel)**（本地 `127.0.0.1:7863`，并发上限 `WB2API_MAX_CONCURRENCY` 可配，带积分到期追踪；亦兼容 [yreidev/workbuddy2api-panel](https://github.com/yreidev/workbuddy2api-panel) 等分支）
  - **DeepSeek Harness [`our-free-model`](https://github.com/Ebony-Vinyl/dsh-our-free-model) 本地转发网关**（本地 `127.0.0.1:18326`，基于 [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness)）
  - **更多 OpenAI 兼容免费档即插即用**：智谱 AI、硅基流动 SiliconFlow、火山方舟、GroqCloud、NVIDIA NIM、OpenRouter。
  - **ChatGPT / OpenAI Codex CLI**（可选，默认 `ENABLE_CODEX=0` 关闭探测；⚠️ **不推荐**直接将 ChatGPT / GPT 个人订阅接入 Antigravity 作为日常后端使用，详见下方风险提示）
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

> **跨平台推荐**：若系统里 Python 命令为 `python3`（macOS / Linux）或不想手动 `pip install`，可直接将 `mcp_config.json` 改为使用 `uv` 零依赖隔离启动：
> `"command": "uv", "args": ["run", "--with", "mcp>=1.2.0,<2", "--with", "httpx>=0.27.0", "${PLUGIN_ROOT}/scripts/server.py", "--data-dir", "${PLUGIN_DATA}"]`。

### 3. 填写本地密钥（`bridge.env`）与可选自定义团队（`teams.json`）

插件首次启动时会自动把 `scripts/bridge.env.example` 复制到 `${PLUGIN_DATA}/bridge.env`（也可通过环境变量 `BRIDGE_ENV_PATH` 指定路径）。只需填写你实际使用的平台 API Key，留空的平台会自动跳过并在 `run_team` 中自动路由到已配置的平台：

- **DeepSeek 官方**：`DEEPSEEK_API_KEY`
- **Anthropic Messages API (Claude)**：`ANTHROPIC_API_KEY`、可选 `ANTHROPIC_BASE_URL`（默认官方端点，也支持标准 Anthropic 兼容网关）与 `ANTHROPIC_DEFAULT_MODEL`
- **阿里云百炼 DashScope**：`DASHSCOPE_API_KEY`（建议在百炼控制台开启「免费额度用完即停」）
- **魔搭社区 ModelScope**：`MODELSCOPE_API_KEY`（需在魔搭网页端绑定阿里云账号）
- **WorkBuddy2API (`wb2api`)**：`WB2API_BASE_URL`、`WB2API_API_KEY`、可选 `WB2API_MAX_CONCURRENCY`（默认 `2`）与 `WB2API_DIR`
- **DeepSeek Harness `our-free-model`**：`OURFREEMODEL_BASE_URL`、`OURFREEMODEL_API_KEY`
- **其他平台**：`ZHIPU_API_KEY`、`SILICONFLOW_API_KEY`、`VOLCENGINE_API_KEY`、`GROQ_API_KEY`、`NVIDIA_API_KEY`、`OPENROUTER_API_KEY`
- **自定义团队（可选）**：复制 `scripts/teams.example.json` 为 `${PLUGIN_DATA}/teams.json` 即可热新增/覆盖任意专家团与多级 `fallbacks` 路由链。
- **ChatGPT / Codex CLI（可选，默认关闭探测 `ENABLE_CODEX=0`）**：不推荐直接将 GPT / ChatGPT 个人订阅桥接到 Antigravity 中日常使用；仅在明确需要时设 `ENABLE_CODEX=1`。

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
- **主控领导自动选团（推荐，不用记团队名）**：
  - 直接说：`帮我把把关 / 审一下刚改的代码`（主控 Gemini 自动调用 `run_team(team="auto", git_diff=True)` → 自动路由 `code` + 结构化输出，并逐条核验落地修复）
  - 直接说：`帮我审一下 @paper.tex:120-280`（自动路由 `paper` 5 专家团按行切片审稿）
- **手动指定预设团队**：
  - `用核心团审一下 @某文件`（`core`）
  - `用论文审稿团查一下 @paper.tex`（`paper`）
  - `用代码团给 @solver.py 找 bug`（`code`）
  - `用红队团做终极压测`（`redteam`）
  - `用极速团给个第二意见`（`fast`）
  - `用白嫖团 / 魔搭团审一下`（`daily_free`）
  - `用消积分团审一下`（`credits`）
- **审查当前 Git 改动或精确行号**：
  - `用代码团按结构化格式审一下当前 git diff`（自动传 `git_diff=True, output_format="structured"`）
  - `用论文团审一下 paper.tex:120-280`（精确行号切片，节省 Token）
- **与 Antigravity 内置 Claude / Gemini 额度协同联审（合规联动）**：
  > 本插件严格遵守安全与平台边界，**不会**在外部 MCP 进程里逆向或提取 Antigravity 宿主私有凭据。如需把 **Antigravity 自带的 Claude / Gemini 额度** 一起拉进多模型联审，推荐以下三种完全合规的方式：
  1. **单会话并行（原生子智能体 + 外部专家团）**：直接说「用核心团并带上反重力内置独立审查一起审 @某文件」，主控会在同一回合并行调 `run_team` 与 Antigravity 原生 `invoke_subagent`，把宿主内额度产出与外部专家团结果统一裁决；
  2. **`/swarm` 跨模型指定反重力 Claude 额度**：在 Antigravity 里启用 `/swarm` 后，可给独立只读审查 worker 指定 Antigravity 内置 Claude 模型（合法消耗你的反重力 Claude 额度），同时外部多模型专家团并行交叉审查；
  3. **自有 Anthropic API 直连**：在 `bridge.env` 填写 `ANTHROPIC_API_KEY`（及可选兼容网关 `ANTHROPIC_BASE_URL`），即可通过 `ask_anthropic`、`anthropic:claude-sonnet-4-6` 或 `teams.json` 直接调用 Claude。
  > 提示：若你同时安装了 Antigravity 的 **Usage & Speed Monitor (`usage-monitor`)** 侧边栏插件，可将其与本插件的「多模型额度」看板配合查看反重力自身 Claude/Gemini 额度池与外部 API 余额。
- **叠加本地 Codex 仓库审计（可选，不推荐日常直接接入 GPT）**：仅在确有需要时，可在团队口令后显式加一句“顺便叫上 Codex”。

---

## 目录结构 / Project Layout

```text
agy-multi-model-collab/
├── plugin.json                        # Antigravity 插件清单
├── mcp_config.json                    # MCP 服务配置（使用 ${PLUGIN_ROOT} 与 ${PLUGIN_DATA}）
├── assets/logo.svg                    # 插件图标
├── skills/multi-model-collab/
│   ├── SKILL.md                       # 精简主控协作协议（自动选团/两轮闭环/误报驳回/额度降级）
│   └── references/playbooks.md        # 按需加载的 6 套场景审查剧本
├── scripts/
│   ├── server.py                      # FastMCP 服务端 + SSE 流式调度 + MCP App 资源
│   ├── quota_app.html                 # 预构建单文件交互额度看板（开箱即用）
│   ├── bridge.env.example             # 密钥配置模板（无真实密钥）
│   ├── teams.example.json             # 自定义专家团队示例模板
│   └── requirements.txt               # Python 依赖
├── tests/
│   └── test_server.py                 # 单元测试（路由/拦截/切片/流式/Anthropic）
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
| **LLM Council / PAL MCP（设计灵感）** | [karpathy/llm-council](https://github.com/karpathy/llm-council) · [BeehiveInnovations/pal-mcp-server](https://github.com/BeehiveInnovations/pal-mcp-server) | 借鉴了三阶段匿名盲审（First Opinions → Anonymous Peer Review → Chairman Synthesis）与隔离式多模型共识审查思想 |

> **独立性声明**：本仓库**不包含、不内置也不重新分发**上述 `dsh-our-free-model`、`deepseek-harness` 或 `workbuddy2api-panel` 的任何源码或二进制产物，仅通过标准 OpenAI 兼容 HTTP 接口与本地配置约定进行可选对接。如需使用对应后端，请前往上述上游仓库按其开源协议与合规条款自行部署。

---

## 参与贡献 / Contributing

欢迎提交 Issue、新模型后端适配、垂直领域审查剧本（`references/playbooks.md`）、看板 UI 改进与单元测试！

- 贡献流程、本地测试与合规红线请阅读 **[CONTRIBUTING.md](./CONTRIBUTING.md)**
- 社区互动规范请遵守 **[CODE_OF_CONDUCT.md](./CODE_OF_CONDUCT.md)**
- 发现安全漏洞或密钥泄露隐患请按 **[SECURITY.md](./SECURITY.md)** 私密反馈

## License

[MIT](./LICENSE)
