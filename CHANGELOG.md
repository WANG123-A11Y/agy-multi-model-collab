# Changelog

## [v1.0.0] - 2026-12-06

### Added
- **7 支角色化多模型专家团队（`run_team`）**：`core`（三巨头核心团）、`paper`（5 专家论文审稿团）、`code`（4 专家代码审查团）、`redteam`（6 家族红队压测团）、`fast`（极速团）、`credits`（WorkBuddy 消积分团）、`daily_free`（魔搭每日重置免费团）。
- **原生 Antigravity MCP App 交互式「多模型额度」看板（`open_quota_panel` / `get_quota_snapshot`）**：支持右侧辅助栏（`aux_pane`）与左侧导航栏全屏入口（`global`），自动适配亮/暗主题与窗口内一键刷新。
- **SSE 流式传输与超时保底机制**：长文/推理审稿超时时保留已流式接收的正文内容而非整段归零；支持 `reasoning_effort` 控档与预算安全自动容灾回退。
- **多后端统一桥接**：支持官方 API（DeepSeek、阿里云百炼 DashScope、魔搭社区 ModelScope、智谱、硅基流动、火山方舟、Groq、NVIDIA NIM、OpenRouter）及本地 OpenAI 兼容网关（`Ebony-Vinyl/dsh-our-free-model`、`WorkBuddy2API / wb2api-panel`），以及按需手动开启的本地只读 Codex CLI。
- **即插即用插件结构**：提供 `plugin.json`、`mcp_config.json`（`${PLUGIN_ROOT}` / `${PLUGIN_DATA}`）、预构建 `scripts/quota_app.html` 与 `bridge.env` 首次运行自动初始化。

### Security & Usage Notes
- 明确标注**不推荐直接将 GPT / ChatGPT 个人订阅接入 Antigravity 作为日常主力后端使用**，所有预设团队默认排除 Codex/GPT。
- 本机回环请求（`127.0.0.1` / `localhost`）自动绕过系统代理（`trust_env=False`），且本地单账号 WorkBuddy 网关内置并发信号量保护。
- 明确列出 `Ebony-Vinyl/dsh-our-free-model`、`deepseek-ai/deepseek-harness`、`WorkBuddy2API` 社区分支及 MCP SDK 等全部上游项目与独立性声明。
