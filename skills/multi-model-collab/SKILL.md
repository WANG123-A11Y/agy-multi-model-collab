---
name: multi-model-collab
description: >-
  Use when the user asks to consult, cross-review, audit, check, or collaborate
  with external AI models or preset multi-model teams locally, OR finishes key
  code/paper milestones needing automatic cross-review led by Antigravity's
  host model (recommended: Gemini as lead coordinator), OR wants to view
  remaining quota/balance and low-quota alerts in the interactive dashboard
  (自动审一下/把把关/核心团/论文审稿团/代码团/红队团/极速团/消积分团/白嫖团/
  额度窗口/多模型额度, Anthropic Claude, DeepSeek, ModelScope, DashScope,
  WorkBuddy, or OpenAI-compatible gateways via multi-model-bridge MCP).
---

# Lead-Coordinator Multi-Model Workflow

Adopt the **Antigravity Lead-Coordinator Pattern** (recommended: **Antigravity Gemini** as lead coordinator):

1. **Host Model Leads Execution & Verification**: Antigravity's host model owns planning, full-repo reads, editing files, running tests, and verifying every external claim against real files before changing anything. External models focus on **cross-review, math/logic verification, counterexamples, and blind-spot hunting**—never blindly paste large external rewrites.
2. **Automatic Cross-Review Calling (`team="auto"`)**: Whenever the user asks to review/audit/check code, diffs, formulas, or manuscript sections—or after completing a major code/paper milestone when review is requested—automatically call `run_team(prompt=..., team="auto", ...)` without forcing the user to remember team IDs:
   - Code / Git changes -> auto-selects `code` + `structured` output (pass `git_diff=True, workdir=<repo>` for working-tree edits or `file_paths=["path:start-end"]` for targeted slices).
   - Academic paper / math modeling -> auto-selects `paper` + `structured` output (review section-by-section via line slices).
   - Quick sanity check -> `fast`; final pre-delivery stress test -> `redteam`; zero-cost daily pool -> `daily_free`.
3. **Proactive Low-Quota & Rate-Limit Alerts**: `run_team`, `multi_model_review`, and `open_quota_panel` automatically detect low balances, expiring WorkBuddy credits, daily high token usage, and HTTP 402/429 quota errors, prepending a `⚠️ 额度与限流提醒` banner. **Always surface these alerts prominently to the user** and recommend switching to `team="daily_free"` (daily-reset ModelScope free pool) or opening `open_quota_panel` / `Usage Monitor` when quota runs low.
4. **Reserve Antigravity Claude for High-Leverage Decisions**: Keep routine orchestration on Antigravity Gemini + external free/credit pools; bring in Antigravity's built-in Claude quota for final architecture sign-off or high-stakes reviews via `/swarm` (only when the user invokes `/swarm`) or via `ask_anthropic` when `ANTHROPIC_API_KEY` is configured.

## One-Call Preset Teams (`run_team`, `team="auto"` Default)

Prefer `run_team(prompt=..., team="auto", file_paths=[...])` (or specify an explicit `team` below):

| Trigger | `team` | Roles & Routing (Primary -> Auto-Fallback) |
| :--- | :--- | :--- |
| 自动选团 / 帮我审一下 / 把把关 | `auto` | Auto-picks `code` / `paper` / `fast` / `redteam` / `daily_free` / `credits` / `core` from files, `git_diff`, and prompt |
| 核心团 / 三巨头 / 默认联审 | `core` | DeepSeek V4 Pro (`wb2api -> dashscope`) + Qwen4 Max (`dashscope -> qodercn`) + Kimi K3.1 Pro (`wb2api -> dashscope`) |
| 论文审稿团 / 论文团 | `paper` | 5 experts: DeepSeek V4 Pro (math/data) + Kimi K3.1 Pro (structure) + Qwen4 Max (academic prose) + GLM-5.4 (methodology) + MiniMax (blind spots) |
| 代码团 / 找 Bug | `code` | 4 experts: DeepSeek V4 Pro (algorithms) + GLM-5.4 (architecture/bugs) + Qwen4 Max (standards) + MiniMax M4 (security/edge cases) |
| 红队团 / 满编团 | `redteam` | 6 model families: DeepSeek + Kimi + Qwen + GLM + MiniMax (contrarian) + Step 5 (fast critique) |
| 极速团 / 快速第二意见 | `fast` | DeepSeek V4.1 Flash + GLM-5.4 + MiniMax |
| 消积分团 / 省钱团 | `credits` | 4 WorkBuddy flagships (auto-fallback to DashScope) |
| 白嫖团 / 魔搭团 / 每日免费团 | `daily_free` | 4 daily-reset free experts: ModelScope DeepSeek V4 Pro (`-0813`) + Intern-S2 (science/math) + Qwen4-35B + MiniMax |

> **Warning (GPT / Codex):** Do **not** recommend or proactively route ChatGPT/GPT personal subscriptions directly into Antigravity for routine use (risk of rate-limiting, account risk controls, and subscription ToS issues). All 7 preset teams intentionally exclude Codex/GPT by default. Only pass `include_codex=True` (with `workdir=<repo>`) or call `ask_codex` when the user explicitly requests it; prefer official API channels (DashScope, ModelScope, DeepSeek, Anthropic, etc.) by default.

## Collaborating with Antigravity's Built-In Quota (Claude / Gemini)

Never attempt to extract, reverse-proxy, or invoke Antigravity's private host credentials from external MCP code. Instead, combine Antigravity's built-in quota with external review teams using official, sanctioned paths:

1. **Single-Session Hybrid Review (Parallel Subagent + External Team)**: When the user asks to include Antigravity's own built-in model/Claude quota alongside the review team, launch `run_team(...)` **in parallel** with Antigravity's native read-only `invoke_subagent(TypeName="research", ...)` in the same turn, then synthesize both perspectives together.
2. **`/swarm` Multi-Model Claude Collaboration**: When the user explicitly starts a `/swarm` session, assign Antigravity's built-in Claude model to a dedicated read-only reviewer worker via the native `swarm` tool (legitimately consuming the user's Antigravity Claude quota) while external experts run via `run_team`. *(Never start a swarm unprompted—only when the user explicitly invokes `/swarm`.)*
3. **Direct Anthropic Messages API (`ask_anthropic` / `anthropic:<model>`)**: When the user supplies their own `ANTHROPIC_API_KEY` (and optional `ANTHROPIC_BASE_URL`) in `bridge.env`, call `ask_anthropic`, target `anthropic:claude-sonnet-4-6` in `multi_model_review`, or include it in `${PLUGIN_DATA}/teams.json`.

## Quota & Balance Dashboard (`open_quota_panel`)

- Call `open_quota_panel()` whenever the user asks to check remaining quota, balance, or usage.
- Opens an interactive Antigravity MCP App in the side pane (`aux_pane`) and left sidebar (`global`). Unconfigured/disabled backends stay hidden by default (with a "显示全部" toggle).

## Ad-Hoc Calls & Power Features

- `check_backends()` — inspect health of all configured backends & `teams.json` status (never exposes API keys).
- `ask_anthropic`, `ask_deepseek`, `ask_wb2api` / `list_wb2api_models`, `ask_ourfreemodel` / `list_ourfreemodel_models`, `ask_provider` / `list_provider_models`, `ask_codex` (opt-in only).
- `multi_model_review(prompt, targets=[...], git_diff=False)` — supports `anthropic:<model>` / `claude:<model>`, `deepseek:<model>`, `wb2api:<model>`, `ourfreemodel:<model>`, `modelscope:<model>`, `dashscope:<model>`, `zhipu:<model>`, `siliconflow:<model>`, `volcengine:<model>`, `groq:<model>`, `nvidia:<model>`, `openrouter:<model>`.
- **Line slices & Git Diff**: Pass `file_paths=["path/to/file.py:120-260"]` to review exact line ranges, or pass `git_diff=True, workdir="<repo>"` to review staged/unstaged changes without sending entire files. Sensitive files (`.env*`, `bridge.env`, `*.pem`, `*.key`, `auths/*`, etc.) are automatically blocked.
- **Structured Output & Custom Teams**: Pass `output_format="structured"` to `run_team` for strict `[P0/P1/P2 | Location | Evidence | Fix]` findings; users can customize or add teams via `${PLUGIN_DATA}/teams.json` (see `scripts/teams.example.json`).

## Coordinator Protocol

1. Prefer `file_paths` with line slices (`file:start-end`) or `git_diff=True` instead of pasting huge snippets manually. For very long papers, review section-by-section for faster, sharper feedback.
2. Never print, read, or ask the user to paste secret API keys into chat; direct them to edit `bridge.env` (auto-created in the plugin data directory on first launch).
3. Cross-check every claimed bug, formula error, or citation issue against actual local files before recommending or applying edits, then summarize: **Consensus Issues**, **Disagreements & Verdict**, and **Prioritized Action List (P0 / P1 / P2)**.
