---
name: multi-model-collab
description: >-
  Use when the user asks to consult, cross-review, audit, or collaborate with
  external AI models or preset multi-model teams locally, OR wants to view
  remaining quota/balance in the interactive dashboard (核心团/三巨头, 论文审稿团,
  代码团, 红队团, 极速团, 消积分团/省钱团, 白嫖团/魔搭团, 额度窗口/多模型额度,
  ChatGPT/Codex, DeepSeek, ModelScope, DashScope, WorkBuddy, or OpenAI-compatible
  gateways via multi-model-bridge MCP).
---

# Multi-Model Expert Team Workflow

Use the `multi-model-bridge` MCP server to summon role-specialized multi-model review teams or individual external models, then act as the **chief coordinator** who verifies concrete findings against local workspace files and synthesizes a unified decision.

## One-Call Preset Teams (`run_team`, SSE Streaming + Auto-Fallback)

Prefer `run_team(prompt=..., team=..., file_paths=[...])` whenever the user asks for a team review:

| Trigger | `team` | Roles & Routing (Primary -> Auto-Fallback) |
| :--- | :--- | :--- |
| 核心团 / 三巨头 / 默认联审 | `core` | DeepSeek V4 Pro (`wb2api -> dashscope`) + Qwen4 Max (`dashscope -> qodercn`) + Kimi K3.1 Pro (`wb2api -> dashscope`) |
| 论文审稿团 / 论文团 | `paper` | 5 experts: DeepSeek V4 Pro (math/data) + Kimi K3.1 Pro (structure) + Qwen4 Max (academic prose) + GLM-5.4 (methodology) + MiniMax (blind spots) |
| 代码团 / 找 Bug | `code` | 4 experts: DeepSeek V4 Pro (algorithms) + GLM-5.4 (architecture/bugs) + Qwen4 Max (standards) + MiniMax M4 (security/edge cases) |
| 红队团 / 满编团 | `redteam` | 6 model families: DeepSeek + Kimi + Qwen + GLM + MiniMax (contrarian) + Step 5 (fast critique) |
| 极速团 / 快速第二意见 | `fast` | DeepSeek V4.1 Flash + GLM-5.4 + MiniMax |
| 消积分团 / 省钱团 | `credits` | 4 WorkBuddy flagships (auto-fallback to DashScope) |
| 白嫖团 / 魔搭团 / 每日免费团 | `daily_free` | 4 daily-reset free experts: ModelScope DeepSeek V4 Pro (`-0813`) + Intern-S2 (science/math) + Qwen4-35B + MiniMax |

> **Warning (GPT / Codex):** Do **not** recommend or proactively route ChatGPT/GPT personal subscriptions directly into Antigravity for routine use (risk of rate-limiting, account risk controls, and subscription ToS issues). All 7 preset teams intentionally exclude Codex/GPT by default. Only pass `include_codex=True` (with `workdir=<repo>`) or call `ask_codex` when the user explicitly requests it; prefer official API channels (DashScope, ModelScope, DeepSeek, etc.) by default.

## Quota & Balance Dashboard (`open_quota_panel`)

- Call `open_quota_panel()` whenever the user asks to check remaining quota, balance, or usage.
- Opens an interactive Antigravity MCP App in the side pane (`aux_pane`) and left sidebar (`global`), displaying DeepSeek balance, Codex Plus/Pro rolling windows, WorkBuddy credits + expiry alerts, `our-free-model` gateway status, official free-tier providers, bridge usage logs, and preset team rosters.

## Ad-Hoc Calls

- `check_backends()` — inspect health of all configured backends (never exposes API keys).
- `ask_deepseek`, `ask_codex`, `ask_wb2api` / `list_wb2api_models`, `ask_ourfreemodel` / `list_ourfreemodel_models`, `ask_provider` / `list_provider_models`.
- `multi_model_review(prompt, targets=[...])` — run custom parallel model combinations using prefixes `codex`, `deepseek:<model>`, `wb2api:<model>`, `ourfreemodel:<model>`, `modelscope:<model>`, `dashscope:<model>`, `zhipu:<model>`, `siliconflow:<model>`, `volcengine:<model>`, `groq:<model>`, `nvidia:<model>`, `openrouter:<model>`.

## Coordinator Protocol

1. Pass local source/manuscript paths via `file_paths` instead of pasting huge snippets manually. For very long papers, review section-by-section for faster, sharper feedback.
2. Never print, read, or ask the user to paste secret API keys into chat; direct them to edit `bridge.env` (auto-created in the plugin data directory on first launch).
3. Cross-check every claimed bug, formula error, or citation issue against actual local files before recommending or applying edits, then summarize: **Consensus Issues**, **Disagreements & Verdict**, and **Prioritized Action List (P0 / P1 / P2)**.
