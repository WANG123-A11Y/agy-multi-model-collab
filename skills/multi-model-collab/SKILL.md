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

1. **Host Model Leads Execution & Verification**: Antigravity's host model owns planning, full-repo reads, editing, tests, and fact-checking every external claim against real files before applying edits. External models focus on **cross-review, math/logic audits, counterexamples, and blind-spot hunting**—never blindly paste large external rewrites.
2. **Automatic Cross-Review (`team="auto"`) & 2-Round Cap**:
   - **Round 1**: Call `run_team(prompt=..., team="auto", ...)` automatically whenever the user asks to review/audit/check code, diffs, formulas, or manuscript sections (auto-picks `code` / `paper` / `fast` / `redteam` / `daily_free` / `credits` / `core` + `structured` output).
   - **Round 2 (Cap at 2 rounds)**: Only after fixing P0/P1 issues on core code/formulas, optionally run `run_team(team="fast", git_diff=True, ...)` strictly to verify the fix introduced no regressions—forbid new scope creep and stop after Round 2.
3. **High-Disagreement Cross-Examination**: Only when Round-1 experts directly contradict each other on a **P0** issue and local inspection remains inconclusive, anonymize both sides (`Expert A` vs `Expert B`) and run one focused 2-model tie-breaker via `multi_model_review`.
4. **Minimum Sufficient Context Packing** (prevents false positives):
   - **Code**: Pass `git_diff=True, workdir=<repo>` or `file_paths=["path:start-end"]` + put caller signatures / tracebacks / test output in `extra_context`.
   - **Papers / Math**: Slice one section (`paper.tex:start-end`) + put 2–3 lines of goal, symbol glossary, and target standard in `extra_context`.
   - Load domain templates on demand from [references/playbooks.md](references/playbooks.md) only for the active task type.
   - Pass `save_report_path` when running large `paper`/`redteam` reviews to archive raw transcripts cleanly without bloating chat.
5. **Proactive Quota Alerts & Auto-Downgrade**:
   - Always surface any `⚠️ 额度与限流提醒` banner returned by tools.
   - If a paid/limited channel hits `402`/`429` or low balance, automatically switch subsequent review rounds to `team="daily_free"` (daily-reset ModelScope pool); if WorkBuddy expiring credits are flagged, prefer `team="credits"`.
   - After 2+ heavy multi-model review rounds (`paper`/`redteam`), gently suggest running `/compact` to keep lead-coordinator context sharp.

## Preset Teams (`run_team`, `team="auto"` Default)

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

> **Warning (GPT / Codex):** Do **not** proactively bridge ChatGPT/GPT personal subscriptions into Antigravity for routine use (rate-limit, risk-control, and ToS risks). All preset teams exclude Codex/GPT; only use `include_codex=True` or `ask_codex` when the user explicitly requests it.

## Collaborating with Antigravity's Built-In Quota (Claude / Gemini)

Never extract or reverse-proxy Antigravity's private host credentials from external MCP code. Use official paths only:
1. **Single-Session Parallel**: Run `run_team(...)` alongside Antigravity's native read-only `invoke_subagent(TypeName="research", ...)` in the same turn, then synthesize both.
2. **`/swarm` Claude Sign-Off**: Reserve Antigravity's Claude quota for final architecture/manuscript sign-off; when the user explicitly invokes `/swarm`, assign a read-only Claude worker alongside external `run_team`. *(Never start a swarm unprompted.)*
3. **Direct Anthropic API**: Fill `ANTHROPIC_API_KEY` (and optional `ANTHROPIC_BASE_URL`) in `bridge.env` to use `ask_anthropic`, `anthropic:<model>`, or custom `${PLUGIN_DATA}/teams.json`.

## Tools & Security

- `open_quota_panel()` — interactive Quota & Alerts dashboard (`aux_pane` + `global`; hides unconfigured backends by default).
- `check_backends()`, `list_teams()`, `ask_anthropic`, `ask_deepseek`, `ask_wb2api`, `ask_ourfreemodel`, `ask_provider`, `multi_model_review`.
- Sensitive files (`.env*`, `bridge.env`, `*.pem`, `*.key`, `auths/*`) are automatically blocked from `file_paths` and `save_report_path`. Never read, print, or ask the user to paste secret keys into chat.

## Required Verdict Format

After cross-checking every external finding against real local files, present 4 concise sections:
1. **共识实锤（Confirmed Consensus）** — verified issues flagged by multiple experts.
2. **分歧与主控裁决（Disagreements & Verdict）** — conflicting views + your evidence-backed decision (or tie-breaker outcome).
3. **已核查驳回的误报（Dismissed False Positives）** — 1-line factual reason per dismissed claim so nothing looks silently ignored.
4. **优先级修改清单（P0 / P1 / P2 Action List）** — minimal, actionable fixes ready to execute or approve.
