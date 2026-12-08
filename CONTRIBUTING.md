# 参与贡献 / Contributing to agy-multi-model-collab

感谢你关注并愿意为 **agy-multi-model-collab** 做出贡献！无论是提交 Bug 报告、新增合规模型后端、完善审查剧本、优化额度看板界面，还是补充测试与文档，都非常欢迎。

Thank you for your interest in contributing to **agy-multi-model-collab**! Bug reports, new compliant provider integrations, review playbooks, dashboard UI refinements, tests, and documentation improvements are all welcome.

---

## 1. 欢迎贡献的方向 / What We Welcome

- **新增官方/标准兼容后端**：支持官方 OpenAI 兼容或 Anthropic 兼容 API（如免费档云厂商、本地 Ollama / vLLM 等），并配套 Mock 单元测试。
- **扩展场景审查剧本**：向 `skills/multi-model-collab/references/playbooks.md` 补充高质量垂直领域剧本（如前端性能、数据库迁移、统计方法核查等）。
- **增强调度与容错能力**：改进 SSE 流式兼容、TTFB 熔断、动态选路、额度提醒准确性与跨平台（Windows / macOS / Linux）体验。
- **优化交互额度看板 UI**：改进 `ui/app.ts` 与 `ui/build.mjs` 的可读性、主题适配与无障碍体验。
- **文档与测试**：补充 `tests/test_server.py` 边界用例、更新 `README.md` 与跨平台排坑指南。

---

## 2. 不可逾越的红线 / Scope & Compliance Boundaries

为了保护用户账号安全、隐私与开源合规，**以下类型的 PR 或 Issue 将被直接拒绝**：

1. **严禁提交任何真实密钥或个人隐私**：绝不可在代码、测试、截图或 Issue 中包含真实 API Key、Token、Cookie、`bridge.env`、`usage_log.jsonl`、账号凭据目录（如 `auths/`）或本机私有路径。
2. **严禁绕过宿主边界与访问控制**：不接受任何尝试提取、逆向、窃取或反代 Google Antigravity 宿主私有凭据/未公开接口的代码；与 Antigravity 内置 Claude/Gemini 额度的联动仅允许通过官方原生子智能体或 `/swarm` 工作流文档化引导。
3. **严禁绕过反爬/验证/限流**：不接受任何自动破解 CAPTCHA、绕过平台风控校验或恶意刷号的功能。
4. **尊重上游项目独立性**：本仓库仅作为 Antigravity 侧的 MCP 编排桥接层，**不得内置或重新分发** `Ebony-Vinyl/dsh-our-free-model`、`deepseek-ai/deepseek-harness`、`workbuddy2api-panel` 等上游项目的源码或二进制文件。
5. **保持安全默认项**：不得削弱 `_is_sensitive_path` 敏感文件外发/落盘拦截护栏；保持 `ENABLE_CODEX=0` 默认关闭（不主动推荐将个人 ChatGPT/GPT 订阅长期桥接入 Antigravity）。

---

## 3. 本地开发环境搭建 / Development Setup

### 环境要求
- **Python 3.10+**（CI 使用 Python 3.12）
- **Node.js 20+**（仅修改 `ui/` 看板源码时需要，普通后端/文档修改无需安装 Node.js）

### 拉取与安装依赖

```bash
# 1. Fork 本仓库后克隆你的 Fork
git clone https://github.com/<你的用户名>/agy-multi-model-collab.git
cd agy-multi-model-collab

# 2. 创建功能分支（不要直接在 main 分支开发）
git checkout -b feat/your-feature-name

# 3. 安装 Python 依赖（注意锁定 mcp<2）
pip install -r scripts/requirements.txt
```

### 如修改了前端看板 UI（`ui/app.ts` / `ui/build.mjs`）

`scripts/quota_app.html` 是预打包单文件产物（方便普通用户零 Node.js 开箱即用）。**凡修改 `ui/` 源码，提 PR 前必须重新构建并一并提交更新后的 `scripts/quota_app.html`**：

```bash
cd ui
npm install
npm run build
cd ..
```

*(切勿将 `ui/node_modules/` 提交到仓库。)*

---

## 4. 代码与 Skill 编写规范 / Coding & Skill Guidelines

- **Skill 渐进式披露原则（Progressive Disclosure）**：
  - 保持主指令文件 `skills/multi-model-collab/SKILL.md` 精简（建议控制在 **100 行以内**），只放核心护栏、触发/排除边界与路由速查；
  - 较长的领域模板、Prompt 剧本或操作手册请放入 `skills/multi-model-collab/references/`，按需加载。
- **单一真源（Single Source of Truth）**：不要在 `SKILL.md` 中硬编码易过时的具体模型路线，具体团队列表以 `scripts/server.py` 与 `teams.json`（通过 `list_teams()` 查询）为准。
- **不破坏向后兼容**：新增 MCP 工具参数务必提供默认值，避免破坏已有脚本与工作流调用。
- **测试先行 / 同步补测**：新增路由、协议解析、安全拦截或配额告警逻辑时，请在 `tests/test_server.py` 中补充基于 `httpx.MockTransport` 或 `unittest.mock` 的离线单元测试（单元测试不得依赖真实外部网络或真实 API Key）。

---

## 5. 提交前自检清单 / Pre-PR Verification

提 Pull Request 前，请确保以下命令在本地全部通过（与 `.github/workflows/ci.yml` 保持一致）：

```bash
# 1. 校验全部 JSON 清单与 Python 语法
python -c "import json, pathlib; [json.loads(pathlib.Path(p).read_text(encoding='utf-8')) for p in ('plugin.json', 'mcp_config.json', 'ui/package.json', 'scripts/teams.example.json')]"
python -m py_compile scripts/server.py tests/test_server.py

# 2. 运行全部单元测试
python -m unittest discover -s tests -v

# 3. 检查工作区无密钥残留（确认 bridge.env / usage_log.jsonl 未被追踪）
git status
```

### Commit Message 规范（Conventional Commits）

建议使用清晰的语义化提交前缀：
- `feat:` 新增功能或后端支持（如 `feat: add ollama local provider support`）
- `fix:` 修复 Bug 或兼容性问题（如 `fix: handle empty SSE delta chunks`）
- `docs:` 文档、`README.md`、`SKILL.md` 或剧本更新
- `test:` 补充或改进单元测试
- `chore:` CI、依赖或构建脚本维护

---

## 6. Pull Request 与 Issue 流程 / Submitting PRs & Issues

1. **提 Issue 前**：
   - 请先搜索现有 Issue 避免重复；
   - 若问题属于上游本地网关本身（如 `dsh-our-free-model` 的渠道登录或 `wb2api-panel` 的签到逻辑），请直接向对应上游仓库反馈；
   - 使用仓库提供的 Bug Report / Feature Request 表单，切勿粘贴真实 API Key 或未脱敏日志。
2. **提 Pull Request**：
   - 保持单个 PR 职责聚焦（一次只解决一个明确问题或新增一个特性）；
   - 按 PR 模板如实填写改动说明与自检项；
   - 等待 GitHub Actions CI（语法、单元测试、MCP stdio 握手）全部变绿后等待维护者审阅。

---

## 许可证 / License

向本仓库提交贡献即表示你同意你的代码与文档按本项目的 [MIT License](./LICENSE) 开源发布。
