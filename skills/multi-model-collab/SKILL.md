---
name: multi-model-collab
description: >-
  Orchestrate multi-model blind cross-reviews, LLM-Council anonymous peer
  debates, and quota monitoring led by Antigravity's host model (recommended:
  Gemini as lead coordinator) via the `multi-model-bridge` MCP server. Use when
  the user asks to cross-review, audit, critique, stress-test, or get a second
  opinion on code, git diffs, math derivations, architecture choices, or
  manuscripts, OR asks to view remaining balances and low-quota alerts (自动审一下
  / 把把关 / 核心团 / 论文审稿团 / 代码团 / 红队团 / 极速团 / 消积分团 / 白嫖团 /
  匿名互评 / 额度窗口 / 多模型额度). DO NOT USE for trivial edits, single-line
  syntax lookups, routine formatting, or general web searches where the host
  model alone is faster and sufficient.
---

# Lead-Coordinator Multi-Model Workflow

Adopt the **Antigravity Lead-Coordinator Pattern** (recommended: **Antigravity Gemini** as lead coordinator / Chairman):

## 1. Core Guardrails

- **Default Review-Only (Non-Mutating)**: Requests to review, audit, critique, or check (`审一下 / 把把关 / 看看`) are **read-only**. Produce the evidence-backed verdict first; do **not** edit workspace files unless the user explicitly authorizes revision (`审完直接改 / 修掉 P0`).
- **Anti-Performative Verification (`READ -> VERIFY -> EVALUATE -> EXECUTE`)**: Never use performative agreement phrases (*"Great catch! Fixing immediately."*). Read all external opinions completely, verify every concrete claim against real local files or test runs, evaluate whether it genuinely applies to this repository/manuscript, and only then apply minimal verified patches.
- **Protect Unique Findings**: Classify issues into **Unanimous (2+ models, high confidence)** and **Unique (1 model only)**. Never discard a Unique finding by majority vote—single-model catches often reflect distinct model-family strengths (e.g., off-by-one math/logic bugs), so verify every Unique P0/P1 claim against local files first.
- **2-Round Closed-Loop Cap**:
  - **Round 1**: Call `run_team(prompt=..., team="auto", ...)` for independent blind reviews (all reviewers work in isolation without seeing peer drafts).
  - **Round 2 (Cap at 2 rounds)**: Only after authorized P0/P1 fixes on core logic/formulas, optionally run `run_team(team="fast", git_diff=True, ...)` strictly for regression verification (forbid new scope creep) and mark each prior P0/P1 as `RESOLVED`, `PARTIAL`, `OPEN`, or `REGRESSED` from current file/test evidence.

## 2. Smart Routing & LLM-Council Peer Review

Call `list_teams()` whenever you need the exact live roster (including user customizations in `${PLUGIN_DATA}/teams.json`). Prefer `team="auto"` unless the user specifies an intent:

| Intent / Trigger | `team` | When to Use |
| :--- | :--- | :--- |
| 自动选团 / 帮我审一下 / 把把关 | `auto` | Default: infers `code` / `paper` / `fast` / `redteam` / `daily_free` / `credits` / `core` + output format |
| 核心团 / 默认联审 | `core` | Balanced 3-family cross-review for general tasks |
| 代码团 / 找 Bug | `code` | Code, algorithms, security, and git diff audits |
| 论文审稿团 / 数模核查 | `paper` | Academic manuscripts, equations, notation, and experimental validity |
| 红队团 / 终审压测 | `redteam` | Pre-delivery 6-family adversarial stress test |
| 极速团 / 改后回归 | `fast` | Fast second opinion or Round-2 regression check |
| 消积分团 / 白嫖团 | `credits` / `daily_free` | Burn expiring WorkBuddy credits first / zero-cost daily-reset free pool |

- **LLM-Council Anonymous Peer Review (`peer_review=True`)**: Reserve for high-stakes architecture choices, pre-submission paper sign-off, or deep P0 conflicts. Stage 2 strips model/role names (`Expert A / B / C`) and runs a blind cross-examination before you synthesize as Chairman. Keep `peer_review=False` for routine checks to stay fast.
- **Minimum Context Packing**: Pass `git_diff=True, workdir=<repo>` or exact line slices `file_paths=["path:start-end"]`; put caller signatures/tracebacks (code) or 2–3 lines of goal + symbol glossary + venue standard (papers) in `extra_context`. Load only the matching domain template from [references/playbooks.md](references/playbooks.md). Use `save_report_path` on heavy `paper`/`redteam` runs to archive raw transcripts cleanly.

## 3. Quota Alerts, Auto-Downgrade & Built-In Claude Boundaries

- **Proactive Quota Alerts**: Always surface any `⚠️ 额度与限流提醒` banner returned by tools. On `402`/`429` or low-balance alerts, auto-switch subsequent review rounds to `team="daily_free"` (or `team="credits"` when expiring credits are flagged). After 2+ heavy review rounds, suggest `/compact` to keep lead-coordinator context crisp.
- **Antigravity Built-In Quota (Claude / Gemini)**: Never extract or reverse-proxy private host credentials from external MCP code. Use official paths only: (a) parallel native read-only `invoke_subagent(TypeName="research", ...)` alongside `run_team`; (b) assign a read-only Claude worker via native `swarm` **only when the user explicitly invokes `/swarm`** for high-leverage final sign-off; or (c) direct `ask_anthropic` / `anthropic:<model>` when `ANTHROPIC_API_KEY` is configured in `bridge.env`.
- **GPT / Codex Caution**: Do not proactively bridge personal ChatGPT/GPT subscriptions into Antigravity for routine use; only use `include_codex=True` or `ask_codex` when explicitly requested.
- **Secret Hygiene**: Never read, print, or ask the user to paste secret keys. Sensitive paths (`.env*`, `bridge.env`, `*.pem`, `*.key`, `auths/*`) are automatically blocked from `file_paths` and `save_report_path`.

## 4. Required Chairman Output Format

Start with a compact 4-line header, then four evidence-backed sections (add **Cross-Round Status** only on Round 2):

```text
MODE: [Review-Only / Authorized-Edit] | TEAM: [team + peer_review] | PLAYBOOK: [domain or none]
SCOPE: [files/slices or git diff] | QUOTA: [OK or alert summary]
```

1. **共识实锤（Unanimous Confirmed）** — verified issues flagged by 2+ models.
2. **独苗核查与分歧裁决（Unique Findings & Disagreements）** — single-model catches and conflicts after local file/test verification.
3. **已核查驳回的误报（Dismissed False Positives）** — 1-line factual reason per dismissed claim.
4. **优先级修改清单（P0 / P1 / P2 Action List）** — minimal bounded fixes (in Review-Only mode, ask before editing).
