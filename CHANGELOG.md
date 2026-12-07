# Changelog

## [v1.4.0] - 2026-12-07

### Added
- **LLM Council 三阶段匿名互评模式（`run_team(..., peer_review=True)`）**：受 `karpathy/llm-council` 启发，开启后在 Stage 1 独立盲审完成后自动隐去全部模型/厂商/角色标识（化名 `专家 A / B / C`），由 2 路异构评审官并行执行 Stage 2 匿名交叉挑刺与误报排查，并将匿名身份对照表交由 Antigravity 主控（Chairman）做最终实证裁决。
- **对标业界头部多模型 Skill 重构 `SKILL.md`（精简至 75 行）**：
  - 增加 **`DO NOT USE` 排除边界**，防止简单单行修改/语法查询误触发多模型联审；
  - 确立 **Default Review-Only（非破坏性）** 铁律，明确区分“只审不改”与“授权修改”；
  - 引入 **Anti-Performative 4 步实证链（`READ → VERIFY → EVALUATE → EXECUTE`）** 与 **Unanimous vs. Unique Findings** 分类规则（保护单模型独苗高价值发现，绝不按多数票直接丢弃）；
  - 新增极简 **Chairman Review Header** 与第 2 轮 **Cross-Round Status（`RESOLVED / PARTIAL / OPEN / REGRESSED`）**；
  - 遵循 Single Source of Truth 去重原则，团队速查表只描述用途，实时成员路由统一以 `list_teams()` / `teams.json` 为准。
- **测试扩展**：`tests/test_server.py` 扩展至 11 项单元测试，验证 `peer_review=True` 严格剥离模型名与角色标识并输出匿名对照表。

## [v1.3.0] - 2026-12-07

### Added
- **按需加载的场景审查剧本库（`skills/multi-model-collab/references/playbooks.md`）**：提供数模/公式核查、代码上线前审计、Reviewer #2 模拟审稿、架构选型辩论、二轮回归复检、高分歧匿名质证 6 套实战剧本，按任务按需读取，不占用日常主控上下文。
- **精简版闭环 Skill 协议（`SKILL.md`）**：固化两轮封顶回归闭环（防死循环）、高分歧 P0 匿名二轮质证、最小充分喂料清单、四栏裁决格式（新增「已核查驳回的误报 Dismissed」）、触发缺额告警自动降级至 `daily_free`/`credits` 以及多轮长审后温和提醒 `/compact`。
- **审稿报告安全归档（`save_report_path`）**：`run_team` 与 `multi_model_review` 新增可选 `save_report_path` 参数，可将完整原始多模型审稿日志落盘为 Markdown（复用敏感路径拦截护栏，拒绝覆盖 `.env`/密钥文件）。
- **测试覆盖**：`tests/test_server.py` 扩展至 10 项测试，覆盖 `save_report_path` 正常归档与敏感路径写入拦截。

## [v1.2.0] - 2026-12-07

### Added
- **Lead-Coordinator 自动协作模式（`team="auto"` + `output_format="auto"`）**：将「Antigravity 主控（推荐 Gemini）主导干活与实证核查 + 外部专家团自动按任务选团交叉审核 + 关键节点按需拉 Claude 终审」固化进插件与 `SKILL.md`；`run_team` 默认按文件扩展名、`git_diff` 与提示词自动路由至 `code` / `paper` / `fast` / `redteam` / `daily_free` / `credits` / `core` 并自动匹配结构化输出。
- **全链路主动额度与限流预警（Proactive Quota Alert）**：
  - 调用 `run_team`、`multi_model_review` 或单模型工具时，自动检测 DeepSeek 低余额（10 分钟缓存零阻塞）、WorkBuddy 积分偏低/临期过期、当日高 Token 消耗及 HTTP 402/429/529 缺额限流报错；平时静默无打扰，触发时在返回顶部醒目提醒并给出切换 `daily_free` / 打开额度看板的建议。
  - 额度看板（`ui/app.ts` / `quota_app.html`）顶部新增红/黄多级预警横幅，`_format_quota_summary` 同步置顶输出。
  - 新增可配置预警参数：`QUOTA_ALERT_ENABLED`、`DEEPSEEK_LOW_BALANCE_WARN`、`WB2API_LOW_CREDITS_WARN`、`WB2API_EXPIRY_WARN_HOURS`、`DAILY_TOKEN_WARN`。

## [v1.1.0] - 2026-12-07

### Added
- **原生 Anthropic Messages API 后端（`ask_anthropic` / `anthropic:<model>` / `claude:<model>`）**：完整支持 SSE 流式输出、thinking 块解析、真实 input/output token 统计、超时保底与 429/529 轻量重试；支持官方端点与标准 Anthropic 兼容网关。
- **与 Antigravity 内置 Claude / Gemini 额度的合规联动指南**：在 `SKILL.md` 与 `README.md` 明确单会话原生子智能体并行、`/swarm` 指定反重力内置 Claude 额度，以及自有 Anthropic API 直连三种合规协作方式。
- **外置 `teams.json` 热自定义 + 动态已配后端自动选路**：支持在 `${PLUGIN_DATA}/teams.json` 自定义团队与多级 `fallbacks` 路由链（提供 `scripts/teams.example.json` 模板）；未配置本地网关的外部用户调用任意预设团会自动路由到本机已配的 API 后端，不再大面积报错。
- **TTFB 首字超时熔断与多级容灾**：主路线超过 30s 无首字输出自动熔断切换备线，防止单点卡死烧完总预算；新增 `429 / 502 / 503` 短退避重试与全平台 `stream_options` 真实用量统计（遇不支持的网关自动回退剥离）。
- **代码/论文审查增强**：`file_paths` 新增 `path:start-end` 行号切片与 UTF-8 安全截断；`run_team` / `multi_model_review` 新增 `git_diff=True` 只读变更审查；`run_team` 新增 `output_format="structured"` 规范化输出模式。
- **敏感文件防外泄护栏**：`_attach_files` 自动拦截 `.env*`、`bridge.env`、`*.pem`、`*.key`、`id_rsa`、`auths/*` 等凭据路径，阻止误发至第三方云模型。
- **看板智能按需展示与性能优化**：默认隐藏未配置/禁用后端卡片并提供右上角「显示全部 / 仅看已配置」切换；新增 Anthropic 卡片；新增 `ENABLE_CODEX=0` 默认关闭 Codex 子进程探测与 `WB2API_MAX_CONCURRENCY` 可配置并发；消除 `usage_log.jsonl` 重复读取并加入 2MB 自动轮转。
- **自动化测试与 CI**：新增 `tests/test_server.py` 单元测试与 `.github/workflows/ci.yml`。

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
