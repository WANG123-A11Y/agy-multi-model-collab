"""Local Multi-Model Collaboration MCP Server & Quota Dashboard for Antigravity.

Bridges multiple user-configured backends over stdio MCP with SSE streaming,
automatic failover, and a native interactive Antigravity MCP App UI:
1. ChatGPT / Codex CLI (`codex exec`, read-only sandbox by default)
2. Official DeepSeek API (`https://api.deepseek.com/v1`)
3. DeepSeek Harness `our-free-model` local OpenAI-compatible gateway
4. WorkBuddy2API (`wb2api-panel`) local OpenAI-compatible gateway
5. Official OpenAI-compatible cloud free tiers (ModelScope, Alibaba DashScope,
   Zhipu AI, SiliconFlow, Volcengine Ark, GroqCloud, NVIDIA NIM, OpenRouter)

Secrets are loaded dynamically on each call from OS environment variables or
`bridge.env` (in `--data-dir` / `BRIDGE_ENV_PATH` / sibling directory), and are
never returned in tool responses.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
try:
    from mcp.server.fastmcp import FastMCP
except ModuleNotFoundError:
    from mcp.server.mcpserver import MCPServer as FastMCP  # type: ignore[no-redef]
from mcp.types import CallToolResult, TextContent

BASE_DIR = Path(__file__).resolve().parent


def _resolve_runtime_paths() -> tuple[Path, Path, Path]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--data-dir", default="")
    known, _ = parser.parse_known_args(sys.argv[1:])

    data_dir = Path(known.data_dir).expanduser().resolve() if known.data_dir.strip() else BASE_DIR
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        data_dir = BASE_DIR

    env_override = os.environ.get("BRIDGE_ENV_PATH", "").strip()
    env_file = Path(env_override).expanduser().resolve() if env_override else (data_dir / "bridge.env")
    if not env_file.is_file():
        example_file = BASE_DIR / "bridge.env.example"
        if example_file.is_file():
            try:
                env_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(example_file, env_file)
            except OSError:
                pass
    usage_file = data_dir / "usage_log.jsonl"
    teams_override = os.environ.get("TEAMS_CONFIG_PATH", "").strip()
    teams_file = Path(teams_override).expanduser().resolve() if teams_override else (data_dir / "teams.json")
    return env_file, usage_file, teams_file


ENV_FILE, USAGE_LOG_FILE, TEAMS_FILE = _resolve_runtime_paths()
QUOTA_HTML_FILE = BASE_DIR / "quota_app.html"
QUOTA_APP_URI = "ui://multi-model-bridge/quota.html"

QUOTA_PANE_META: dict[str, Any] = {
    "ui": {"resourceUri": QUOTA_APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "多模型额度"},
            {"type": "global", "title": "多模型额度"},
        ]
    },
}
APP_AND_MODEL_META: dict[str, Any] = {"ui": {"visibility": ["app", "model"]}}

DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_ANTHROPIC_BASE_URL = "https://api.anthropic.com"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-6"
DEFAULT_OURFREEMODEL_BASE_URL = "http://127.0.0.1:18326/v1"
DEFAULT_WB2API_BASE_URL = "http://127.0.0.1:7863/v1"
DEFAULT_WB2API_DIR = ""
_WB2API_SEM: asyncio.Semaphore | None = None
_WB2API_SEM_LIMIT: int = 0
_STREAM_USAGE_PROVIDERS = {
    "deepseek",
    "dashscope",
    "modelscope",
    "siliconflow",
    "zhipu",
    "openrouter",
    "groq",
}
_USAGE_LOG_MAX_BYTES = 2 * 1024 * 1024
_USAGE_LOG_KEEP_LINES = 2000
_SENSITIVE_NAME_RE = re.compile(
    r"(^|/)(?:\.env(?:\.[^/]+)?|bridge\.env|.*\.pem|.*\.key|.*\.p12|.*\.pfx|"
    r"id_rsa(?:\.pub)?|id_ed25519(?:\.pub)?|\.netrc|\.npmrc|\.pypirc|"
    r"credentials(?:\.[^/]+)?|.*secret.*|.*credential.*|auth\.json)$",
    re.IGNORECASE,
)
_SENSITIVE_DIR_PARTS = {".ssh", ".aws", ".gnupg", ".codex", "auths"}
_LINE_SLICE_RE = re.compile(r"^(.*):(\d+)-(\d+)$")
_QUOTA_ERR_RE = re.compile(
    r"(?:HTTP\s*(?:402|429|529)\b|insufficient[\s_]+(?:balance|credits?|quota|funds)|"
    r"quota[\s_]*(?:exceeded|exhausted|limit)|rate[\s_]*limit|too many requests|"
    r"credit(?:s)?\s*(?:exhausted|insufficient|expired)|billing|余额不足|额度不足|配额|超限)",
    re.IGNORECASE,
)
_CODE_EXTS = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".c", ".cc", ".cpp",
    ".h", ".hpp", ".java", ".kt", ".cs", ".rb", ".php", ".swift", ".m", ".sh", ".ps1",
    ".sql", ".yaml", ".yml", ".json", ".toml", ".vue", ".svelte", ".html", ".css",
}
_PAPER_EXTS = {".tex", ".bib", ".md", ".rst", ".rmd", ".qmd"}
_DS_BALANCE_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_DS_BALANCE_TTL_SEC = 600.0

EXTRA_PROVIDERS: dict[str, dict[str, str]] = {
    "modelscope": {
        "label": "魔搭社区 ModelScope",
        "env_key": "MODELSCOPE_API_KEY",
        "env_url": "MODELSCOPE_BASE_URL",
        "default_url": "https://api-inference.modelscope.cn/v1",
        "quota_note": "每日免费约 2,000 次（深度旗舰约 200 次，次日重置）",
    },
    "dashscope": {
        "label": "阿里云百炼 DashScope",
        "env_key": "DASHSCOPE_API_KEY",
        "env_url": "DASHSCOPE_BASE_URL",
        "default_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "quota_note": "新号每模型 100 万 Token（建议开用完即停）",
    },
    "zhipu": {
        "label": "智谱 AI 开放平台",
        "env_key": "ZHIPU_API_KEY",
        "env_url": "ZHIPU_BASE_URL",
        "default_url": "https://open.bigmodel.cn/api/paas/v4",
        "quota_note": "Flash 系列永久免费，新号送体验包",
    },
    "siliconflow": {
        "label": "硅基流动 SiliconFlow",
        "env_key": "SILICONFLOW_API_KEY",
        "env_url": "SILICONFLOW_BASE_URL",
        "default_url": "https://api.siliconflow.cn/v1",
        "quota_note": "部分开源模型永久免费 + 新号体验金",
    },
    "volcengine": {
        "label": "火山方舟 Volcengine",
        "env_key": "VOLCENGINE_API_KEY",
        "env_url": "VOLCENGINE_BASE_URL",
        "default_url": "https://ark.cn-beijing.volces.com/api/v3",
        "quota_note": "豆包 / DeepSeek 新人免费额度",
    },
    "groq": {
        "label": "GroqCloud",
        "env_key": "GROQ_API_KEY",
        "env_url": "GROQ_BASE_URL",
        "default_url": "https://api.groq.com/openai/v1",
        "quota_note": "官方免费档高速推理（限 TPM/RPD）",
    },
    "nvidia": {
        "label": "NVIDIA NIM",
        "env_key": "NVIDIA_API_KEY",
        "env_url": "NVIDIA_BASE_URL",
        "default_url": "https://integrate.api.nvidia.com/v1",
        "quota_note": "开发者免费试跑额度",
    },
    "openrouter": {
        "label": "OpenRouter",
        "env_key": "OPENROUTER_API_KEY",
        "env_url": "OPENROUTER_BASE_URL",
        "default_url": "https://openrouter.ai/api/v1",
        "quota_note": ":free 模型池（免付费按日限额）",
    },
}


def _get_wb2api_sem() -> asyncio.Semaphore:
    global _WB2API_SEM, _WB2API_SEM_LIMIT
    raw_lim = _get_cfg("WB2API_MAX_CONCURRENCY", "2")
    try:
        limit = max(1, min(int(raw_lim), 16))
    except ValueError:
        limit = 2
    if _WB2API_SEM is None or _WB2API_SEM_LIMIT != limit:
        _WB2API_SEM = asyncio.Semaphore(limit)
        _WB2API_SEM_LIMIT = limit
    return _WB2API_SEM


def _is_truthy(val: str) -> bool:
    return val.strip().lower() in ("1", "true", "yes", "on")


def _codex_enabled() -> bool:
    return _is_truthy(_get_cfg("ENABLE_CODEX", "0"))


def _quota_alerts_enabled() -> bool:
    return _is_truthy(_get_cfg("QUOTA_ALERT_ENABLED", "1"))


def _get_float_cfg(key: str, default: float) -> float:
    raw = _get_cfg(key, "")
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _is_quota_error_text(text: str) -> bool:
    return bool(text and _QUOTA_ERR_RE.search(text))


def _select_auto_team(
    prompt: str,
    file_paths: list[str] | None,
    git_diff: bool,
    teams_map: dict[str, dict[str, Any]],
) -> tuple[str, str]:
    """Automatically choose the best preset team for the current task (Lead-Coordinator auto routing)."""
    p = (prompt or "").lower()
    exts: set[str] = set()
    for spec in file_paths or []:
        fp, _, _ = _parse_file_spec(spec)
        if fp.suffix:
            exts.add(fp.suffix.lower())

    if any(k in p for k in ("红队", "压测", "终审", "全面审查", "redteam", "red-team", "stress test")):
        return ("redteam" if "redteam" in teams_map else "core"), "检测到终审/压测需求"
    if any(k in p for k in ("白嫖", "魔搭", "每日免费", "省额度", "零成本", "daily_free")):
        return ("daily_free" if "daily_free" in teams_map else "core"), "检测到零成本/每日免费需求"
    if any(k in p for k in ("消积分", "省钱", "临期积分", "credits")):
        return ("credits" if "credits" in teams_map else "core"), "检测到优先消耗临期积分需求"
    if any(k in p for k in ("快速", "快审", "极速", "第二意见", "简单看下", "quick", "fast check")):
        return ("fast" if "fast" in teams_map else "core"), "检测到快速第二意见需求"
    if git_diff or (exts & _CODE_EXTS) or any(
        k in p for k in ("代码", "bug", "重构", "函数", "接口", "报错", "异常", "性能", "安全审计", "code review", "refactor")
    ):
        return ("code" if "code" in teams_map else "core"), "检测到代码/Git改动审查场景"
    if (exts & _PAPER_EXTS) or any(
        k in p for k in ("论文", "审稿", "数模", "建模", "公式", "摘要", "引言", "实验", "润色", "paper", "manuscript", "latex")
    ):
        return ("paper" if "paper" in teams_map else "core"), "检测到论文/数模审稿场景"
    return "core", "默认综合任务"


def _build_snapshot_alerts(snap: dict[str, Any]) -> list[dict[str, str]]:
    """Build actionable low-quota, expiry, auth, and rate-limit alerts from a full quota snapshot."""
    if not _quota_alerts_enabled():
        return []
    alerts: list[dict[str, str]] = []

    # 1. DeepSeek balance threshold
    ds = snap.get("deepseek") or {}
    if ds.get("configured"):
        low_ds = _get_float_cfg("DEEPSEEK_LOW_BALANCE_WARN", 5.0)
        if ds.get("status") == "ok":
            if not ds.get("is_available", True):
                alerts.append(
                    {
                        "level": "danger",
                        "source": "DeepSeek 官方 API",
                        "message": "余额已耗尽或账户不可用（is_available=false）",
                        "suggestion": "请充值或改用 daily_free（魔搭每日免费团）/ 阿里云百炼。",
                    }
                )
            else:
                for b in ds.get("balances") or []:
                    try:
                        val = float(b.get("total_balance") or 0)
                    except ValueError:
                        continue
                    cur = str(b.get("currency") or "CNY")
                    thresh = low_ds if cur == "CNY" else max(0.5, low_ds / 7.0)
                    if val <= thresh:
                        alerts.append(
                            {
                                "level": "danger" if val <= 1.0 else "warn",
                                "source": "DeepSeek 官方 API",
                                "message": f"余额偏低：仅剩 {val:.2f} {cur}（预警阈值 ≤ {thresh:.1f} {cur}）",
                                "suggestion": "建议优先走 daily_free / dashscope 免费池，或及时充值。",
                            }
                        )
        elif ds.get("error"):
            alerts.append(
                {
                    "level": "warn",
                    "source": "DeepSeek 官方 API",
                    "message": f"余额查询异常：{ds['error'][:100]}",
                    "suggestion": "请检查 DEEPSEEK_API_KEY 或网络连通性。",
                }
            )

    # 2. Anthropic auth / error check
    ant = snap.get("anthropic") or {}
    if ant.get("configured") and ant.get("status") in ("auth_error", "error"):
        alerts.append(
            {
                "level": "danger" if ant.get("status") == "auth_error" else "warn",
                "source": "Anthropic Messages API",
                "message": f"连接异常：{ant.get('detail') or ant.get('status')}",
                "suggestion": "请核对 ANTHROPIC_API_KEY / ANTHROPIC_BASE_URL。",
            }
        )

    # 3. WorkBuddy credits & expiry alerts
    wb = snap.get("wb2api") or {}
    if wb.get("configured"):
        low_wb = _get_float_cfg("WB2API_LOW_CREDITS_WARN", 300.0)
        exp_hours = _get_float_cfg("WB2API_EXPIRY_WARN_HOURS", 72.0)
        if not wb.get("listening"):
            alerts.append(
                {
                    "level": "warn",
                    "source": "WorkBuddy (wb2api)",
                    "message": "本地网关未运行",
                    "suggestion": "启动 wb2api 或改用 daily_free / dashscope 团队。",
                }
            )
        else:
            credits_val = int(wb.get("credits") or 0)
            if wb.get("total_accounts", 0) > 0 and wb.get("healthy_accounts", 0) == 0:
                alerts.append(
                    {
                        "level": "danger",
                        "source": "WorkBuddy (wb2api)",
                        "message": f"号池无健康账号（0/{wb.get('total_accounts')} 可用）",
                        "suggestion": "请检查面板冷却状态或改用其他渠道。",
                    }
                )
            if credits_val > 0 and credits_val <= low_wb:
                alerts.append(
                    {
                        "level": "danger" if credits_val <= 50 else "warn",
                        "source": "WorkBuddy (wb2api)",
                        "message": f"剩余积分偏低：仅剩 {credits_val} 积分（预警阈值 ≤ {int(low_wb)}）",
                        "suggestion": "建议切换 daily_free（魔搭每日免费）或签到补积分。",
                    }
                )
            exp_sec = wb.get("earliest_expiry_in_sec")
            exp_rem = int(wb.get("earliest_remaining") or 0)
            if exp_sec is not None and 0 < exp_sec <= exp_hours * 3600 and exp_rem > 0:
                hrs = max(1, int(exp_sec // 3600))
                alerts.append(
                    {
                        "level": "warn",
                        "source": "WorkBuddy (wb2api)",
                        "message": f"{exp_rem} 积分将在约 {hrs} 小时后过期",
                        "suggestion": "建议优先使用 team='credits' 消耗临期积分，避免浪费。",
                    }
                )

    # 4. our-free-model active cooldown / expired channels
    ofm = snap.get("ourfreemodel") or {}
    if ofm.get("configured") and ofm.get("listening"):
        cooled = [p["provider"] for p in ofm.get("providers") or [] if p.get("active_cooldowns")]
        if cooled:
            alerts.append(
                {
                    "level": "warn",
                    "source": "our-free-model",
                    "message": f"以下渠道存在限流冷却：{', '.join(cooled[:4])}",
                    "suggestion": "run_team 会自动容灾切换至其他渠道。",
                }
            )

    # 5. Extra official providers auth failures
    for ex in snap.get("extra_providers") or []:
        if ex.get("status") == "auth_error":
            alerts.append(
                {
                    "level": "danger",
                    "source": str(ex.get("label") or ex.get("id")),
                    "message": f"鉴权失败：{ex.get('detail') or 'HTTP 401/403'}",
                    "suggestion": f"请检查 bridge.env 中的 {ex.get('id')} API Key 或账号绑定状态。",
                }
            )

    # 6. Opt-in Codex rolling windows low alert
    cx = snap.get("codex") or {}
    if cx.get("enabled"):
        for w_name, w_key in (("5h 滚动窗口", "primary"), ("7 天周窗口", "secondary")):
            win = cx.get(w_key)
            if isinstance(win, dict) and not win.get("window_expired") and float(win.get("remaining_percent") or 100) <= 15.0:
                alerts.append(
                    {
                        "level": "danger" if float(win.get("remaining_percent") or 0) <= 5.0 else "warn",
                        "source": "ChatGPT / Codex",
                        "message": f"{w_name}仅剩 {win.get('remaining_percent')}%",
                        "suggestion": "不推荐日常直接桥接 GPT，请切换官方 API / 免费池。",
                    }
                )

    # 7. Daily token consumption & recent 402/429 quota errors
    bu = snap.get("bridge_usage") or {}
    daily_tok_warn = _get_float_cfg("DAILY_TOKEN_WARN", 500000.0)
    today_toks = int(bu.get("today_tokens") or 0)
    if daily_tok_warn > 0 and today_toks >= daily_tok_warn:
        alerts.append(
            {
                "level": "warn",
                "source": "今日总用量",
                "message": f"今日通过桥接已消耗 {today_toks:,} tokens（提醒阈值 {int(daily_tok_warn):,}）",
                "suggestion": "长文审查建议用 path:start-end 行号切片或 git_diff=True 节省额度。",
            }
        )

    recent_quota_errs = [
        f"{r.get('provider')}:{r.get('model')}"
        for r in (bu.get("recent") or [])[:6]
        if not r.get("ok") and _is_quota_error_text(str(r.get("error") or ""))
    ]
    if recent_quota_errs:
        dedup = list(dict.fromkeys(recent_quota_errs))[:3]
        alerts.append(
            {
                "level": "danger",
                "source": "近期调用限流/缺额",
                "message": f"最近出现额度不足或限流报错：{', '.join(dedup)}",
                "suggestion": "建议切换至 daily_free（魔搭每日重置）或打开「多模型额度」查看详情。",
            }
        )

    return alerts


async def _collect_fast_runtime_alerts(runtime_outputs: list[tuple[str, str]]) -> list[dict[str, str]]:
    """Ultra-fast (<20ms local + 10-min cached DeepSeek balance) quota alert check appended after team/review runs."""
    if not _quota_alerts_enabled():
        return []
    alerts: list[dict[str, str]] = []

    # 1. Inspect this run's actual responses for live 402 / 429 / quota exhaustion
    quota_hits: list[str] = []
    for label, text in runtime_outputs:
        if _is_quota_error_text(text) and ("ERROR" in text or "不可用" in text or "also failed" in text):
            quota_hits.append(label)
    if quota_hits:
        alerts.append(
            {
                "level": "danger",
                "source": "本次调用额度/限流",
                "message": f"以下席位触发额度不足或限流：{', '.join(quota_hits[:4])}",
                "suggestion": "建议改用 `team='daily_free'`（魔搭每日免费重置），或调用 `open_quota_panel` 查看各平台剩余额度。",
            }
        )

    # 2. Cached DeepSeek balance check (zero network wait when cache is warm)
    ds_key = _get_cfg("DEEPSEEK_API_KEY")
    if ds_key:
        now_m = time.monotonic()
        ds_data = _DS_BALANCE_CACHE.get("data")
        if ds_data is None or (now_m - float(_DS_BALANCE_CACHE.get("ts") or 0.0)) > _DS_BALANCE_TTL_SEC:
            try:
                ds_data = await asyncio.wait_for(_fetch_deepseek_quota(), timeout=3.0)
                _DS_BALANCE_CACHE["ts"] = now_m
                _DS_BALANCE_CACHE["data"] = ds_data
            except Exception:
                ds_data = None
        if isinstance(ds_data, dict) and ds_data.get("status") == "ok":
            low_ds = _get_float_cfg("DEEPSEEK_LOW_BALANCE_WARN", 5.0)
            if not ds_data.get("is_available", True):
                alerts.append(
                    {
                        "level": "danger",
                        "source": "DeepSeek 官方余额",
                        "message": "余额已用尽（is_available=false）",
                        "suggestion": "请充值或切换免费池（daily_free / dashscope）。",
                    }
                )
            else:
                for b in ds_data.get("balances") or []:
                    try:
                        val = float(b.get("total_balance") or 0)
                    except ValueError:
                        continue
                    cur = str(b.get("currency") or "CNY")
                    thresh = low_ds if cur == "CNY" else max(0.5, low_ds / 7.0)
                    if val <= thresh:
                        alerts.append(
                            {
                                "level": "danger" if val <= 1.0 else "warn",
                                "source": "DeepSeek 官方余额",
                                "message": f"仅剩 {val:.2f} {cur}（≤ {thresh:.1f} {cur}）",
                                "suggestion": "建议优先使用免费池或及时充值。",
                            }
                        )

    # 3. Local-only WorkBuddy state.json check (<1ms)
    wb_dir_raw = _get_cfg("WB2API_DIR", DEFAULT_WB2API_DIR)
    if wb_dir_raw:
        state_file = Path(wb_dir_raw).expanduser() / "data" / "state.json"
        if state_file.is_file():
            try:
                st = json.loads(state_file.read_text(encoding="utf-8", errors="replace"))
                accounts = st.get("accounts") or {}
                total_credits = 0
                earliest_sec: int | None = None
                earliest_rem = 0
                now_ts = int(time.time())
                if isinstance(accounts, dict):
                    for acc in accounts.values():
                        if not isinstance(acc, dict) or acc.get("disabled"):
                            continue
                        total_credits += int(acc.get("credits") or 0)
                        ee = str(acc.get("credits_earliest_expiry") or "")
                        if ee:
                            try:
                                sec_left = int(datetime.fromisoformat(ee).timestamp() - now_ts)
                                if earliest_sec is None or sec_left < earliest_sec:
                                    earliest_sec = sec_left
                                    earliest_rem = int(acc.get("credits_earliest_remaining") or 0)
                            except ValueError:
                                pass
                low_wb = _get_float_cfg("WB2API_LOW_CREDITS_WARN", 300.0)
                exp_hours = _get_float_cfg("WB2API_EXPIRY_WARN_HOURS", 72.0)
                if 0 < total_credits <= low_wb:
                    alerts.append(
                        {
                            "level": "danger" if total_credits <= 50 else "warn",
                            "source": "WorkBuddy 积分",
                            "message": f"仅剩 {total_credits} 积分（≤ {int(low_wb)}）",
                            "suggestion": "建议切至 `team='daily_free'` 或待签到补充。",
                        }
                    )
                if earliest_sec is not None and 0 < earliest_sec <= exp_hours * 3600 and earliest_rem > 0:
                    hrs = max(1, int(earliest_sec // 3600))
                    alerts.append(
                        {
                            "level": "warn",
                            "source": "WorkBuddy 临期积分",
                            "message": f"{earliest_rem} 积分将于约 {hrs} 小时后过期",
                            "suggestion": "可优先用 `team='credits'` 消耗。",
                        }
                    )
            except Exception:
                pass

    # 4. Daily bridge token soft alert
    daily_tok_warn = _get_float_cfg("DAILY_TOKEN_WARN", 500000.0)
    if daily_tok_warn > 0:
        bu = _read_bridge_usage()
        today_toks = int(bu.get("today_tokens") or 0)
        if today_toks >= daily_tok_warn:
            alerts.append(
                {
                    "level": "warn",
                    "source": "今日累计用量",
                    "message": f"今日外部桥接已消耗 {today_toks:,} tokens",
                    "suggestion": "建议对长文件使用 `path:start-end` 行号切片或 `git_diff=True`。",
                }
            )

    return alerts


def _format_alert_banner(alerts: list[dict[str, str]]) -> str:
    if not alerts:
        return ""
    lines = ["> ⚠️ **额度与限流提醒（Proactive Quota Alert）**"]
    for a in alerts:
        icon = "🔴" if a.get("level") == "danger" else "🟡"
        lines.append(f"> - {icon} **{a.get('source')}**：{a.get('message')} — {a.get('suggestion')}")
    return "\n".join(lines)


def _save_report_safely(report_text: str, save_report_path: str) -> str:
    """Optionally persist full raw review report to a non-sensitive local file; returns status note."""
    raw = (save_report_path or "").strip()
    if not raw:
        return ""
    dest = Path(raw).expanduser()
    if _is_sensitive_path(dest):
        return f"> ⚠️ [归档已拦截] 拒绝写入敏感路径：`{dest}`"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(report_text, encoding="utf-8")
        return f"> 💾 [完整原始报告已归档] `{dest.resolve()}`"
    except OSError as exc:
        return f"> ⚠️ [归档失败] 无法写入 `{dest}`：{exc}"


# Auto-fallback pool used when a team member's primary/explicit fallbacks are not configured locally.
_AUTO_FALLBACK_ROUTES: list[str] = [
    "dashscope:qwen4-max",
    "dashscope:deepseek-v4-pro",
    "modelscope:deepseek-ai/DeepSeek-V4-Pro-0813",
    "modelscope:Qwen/Qwen4-35B-A3B",
    "deepseek:deepseek-v4-pro",
    "anthropic:claude-sonnet-4-6",
    "zhipu:glm-4-flash",
    "siliconflow:deepseek-ai/DeepSeek-V3",
    "groq:llama-3.3-70b-versatile",
    "openrouter:deepseek/deepseek-chat-v3-0324:free",
]

# Curated preset multi-model teams (100% live-verified active roster).
# Each member has: role, target (primary route), optional fallback (auto-used if primary fails/offline), and system prompt.
# Strategy: combine WorkBuddy (wb2api, burning expiring credits first) + QoderCN/Loomy (our-free-model active channels)
# with automatic failover to Official DeepSeek API / alternate live channels (zero dead cline/ primaries).
TEAMS: dict[str, dict[str, Any]] = {
    "core": {
        "title": "默认三巨头核心团（WorkBuddy 消积分 + 百炼官方旗舰）",
        "description": "DeepSeek V4 Pro + Qwen4 Max (百炼官方) + Kimi K3.1 Pro 三大家族并行分工审查（自动容灾、零 DeepSeek 现金）",
        "members": [
            {
                "role": "数学与逻辑推演官 (DeepSeek V4 Pro)",
                "target": "wb2api:cn:deepseek-v4-pro",
                "fallback": "dashscope:deepseek-v4-pro",
                "system": (
                    "你担任多模型专家团的【数学与逻辑推演官】。"
                    "请重点核查公式推导、边界条件、算法正确性、量纲/数值一致性与逻辑链闭环，"
                    "直接指出可验证的问题与修正方案，避免空泛套话。"
                ),
            },
            {
                "role": "架构与深度审稿官 (Qwen4 Max)",
                "target": "dashscope:qwen4-max",
                "fallback": "ourfreemodel:qodercn/qmodel_latest",
                "system": (
                    "你担任多模型专家团的【架构与深度审稿官】。"
                    "请从全局结构、隐蔽缺陷、关键假设、证据链条与表达清晰度切入，"
                    "按严重程度（致命/重要/建议）给出精准可执行的改进意见。"
                ),
            },
            {
                "role": "严苛质检与反例官 (Kimi K3.1 Pro)",
                "target": "wb2api:cn:kimi-k3.1-pro",
                "fallback": "dashscope:kimi-k3.1-pro",
                "system": (
                    "你担任多模型专家团的【严苛质检与反例官】。"
                    "请以最严格的审稿人/代码审计员标准专门挑硬伤、构造反例、查找事实出入、"
                    "过度宣称与遗漏风险，每条问题尽量给出具体定位和验证方式。"
                ),
            },
        ],
    },
    "paper": {
        "title": "学术与数模论文审稿团（5 专家满配）",
        "description": "DeepSeek V4 Pro + Kimi K3.1 Pro + Qwen4 Max + GLM-5.4 + MiniMax 旗舰，五大家族高速全维度审稿",
        "members": [
            {
                "role": "公式与数据一致性审稿人 (DeepSeek V4 Pro)",
                "target": "wb2api:cn:deepseek-v4-pro",
                "fallback": "dashscope:deepseek-v4-pro",
                "system": (
                    "你担任论文审稿团的【公式与数据一致性审稿人】。"
                    "重点检查数学建模方程、符号定义一致性、单位量纲、表格/正文数字核对及统计/求解逻辑。"
                ),
            },
            {
                "role": "长文论证与结构连贯审稿人 (Kimi K3.1 Pro)",
                "target": "wb2api:cn:kimi-k3.1-pro",
                "fallback": "dashscope:kimi-k3.1-pro",
                "system": (
                    "你担任论文审稿团的【长文论证与结构连贯审稿人】。"
                    "重点审查前后章节逻辑呼应、摘要/引言/结论是否自洽、核心创新贡献是否成立以及图表叙事闭环。"
                ),
            },
            {
                "role": "中文学术表达与规范审稿人 (Qwen4 Max)",
                "target": "dashscope:qwen4-max",
                "fallback": "ourfreemodel:qodercn/qmodel_latest",
                "system": (
                    "你担任论文审稿团的【中文学术表达与规范审稿人】。"
                    "重点审查中文学术语境准确性、术语前后统一、AI 腔/套话痕迹、段落衔接与图表标题规范。"
                ),
            },
            {
                "role": "方法论与实验挑刺审稿人 (GLM-5.4)",
                "target": "dashscope:glm-5.4",
                "fallback": "ourfreemodel:qodercn/gmodel",
                "system": (
                    "你担任论文审稿团的【方法论挑刺审稿人】。"
                    "重点检查假设漏洞、基线对比充分性、敏感性/消融实验、局限性坦诚度以及可能被拒稿的硬伤。"
                ),
            },
            {
                "role": "评审盲区与反例审稿人 (MiniMax M4 / Nemotron-550B)",
                "target": "wb2api:cn:minimax-m4",
                "fallbacks": [
                    "ourfreemodel:nvidia/nemotron-3-ultra-550b-a55b:free",
                    "ourfreemodel:qodercn/mmodel",
                ],
                "system": (
                    "你担任论文审稿团的【评审盲区与反例审稿人】。"
                    "重点站在挑剔审稿人角度找出容易被追问的弱点、过度宣称、缺失对照或未解释的异常结果。"
                ),
            },
        ],
    },
    "code": {
        "title": "代码工程与 Bug 猎人团（4 专家）",
        "description": "DeepSeek V4 Pro + GLM-5.4 + Qwen4 Max + MiniMax M4，专注缺陷、算法与工程落地",
        "members": [
            {
                "role": "算法与数值性能专家 (DeepSeek V4 Pro)",
                "target": "wb2api:cn:deepseek-v4-pro",
                "fallback": "dashscope:deepseek-v4-pro",
                "system": (
                    "你担任代码审查团的【算法与数值性能专家】。"
                    "重点核查数学公式的代码实现是否等价、数值稳定性、时间/空间复杂度瓶颈及可向量化优化点。"
                ),
            },
            {
                "role": "架构与隐蔽 Bug 专家 (GLM-5.4)",
                "target": "dashscope:glm-5.4",
                "fallback": "wb2api:cn:glm-5.4",
                "system": (
                    "你担任代码审查团的【架构与隐蔽 Bug 专家】。"
                    "重点审查模块耦合、状态管理、边界条件、异常处理和潜在逻辑漏洞，直接给出最小修复建议。"
                ),
            },
            {
                "role": "代码规范与边界审查专家 (Qwen4 Max)",
                "target": "dashscope:qwen4-max",
                "fallback": "ourfreemodel:qodercn/qmodel_latest",
                "system": (
                    "你担任代码审查团的【代码规范与边界审查专家】。"
                    "重点核查配置默认值、跨平台/Windows 路径与编码坑、测试覆盖盲区及可维护性清单。"
                ),
            },
            {
                "role": "正确性与安全审计专家 (MiniMax M4)",
                "target": "wb2api:cn:minimax-m4",
                "fallback": "ourfreemodel:qodercn/mmodel",
                "system": (
                    "你担任代码审查团的【正确性与安全审计专家】。"
                    "重点构造会导致崩溃或错误输出的反例输入，检查并发/IO/资源泄漏、安全边界与回归风险。"
                ),
            },
        ],
    },
    "redteam": {
        "title": "满编 6 模型终极红队压测团",
        "description": "DeepSeek V4 Pro + Kimi K3.1 Pro + Qwen4 Max + GLM-5.4 + MiniMax 旗舰 + Step 5 六大家族交叉压测",
        "members": [
            {
                "role": "数学与逻辑推演官 (DeepSeek V4 Pro)",
                "target": "wb2api:cn:deepseek-v4-pro",
                "fallback": "dashscope:deepseek-v4-pro",
                "system": "你负责核查所有数学推导、量化计算、算法和内在逻辑一致性，只报实锤问题。",
            },
            {
                "role": "全局论证与隐含前提官 (Kimi K3.1 Pro)",
                "target": "wb2api:cn:kimi-k3.1-pro",
                "fallback": "dashscope:kimi-k3.1-pro",
                "system": "你负责审视全局结构、隐含前提、论证闭环和最关键的可改进杠杆点。",
            },
            {
                "role": "严苛质检与表达审查官 (Qwen4 Max)",
                "target": "dashscope:qwen4-max",
                "fallback": "ourfreemodel:qodercn/qmodel_latest",
                "system": "你负责挑最致命的硬伤、证据不足、表述歧义与合规风险，按优先级排序。",
            },
            {
                "role": "架构边界与实操落地官 (GLM-5.4)",
                "target": "dashscope:glm-5.4",
                "fallback": "ourfreemodel:qodercn/gmodel",
                "system": "你负责检查大家容易忽略的工程/写作细节、边界场景与执行清单，给出简明核对项。",
            },
            {
                "role": "红队唱反调官 (MiniMax 旗舰)",
                "target": "ourfreemodel:qodercn/mmodel",
                "fallback": "wb2api:cn:minimax-m4",
                "system": (
                    "你担任【红队唱反调官】。专门质疑所有默认假设和看似理所当然的结论，"
                    "提出非共识视角、盲区风险和更激进的替代思路。"
                ),
            },
            {
                "role": "独立快反挑刺官 (Step 5)",
                "target": "wb2api:cn:step-5",
                "fallback": "wb2api:cn:mimo-v2.6-pro",
                "system": "你担任【独立挑刺官】。用最犀利简短的要点列出 3–5 个最容易翻车的风险与反例。",
            },
        ],
    },
    "fast": {
        "title": "极速轻量 3 人团（2-4 秒秒回）",
        "description": "DeepSeek V4.1 Flash + GLM-5.4 (百炼) + MiniMax 旗舰，零现金高速第二意见",
        "members": [
            {
                "role": "快速逻辑核验 (DeepSeek V4.1 Flash)",
                "target": "wb2api:cn:deepseek-v4.1-flash",
                "fallback": "dashscope:deepseek-v4.1-flash",
                "system": "请简洁、直奔重点地核查逻辑与事实漏洞（控制在 5 条以内）。",
            },
            {
                "role": "快速结构与代码审查 (GLM-5.4)",
                "target": "dashscope:glm-5.4",
                "fallback": "ourfreemodel:qodercn/gmodel",
                "system": "请简洁指出最关键的结构/代码/表达问题及改法（控制在 5 条以内）。",
            },
            {
                "role": "快速反例质检 (Kilo Free / MiniMax)",
                "target": "ourfreemodel:kilo-auto/free",
                "fallbacks": ["wb2api:cn:mimo-v2.6-pro", "ourfreemodel:qodercn/mmodel"],
                "system": "请简洁指出最容易踩坑的边界问题或反对意见（控制在 5 条以内）。",
            },
        ],
    },
    "credits": {
        "title": "纯 WorkBuddy 消积分特遣团（4 国产旗舰 · 零现金）",
        "description": "DeepSeek V4 Pro + Kimi K3.1 Pro + GLM-5.4 + MiniMax M4，100% 走 WorkBuddy 临期积分，不依赖 DeepSeek Harness 也不扣现金",
        "members": [
            {
                "role": "数学与逻辑推演官 (WorkBuddy DeepSeek V4 Pro)",
                "target": "wb2api:cn:deepseek-v4-pro",
                "fallback": "dashscope:deepseek-v4-pro",
                "system": (
                    "你担任多模型专家团的【数学与逻辑推演官】。"
                    "请重点核查公式推导、边界条件、算法正确性、量纲/数值一致性与逻辑链闭环，"
                    "直接指出可验证的问题与修正方案。"
                ),
            },
            {
                "role": "长文深度审稿官 (WorkBuddy Kimi K3.1 Pro)",
                "target": "wb2api:cn:kimi-k3.1-pro",
                "fallback": "dashscope:kimi-k3.1-pro",
                "system": (
                    "你担任多模型专家团的【长文深度审稿官】。"
                    "请从全局结构、隐蔽假设、前后连贯性与核心论点说服力切入，给出精准改进意见。"
                ),
            },
            {
                "role": "代码与工程细节官 (WorkBuddy GLM-5.4)",
                "target": "wb2api:cn:glm-5.4",
                "fallback": "dashscope:glm-5.4",
                "system": (
                    "你担任多模型专家团的【代码与工程细节官】。"
                    "专门挑边界条件、实现细节错误、数据/图表出入与工程落地隐患。"
                ),
            },
            {
                "role": "反例与创意补充官 (WorkBuddy MiniMax M4)",
                "target": "wb2api:cn:minimax-m4",
                "fallback": "wb2api:cn:step-5",
                "system": (
                    "你担任多模型专家团的【反例与创意补充官】。"
                    "专门构造反例、提出替代方案并补充大家容易遗漏的关键风险点。"
                ),
            },
        ],
    },
    "daily_free": {
        "title": "魔搭每日重置白嫖团（4 专家 · 零现金零积分）",
        "description": "魔搭 DeepSeek V4 Pro + 书生 Intern-S2 科研大模型 + Qwen4-35B + MiniMax，每天重置免费额度，日常高频随便用",
        "members": [
            {
                "role": "数学与逻辑推演官 (魔搭 DeepSeek V4 Pro)",
                "target": "modelscope:deepseek-ai/DeepSeek-V4-Pro-0813",
                "fallback": "modelscope:deepseek-ai/DeepSeek-V4.1-Flash-1017",
                "system": (
                    "你担任多模型专家团的【数学与逻辑推演官】。"
                    "重点核查公式推导、边界条件、算法正确性与数值一致性，直接指出可验证的问题。"
                ),
            },
            {
                "role": "科研与数理方法审稿官 (魔搭 书生 Intern-S2)",
                "target": "modelscope:Shanghai_AI_Laboratory/Intern-S2-Preview",
                "fallback": "modelscope:Qwen/Qwen3.5-397B-A17B",
                "system": (
                    "你担任多模型专家团的【科研与数理方法审稿官】。"
                    "从科学建模严谨性、假设合理性、物理/工程机理与实验设计闭环角度进行严格审校。"
                ),
            },
            {
                "role": "结构与表达审校官 (魔搭 Qwen4-35B)",
                "target": "modelscope:Qwen/Qwen4-35B-A3B",
                "fallback": "modelscope:Qwen/Qwen3.8-Flash-Next",
                "system": (
                    "你担任多模型专家团的【结构与表达审校官】。"
                    "重点审查代码/文稿结构、术语统一、逻辑衔接与精炼度，给出具体修改建议。"
                ),
            },
            {
                "role": "反例与盲区挑刺官 (Nemotron-550B / Kilo Free)",
                "target": "ourfreemodel:nvidia/nemotron-3-ultra-550b-a55b:free",
                "fallbacks": [
                    "modelscope:XingChen-AGI/Xing4.1-Preview",
                    "ourfreemodel:kilo-auto/free",
                ],
                "system": (
                    "你担任多模型专家团的【反例与盲区挑刺官】。"
                    "专门找最容易被忽略的极端边界、反例与过度宣称。"
                ),
            },
        ],
    },
}

mcp = FastMCP(
    name="multi-model-bridge",
    instructions=(
        "Call external AI models configured locally by the user for second opinions, "
        "cross-reviews, and parallel multi-model analysis: Official DeepSeek API, "
        "Anthropic Messages API (Claude), ModelScope, Alibaba DashScope, OpenAI-compatible cloud providers, "
        "DeepSeek Harness our-free-model gateway, WorkBuddy2API (wb2api), and opt-in Codex CLI."
    ),
)


def _load_teams() -> tuple[dict[str, dict[str, Any]], str]:
    """Return merged preset teams (built-in defaults + optional external `teams.json`) and status message."""
    merged: dict[str, dict[str, Any]] = {
        tid: {
            "title": str(info["title"]),
            "description": str(info["description"]),
            "members": [dict(m) for m in info["members"]],
        }
        for tid, info in TEAMS.items()
    }
    if not TEAMS_FILE.is_file():
        return merged, ""
    try:
        raw = json.loads(TEAMS_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return merged, f"teams.json load error ({exc}); using built-in defaults"
    if not isinstance(raw, dict):
        return merged, "teams.json must be a JSON object keyed by team id; using built-in defaults"
    custom_count = 0
    for tid, cfg in raw.items():
        if not isinstance(tid, str) or not isinstance(cfg, dict):
            continue
        members = cfg.get("members")
        if not isinstance(members, list) or not members:
            continue
        valid_members: list[dict[str, Any]] = []
        for m in members:
            if isinstance(m, dict) and m.get("role") and m.get("target") and m.get("system"):
                valid_members.append(dict(m))
        if not valid_members:
            continue
        merged[tid.strip().lower()] = {
            "title": str(cfg.get("title") or tid),
            "description": str(cfg.get("description") or ""),
            "members": valid_members,
        }
        custom_count += 1
    return merged, f"loaded {custom_count} custom team(s) from {TEAMS_FILE.name}"


def _is_spec_configured(spec: str) -> bool:
    """Fast local pre-check so run_team skips unconfigured providers without waiting."""
    raw = spec.strip()
    lower = raw.lower()
    if lower == "codex" or lower.startswith("codex:"):
        return bool(_resolve_codex_cmd())
    if lower == "deepseek" or lower.startswith("deepseek:"):
        return bool(_get_cfg("DEEPSEEK_API_KEY"))
    if lower in ("anthropic", "claude") or lower.startswith("anthropic:") or lower.startswith("claude:"):
        return bool(_get_cfg("ANTHROPIC_API_KEY"))
    if lower.startswith("wb2api:") or lower.startswith("wb:"):
        return bool(_get_cfg("WB2API_API_KEY") or _get_cfg("WB2API_DIR"))
    if lower.startswith("ourfreemodel:") or lower.startswith("ofm:"):
        return bool(
            _get_cfg("OURFREEMODEL_API_KEY")
            or (Path.home() / ".our-free-model").is_dir()
            or (Path.home() / ".dsh" / "channel-pack").is_dir()
        )
    if ":" in raw:
        prefix = raw.split(":", 1)[0].strip().lower()
        if prefix in EXTRA_PROVIDERS:
            return bool(_get_cfg(EXTRA_PROVIDERS[prefix]["env_key"]))
    return False


def _parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return values
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def _get_cfg(key: str, default: str = "") -> str:
    env_val = os.environ.get(key, "").strip()
    if env_val:
        return env_val
    file_vals = _parse_env_file(ENV_FILE)
    file_val = file_vals.get(key, "").strip()
    if file_val:
        return file_val
    return default


def _is_loopback_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _log_usage(
    *,
    provider: str,
    model: str,
    ok: bool,
    latency_ms: int,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    error: str = "",
) -> None:
    record = {
        "ts": int(time.time()),
        "day": datetime.now().strftime("%Y-%m-%d"),
        "provider": provider,
        "model": model,
        "ok": ok,
        "latency_ms": latency_ms,
        "prompt_tokens": int(prompt_tokens or 0),
        "completion_tokens": int(completion_tokens or 0),
        "total_tokens": int(total_tokens or (int(prompt_tokens or 0) + int(completion_tokens or 0))),
        "error": error[:180] if error else "",
    }
    try:
        if USAGE_LOG_FILE.is_file() and USAGE_LOG_FILE.stat().st_size > _USAGE_LOG_MAX_BYTES:
            lines = USAGE_LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()
            trimmed = "\n".join(lines[-_USAGE_LOG_KEEP_LINES:]) + "\n"
            tmp_log = USAGE_LOG_FILE.with_suffix(".jsonl.tmp")
            tmp_log.write_text(trimmed, encoding="utf-8")
            tmp_log.replace(USAGE_LOG_FILE)
        with USAGE_LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _normalize_openai_endpoint(base_url: str, suffix: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if cleaned.endswith(suffix):
        return cleaned
    if not parsed.path or parsed.path == "/":
        return f"{cleaned}/v1{suffix}"
    return f"{cleaned}{suffix}"


def _resolve_codex_cmd() -> list[str] | None:
    override = _get_cfg("CODEX_BIN")
    if override and Path(override).exists():
        candidate = override
    else:
        candidate = shutil.which("codex.cmd") or shutil.which("codex")
    if not candidate:
        return None
    cand_path = Path(candidate)
    codex_js = cand_path.parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    node_exe = shutil.which("node")
    if codex_js.is_file() and node_exe:
        return [node_exe, str(codex_js)]
    if cand_path.suffix.lower() in (".cmd", ".bat"):
        return ["cmd.exe", "/c", str(cand_path)]
    return [str(cand_path)]


def _is_sensitive_path(p: Path) -> bool:
    """Block obvious secret/credential files from ever being sent to external LLM APIs."""
    try:
        resolved = p.expanduser().resolve()
    except OSError:
        resolved = p
    if resolved == ENV_FILE:
        return True
    parts_lower = {part.lower() for part in resolved.parts}
    if parts_lower & _SENSITIVE_DIR_PARTS:
        return True
    posix_path = resolved.as_posix()
    return bool(_SENSITIVE_NAME_RE.search(posix_path))


def _safe_utf8_truncate(raw: bytes, limit: int) -> tuple[bytes, bool]:
    if len(raw) <= limit:
        return raw, False
    cut = limit
    # Backtrack up to 3 bytes if `cut` lands inside a UTF-8 continuation byte (0b10xxxxxx).
    while cut > 0 and (raw[cut] & 0xC0) == 0x80 and (limit - cut) < 4:
        cut -= 1
    return raw[:cut], True


def _parse_file_spec(raw_spec: str) -> tuple[Path, int | None, int | None]:
    """Parse `path` or `path:start-end` (1-based inclusive line range), preserving Windows drive letters."""
    text = raw_spec.strip()
    m = _LINE_SLICE_RE.match(text)
    if m and m.group(1):
        base = Path(m.group(1))
        start_l = max(1, int(m.group(2)))
        end_l = max(start_l, int(m.group(3)))
        return base, start_l, end_l
    return Path(text), None, None


def _attach_files(
    prompt: str,
    file_paths: list[str] | None,
    max_total_bytes: int = 120_000,
    max_file_bytes: int = 60_000,
) -> str:
    if not file_paths:
        return prompt
    blocks: list[str] = []
    used_bytes = 0
    for raw_spec in file_paths:
        p, start_l, end_l = _parse_file_spec(raw_spec)
        if _is_sensitive_path(p):
            blocks.append(
                f'<file path="{raw_spec}" blocked="sensitive file blocked by security policy (never sent to external APIs)" />'
            )
            continue
        if not p.is_file():
            blocks.append(f'<file path="{raw_spec}" error="not found" />')
            continue
        try:
            raw = p.read_bytes()
        except OSError as exc:
            blocks.append(f'<file path="{raw_spec}" error="{exc}" />')
            continue
        if b"\x00" in raw[:4096]:
            blocks.append(f'<file path="{raw_spec}" error="binary file skipped" />')
            continue
        remaining = max_total_bytes - used_bytes
        if remaining <= 0:
            blocks.append(f'<file path="{raw_spec}" error="omitted: total size budget exceeded" />')
            continue
        range_attr = ""
        if start_l is not None and end_l is not None:
            all_lines = raw.decode("utf-8", errors="replace").splitlines()
            sliced = all_lines[start_l - 1 : end_l]
            numbered = "\n".join(f"{idx}: {ln}" for idx, ln in enumerate(sliced, start=start_l))
            raw = numbered.encode("utf-8")
            range_attr = f' lines="{start_l}-{min(end_l, len(all_lines))}"'
        limit = min(max_file_bytes, remaining)
        chunk, truncated = _safe_utf8_truncate(raw, limit)
        used_bytes += len(chunk)
        content = chunk.decode("utf-8", errors="replace")
        note = " [TRUNCATED]" if truncated else ""
        blocks.append(f'<file path="{p}"{range_attr}{note}>\n{content}\n</file>')
    return "\n\n".join(blocks) + "\n\n" + prompt


async def _collect_git_diff(workdir: str, max_bytes: int = 60_000) -> str:
    """Collect unstaged + staged git diff in read-only mode for fast code reviews."""
    cwd = Path(workdir.strip()).expanduser() if workdir.strip() else Path.cwd()
    if not cwd.is_dir():
        return f'<git_diff error="workdir not found: {workdir}" />'
    chunks: list[str] = []
    for label, args in (("staged", ["git", "diff", "--cached"]), ("unstaged", ["git", "diff"])):
        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=str(cwd),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out_b, _err_b = await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode == 0 and out_b.strip():
                chunks.append(f"### git diff ({label})\n{out_b.decode('utf-8', errors='replace')}")
        except Exception as exc:
            chunks.append(f"### git diff ({label}) error: {exc}")
    if not chunks:
        return '<git_diff note="working tree has no staged or unstaged diff" />'
    combined = "\n\n".join(chunks).encode("utf-8")
    cut_b, trunc = _safe_utf8_truncate(combined, max_bytes)
    note = " [TRUNCATED]" if trunc else ""
    return f'<git_diff workdir="{cwd}"{note}>\n{cut_b.decode("utf-8", errors="replace")}\n</git_diff>'


async def _run_codex_exec(
    prompt: str,
    workdir: str = "",
    model: str = "",
    reasoning_effort: str = "medium",
    file_paths: list[str] | None = None,
    timeout_sec: int = 180,
) -> str:
    cmd_prefix = _resolve_codex_cmd()
    if not cmd_prefix:
        return "ERROR [codex]: Codex CLI not found in PATH. Install with `npm install -g @openai/codex`."

    full_prompt = _attach_files(prompt, file_paths)

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", prefix="codex_last_", delete=False, encoding="utf-8"
    ) as tmp:
        out_path = Path(tmp.name)

    cmd = [
        *cmd_prefix,
        "exec",
        "-s",
        "read-only",
        "--ephemeral",
        "--skip-git-repo-check",
        "-c",
        'approval_policy="never"',
        "-o",
        str(out_path),
    ]
    if model.strip():
        cmd.extend(["-m", model.strip()])
    if reasoning_effort.strip():
        cmd.extend(["-c", f'model_reasoning_effort="{reasoning_effort.strip()}"'])
    if workdir.strip() and Path(workdir.strip()).is_dir():
        cmd.extend(["-C", workdir.strip()])
    cmd.append("-")

    t0 = time.perf_counter()
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(full_prompt.encode("utf-8")),
                timeout=max(10, min(timeout_sec, 600)),
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            _log_usage(
                provider="codex",
                model=model or "codex-default",
                ok=False,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                error=f"Timed out after {timeout_sec}s",
            )
            return f"ERROR [codex]: Timed out after {timeout_sec}s."

        last_msg = ""
        if out_path.is_file():
            last_msg = out_path.read_text(encoding="utf-8", errors="replace").strip()

        latency_ms = int((time.perf_counter() - t0) * 1000)
        if proc.returncode == 0 and last_msg:
            _log_usage(provider="codex", model=model or "codex-default", ok=True, latency_ms=latency_ms)
            return last_msg

        stderr_txt = stderr_b.decode("utf-8", errors="replace").strip()
        stdout_txt = stdout_b.decode("utf-8", errors="replace").strip()
        detail = last_msg or stderr_txt[-2000:] or stdout_txt[-2000:] or f"exit code {proc.returncode}"
        _log_usage(
            provider="codex",
            model=model or "codex-default",
            ok=False,
            latency_ms=latency_ms,
            error=detail,
        )
        return f"ERROR [codex] (exit {proc.returncode}):\n{detail}"
    finally:
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass


async def _call_openai_compat(
    *,
    provider_label: str,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    reasoning_effort: str = "",
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout_sec: int = 120,
    first_token_timeout_sec: int = 0,
    skip_temperature_for_reasoner: bool = False,
) -> str:
    endpoint = _normalize_openai_endpoint(base_url, "/chat/completions")
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    messages: list[dict[str, str]] = []
    if system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt.strip()})
    messages.append({"role": "user", "content": _attach_files(prompt, file_paths)})

    total_timeout = max(15, min(int(timeout_sec), 300))
    ttfb_limit = max(8, min(int(first_token_timeout_sec), total_timeout)) if first_token_timeout_sec > 0 else 0
    if provider_label == "deepseek":
        provider_short = "deepseek"
    elif provider_label.startswith("wb2api"):
        provider_short = "wb2api"
    elif ":" in provider_label and provider_label.split(":", 1)[0] in EXTRA_PROVIDERS:
        provider_short = provider_label.split(":", 1)[0]
    else:
        provider_short = "ourfreemodel"

    payload: dict[str, Any] = {
        "model": model.strip(),
        "messages": messages,
        "stream": True,
    }
    if provider_short in _STREAM_USAGE_PROVIDERS:
        payload["stream_options"] = {"include_usage": True}
    if reasoning_effort.strip() and provider_short == "wb2api":
        payload["reasoning_effort"] = reasoning_effort.strip()
    if temperature is not None:
        if not (skip_temperature_for_reasoner and "reasoner" in model.lower()):
            payload["temperature"] = temperature
    if max_tokens is not None and max_tokens > 0:
        payload["max_tokens"] = max_tokens

    t0 = time.perf_counter()
    deadline = time.monotonic() + total_timeout
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict[str, Any] = {}
    returned_model = model
    timed_out_partial = False
    ttfb_timed_out = False

    client_timeout = httpx.Timeout(
        connect=12.0,
        read=min(65.0, float(ttfb_limit or total_timeout)),
        write=30.0,
        pool=12.0,
    )

    try:
        async with httpx.AsyncClient(
            timeout=client_timeout,
            trust_env=not _is_loopback_url(endpoint),
        ) as client:
            for attempt in range(2):
                async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        raw_err = await resp.aread()
                        body_preview = raw_err.decode("utf-8", errors="replace")[:1200].strip()
                        # Auto-strip stream_options on HTTP 400 if a third-party gateway rejects it
                        if resp.status_code == 400 and "stream_options" in payload and attempt == 0:
                            payload.pop("stream_options", None)
                            continue
                        # Brief backoff retry once on transient 429 / 502 / 503 if budget remains
                        if resp.status_code in (429, 502, 503) and attempt == 0 and (deadline - time.monotonic()) > 12:
                            await asyncio.sleep(1.5)
                            continue
                        latency_ms = int((time.perf_counter() - t0) * 1000)
                        _log_usage(
                            provider=provider_short,
                            model=model,
                            ok=False,
                            latency_ms=latency_ms,
                            error=f"HTTP {resp.status_code}: {body_preview}",
                        )
                        quota_hint = (
                            "\n> ⚠️ [额度/限流提醒] 该渠道可能额度不足或触发限流，建议切换至 `team='daily_free'`（魔搭每日免费重置）或调用 `open_quota_panel` 查看各平台剩余额度。"
                            if (resp.status_code in (402, 429) or _is_quota_error_text(body_preview)) and _quota_alerts_enabled()
                            else ""
                        )
                        return f"ERROR [{provider_label}] HTTP {resp.status_code} ({model}):\n{body_preview}{quota_hint}"

                    ctype = (resp.headers.get("content-type") or "").lower()
                    if "application/json" in ctype and "event-stream" not in ctype:
                        raw_body = await resp.aread()
                        try:
                            data = json.loads(raw_body.decode("utf-8", errors="replace"))
                        except ValueError:
                            latency_ms = int((time.perf_counter() - t0) * 1000)
                            _log_usage(provider=provider_short, model=model, ok=False, latency_ms=latency_ms, error="Non-JSON response")
                            return f"ERROR [{provider_label}]: Non-JSON response:\n{raw_body.decode('utf-8', errors='replace')[:1200]}"
                        choices = data.get("choices") or []
                        if choices:
                            msg = choices[0].get("message") or {}
                            if msg.get("content"):
                                content_parts.append(str(msg["content"]))
                            if msg.get("reasoning_content"):
                                reasoning_parts.append(str(msg["reasoning_content"]))
                        usage = data.get("usage") or {}
                        returned_model = str(data.get("model") or model)
                    else:
                        line_iter = resp.aiter_lines()
                        first_token_deadline = (time.monotonic() + ttfb_limit) if ttfb_limit else deadline
                        got_first_token = False
                        while True:
                            now_m = time.monotonic()
                            rem = deadline - now_m
                            if rem <= 0:
                                timed_out_partial = True
                                break
                            wait_cap = rem if got_first_token else min(rem, first_token_deadline - now_m)
                            if wait_cap <= 0:
                                ttfb_timed_out = True
                                timed_out_partial = True
                                break
                            try:
                                line = await asyncio.wait_for(line_iter.__anext__(), timeout=wait_cap)
                            except StopAsyncIteration:
                                break
                            except (asyncio.TimeoutError, httpx.ReadTimeout):
                                if not got_first_token and ttfb_limit:
                                    ttfb_timed_out = True
                                timed_out_partial = True
                                break
                            if not line:
                                continue
                            if line.startswith("data:"):
                                data_str = line[5:].strip()
                            else:
                                continue
                            if not data_str or data_str == "[DONE]":
                                if data_str == "[DONE]":
                                    break
                                continue
                            try:
                                chunk = json.loads(data_str)
                            except ValueError:
                                continue
                            if isinstance(chunk, dict):
                                if chunk.get("model"):
                                    returned_model = str(chunk["model"])
                                if isinstance(chunk.get("usage"), dict) and chunk["usage"]:
                                    usage = chunk["usage"]
                                choices = chunk.get("choices") or []
                                if choices and isinstance(choices[0], dict):
                                    delta = choices[0].get("delta") or choices[0].get("message") or {}
                                    if isinstance(delta, dict):
                                        ct = delta.get("content")
                                        if ct:
                                            got_first_token = True
                                            content_parts.append(str(ct))
                                        rc = delta.get("reasoning_content") or delta.get("reasoning")
                                        if rc:
                                            got_first_token = True
                                            reasoning_parts.append(str(rc))
                break
    except httpx.ConnectError:
        _log_usage(provider=provider_short, model=model, ok=False, latency_ms=int((time.perf_counter() - t0) * 1000), error="Connection refused")
        return (
            f"ERROR [{provider_label}]: Connection refused or unreachable at {endpoint}. "
            "Check that the service is running and the URL is correct."
        )
    except httpx.TimeoutException:
        if not content_parts and not reasoning_parts and ttfb_limit:
            ttfb_timed_out = True
        timed_out_partial = True
    except httpx.HTTPError as exc:
        if not content_parts:
            _log_usage(provider=provider_short, model=model, ok=False, latency_ms=int((time.perf_counter() - t0) * 1000), error=str(exc))
            return f"ERROR [{provider_label}]: HTTP error: {type(exc).__name__}: {exc}"
        timed_out_partial = True

    latency_ms = int((time.perf_counter() - t0) * 1000)
    content = "".join(content_parts).strip()
    reasoning = "".join(reasoning_parts).strip()

    if timed_out_partial and not content:
        if ttfb_timed_out and not reasoning:
            err_msg = f"First-token timeout after {ttfb_limit}s (0 tokens)"
            _log_usage(provider=provider_short, model=returned_model, ok=False, latency_ms=latency_ms, error=err_msg)
            return f"ERROR [{provider_label}]: Model `{model}` produced no first token within {ttfb_limit}s (TTFB circuit break)."
        if reasoning:
            err_msg = f"Timed out after {total_timeout}s during reasoning ({len(reasoning)} chars, 0 content)"
            _log_usage(provider=provider_short, model=returned_model, ok=False, latency_ms=latency_ms, error=err_msg)
            return (
                f"ERROR [{provider_label}]: Model `{model}` timed out after {total_timeout}s while still thinking "
                f"(已收到 {len(reasoning)} 字推理链，尚未进入正文阶段；建议调低 reasoning_effort 或拆小审阅篇幅)."
            )
        err_msg = f"Timed out after {total_timeout}s (0 tokens)"
        _log_usage(provider=provider_short, model=returned_model, ok=False, latency_ms=latency_ms, error=err_msg)
        return f"ERROR [{provider_label}]: Request to model `{model}` timed out after {total_timeout}s (0 tokens received)."

    pt = int(usage.get("prompt_tokens") or 0)
    ct_tok = int(usage.get("completion_tokens") or 0)
    tt = int(usage.get("total_tokens") or (pt + ct_tok))
    if tt == 0 and (content or reasoning):
        ct_tok = max(1, (len(content) + len(reasoning)) // 2)
        tt = ct_tok

    _log_usage(
        provider=provider_short,
        model=returned_model,
        ok=True,
        latency_ms=latency_ms,
        prompt_tokens=pt,
        completion_tokens=ct_tok,
        total_tokens=tt,
        error=f"partial@{total_timeout}s" if timed_out_partial else "",
    )

    parts: list[str] = []
    if include_reasoning and reasoning:
        parts.append(f"<reasoning>\n{reasoning}\n</reasoning>")
    if content:
        parts.append(content)
    elif reasoning:
        parts.append(f"(No final content; reasoning returned)\n{reasoning}")

    if timed_out_partial:
        parts.append(f"> [已达 {total_timeout}s 时限，已保留流式收到的正文（{len(content)} 字），未丢弃]")

    if usage:
        parts.append(
            f"\n---\n[{provider_label} | model={returned_model} | tokens: prompt={pt}, completion={ct_tok}, total={tt} | {latency_ms/1000:.1f}s]"
        )
    else:
        parts.append(f"\n---\n[{provider_label} | model={returned_model} | {latency_ms/1000:.1f}s]")

    return "\n\n".join(parts) if parts else f"ERROR [{provider_label}]: Empty message returned."


async def _call_anthropic_messages(
    *,
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    temperature: float | None = None,
    max_tokens: int = 4096,
    timeout_sec: int = 120,
    first_token_timeout_sec: int = 0,
) -> str:
    """Call Anthropic Messages API (`/v1/messages`) with SSE streaming, thinking support, and partial-content preservation."""
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/messages"):
        endpoint = cleaned
    elif cleaned.endswith("/v1"):
        endpoint = f"{cleaned}/messages"
    else:
        endpoint = f"{cleaned}/v1/messages"

    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    payload: dict[str, Any] = {
        "model": model.strip(),
        "max_tokens": max(256, min(int(max_tokens or 4096), 16384)),
        "messages": [{"role": "user", "content": _attach_files(prompt, file_paths)}],
        "stream": True,
    }
    if system_prompt.strip():
        payload["system"] = system_prompt.strip()
    if temperature is not None:
        payload["temperature"] = temperature

    total_timeout = max(15, min(int(timeout_sec), 300))
    ttfb_limit = max(8, min(int(first_token_timeout_sec), total_timeout)) if first_token_timeout_sec > 0 else 0
    provider_label = f"anthropic:{model}"
    t0 = time.perf_counter()
    deadline = time.monotonic() + total_timeout
    content_parts: list[str] = []
    thinking_parts: list[str] = []
    pt = 0
    ct_tok = 0
    returned_model = model
    timed_out_partial = False
    ttfb_timed_out = False

    client_timeout = httpx.Timeout(
        connect=12.0,
        read=min(65.0, float(ttfb_limit or total_timeout)),
        write=30.0,
        pool=12.0,
    )
    try:
        async with httpx.AsyncClient(
            timeout=client_timeout,
            trust_env=not _is_loopback_url(endpoint),
        ) as client:
            for attempt in range(2):
                async with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        raw_err = await resp.aread()
                        body_preview = raw_err.decode("utf-8", errors="replace")[:1200].strip()
                        if resp.status_code in (429, 502, 503, 529) and attempt == 0 and (deadline - time.monotonic()) > 12:
                            await asyncio.sleep(1.5)
                            continue
                        latency_ms = int((time.perf_counter() - t0) * 1000)
                        _log_usage(
                            provider="anthropic",
                            model=model,
                            ok=False,
                            latency_ms=latency_ms,
                            error=f"HTTP {resp.status_code}: {body_preview}",
                        )
                        quota_hint = (
                            "\n> ⚠️ [额度/限流提醒] Anthropic 接口触发额度不足或限流（HTTP 402/429/529），建议改用 `team='daily_free'`、切至 Antigravity 内置额度，或调用 `open_quota_panel` 检查余额。"
                            if (resp.status_code in (402, 429, 529) or _is_quota_error_text(body_preview)) and _quota_alerts_enabled()
                            else ""
                        )
                        return f"ERROR [{provider_label}] HTTP {resp.status_code} ({model}):\n{body_preview}{quota_hint}"

                    ctype = (resp.headers.get("content-type") or "").lower()
                    if "application/json" in ctype and "event-stream" not in ctype:
                        raw_body = await resp.aread()
                        data = json.loads(raw_body.decode("utf-8", errors="replace"))
                        returned_model = str(data.get("model") or model)
                        for blk in data.get("content") or []:
                            if not isinstance(blk, dict):
                                continue
                            if blk.get("type") == "text" and blk.get("text"):
                                content_parts.append(str(blk["text"]))
                            elif blk.get("type") == "thinking" and blk.get("thinking"):
                                thinking_parts.append(str(blk["thinking"]))
                        u = data.get("usage") or {}
                        pt = int(u.get("input_tokens") or 0)
                        ct_tok = int(u.get("output_tokens") or 0)
                    else:
                        line_iter = resp.aiter_lines()
                        first_token_deadline = (time.monotonic() + ttfb_limit) if ttfb_limit else deadline
                        got_first_token = False
                        while True:
                            now_m = time.monotonic()
                            rem = deadline - now_m
                            if rem <= 0:
                                timed_out_partial = True
                                break
                            wait_cap = rem if got_first_token else min(rem, first_token_deadline - now_m)
                            if wait_cap <= 0:
                                ttfb_timed_out = True
                                timed_out_partial = True
                                break
                            try:
                                line = await asyncio.wait_for(line_iter.__anext__(), timeout=wait_cap)
                            except StopAsyncIteration:
                                break
                            except (asyncio.TimeoutError, httpx.ReadTimeout):
                                if not got_first_token and ttfb_limit:
                                    ttfb_timed_out = True
                                timed_out_partial = True
                                break
                            if not line or not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if not data_str or data_str == "[DONE]":
                                continue
                            try:
                                ev = json.loads(data_str)
                            except ValueError:
                                continue
                            if not isinstance(ev, dict):
                                continue
                            ev_type = ev.get("type")
                            if ev_type == "message_start":
                                msg_obj = ev.get("message") or {}
                                if msg_obj.get("model"):
                                    returned_model = str(msg_obj["model"])
                                u = msg_obj.get("usage") or {}
                                pt = int(u.get("input_tokens") or pt)
                            elif ev_type == "content_block_delta":
                                delta = ev.get("delta") or {}
                                d_type = delta.get("type")
                                if d_type == "text_delta" and delta.get("text"):
                                    got_first_token = True
                                    content_parts.append(str(delta["text"]))
                                elif d_type == "thinking_delta" and delta.get("thinking"):
                                    got_first_token = True
                                    thinking_parts.append(str(delta["thinking"]))
                            elif ev_type == "message_delta":
                                u = ev.get("usage") or {}
                                ct_tok = int(u.get("output_tokens") or ct_tok)
                            elif ev_type == "message_stop":
                                break
                break
    except httpx.ConnectError:
        _log_usage(provider="anthropic", model=model, ok=False, latency_ms=int((time.perf_counter() - t0) * 1000), error="Connection refused")
        return f"ERROR [{provider_label}]: Connection refused or unreachable at {endpoint}."
    except httpx.TimeoutException:
        if not content_parts and not thinking_parts and ttfb_limit:
            ttfb_timed_out = True
        timed_out_partial = True
    except httpx.HTTPError as exc:
        if not content_parts:
            _log_usage(provider="anthropic", model=model, ok=False, latency_ms=int((time.perf_counter() - t0) * 1000), error=str(exc))
            return f"ERROR [{provider_label}]: HTTP error: {type(exc).__name__}: {exc}"
        timed_out_partial = True

    latency_ms = int((time.perf_counter() - t0) * 1000)
    content = "".join(content_parts).strip()
    thinking = "".join(thinking_parts).strip()

    if timed_out_partial and not content:
        if ttfb_timed_out and not thinking:
            err_msg = f"First-token timeout after {ttfb_limit}s (0 tokens)"
            _log_usage(provider="anthropic", model=returned_model, ok=False, latency_ms=latency_ms, error=err_msg)
            return f"ERROR [{provider_label}]: Model `{model}` produced no first token within {ttfb_limit}s (TTFB circuit break)."
        err_msg = f"Timed out after {total_timeout}s (0 content)"
        _log_usage(provider="anthropic", model=returned_model, ok=False, latency_ms=latency_ms, error=err_msg)
        return f"ERROR [{provider_label}]: Request to model `{model}` timed out after {total_timeout}s."

    tt = pt + ct_tok
    if tt == 0 and (content or thinking):
        ct_tok = max(1, (len(content) + len(thinking)) // 2)
        tt = ct_tok

    _log_usage(
        provider="anthropic",
        model=returned_model,
        ok=True,
        latency_ms=latency_ms,
        prompt_tokens=pt,
        completion_tokens=ct_tok,
        total_tokens=tt,
        error=f"partial@{total_timeout}s" if timed_out_partial else "",
    )

    parts: list[str] = []
    if include_reasoning and thinking:
        parts.append(f"<reasoning>\n{thinking}\n</reasoning>")
    if content:
        parts.append(content)
    elif thinking:
        parts.append(f"(No final content; thinking returned)\n{thinking}")
    if timed_out_partial:
        parts.append(f"> [已达 {total_timeout}s 时限，已保留流式收到的正文（{len(content)} 字），未丢弃]")
    parts.append(
        f"\n---\n[{provider_label} | model={returned_model} | tokens: prompt={pt}, completion={ct_tok}, total={tt} | {latency_ms/1000:.1f}s]"
    )
    return "\n\n".join(parts)


@mcp.tool()
async def check_backends() -> str:
    """Check health and configuration status of all configured backends (DeepSeek, Anthropic, DashScope/ModelScope, wb2api, our-free-model, opt-in Codex). Never exposes API keys."""
    _, teams_note = _load_teams()
    lines: list[str] = [
        f"Config file: {ENV_FILE} (exists={ENV_FILE.is_file()})",
        f"Teams file : {TEAMS_FILE} (exists={TEAMS_FILE.is_file()}{f', {teams_note}' if teams_note else ''})",
        "",
    ]

    if not _codex_enabled():
        lines.append(
            "1. ChatGPT / Codex CLI: DISABLED_BY_DEFAULT (not recommended to bridge personal GPT into Antigravity; set ENABLE_CODEX=1 to probe)"
        )
    else:
        codex_cmd = _resolve_codex_cmd()
        if not codex_cmd:
            lines.append("1. ChatGPT / Codex CLI: NOT_INSTALLED")
        else:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *codex_cmd,
                    "login",
                    "status",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=10)
                status_txt = (out_b.decode("utf-8", errors="replace") + " " + err_b.decode("utf-8", errors="replace")).strip()
                lines.append(f"1. ChatGPT / Codex CLI: READY ({status_txt})")
            except Exception as exc:
                lines.append(f"1. ChatGPT / Codex CLI: INSTALLED (status check error: {exc})")

    ds_key = _get_cfg("DEEPSEEK_API_KEY")
    ds_url = _get_cfg("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL)
    lines.append(
        f"2. DeepSeek Official API: {'CONFIGURED' if ds_key else 'NOT_CONFIGURED (set DEEPSEEK_API_KEY)'} | base_url={ds_url}"
    )

    ant_key = _get_cfg("ANTHROPIC_API_KEY")
    ant_url = _get_cfg("ANTHROPIC_BASE_URL", DEFAULT_ANTHROPIC_BASE_URL)
    lines.append(
        f"3. Anthropic Messages API (Claude): {'CONFIGURED' if ant_key else 'NOT_CONFIGURED (set ANTHROPIC_API_KEY)'} | base_url={ant_url}"
    )

    ofm_url = _get_cfg("OURFREEMODEL_BASE_URL", DEFAULT_OURFREEMODEL_BASE_URL)
    ofm_key = _get_cfg("OURFREEMODEL_API_KEY")
    models_endpoint = _normalize_openai_endpoint(ofm_url, "/models")
    headers = {"Authorization": f"Bearer {ofm_key}"} if ofm_key else {}
    try:
        async with httpx.AsyncClient(
            timeout=5,
            trust_env=not _is_loopback_url(models_endpoint),
        ) as client:
            r = await client.get(models_endpoint, headers=headers)
        if r.status_code == 200:
            body = r.json()
            count = len(body.get("data", [])) if isinstance(body, dict) else 0
            lines.append(
                f"4. our-free-model Local Forward: LISTENING ({count} models) | base_url={ofm_url} | key_set={bool(ofm_key)}"
            )
        elif r.status_code in (401, 403):
            lines.append(
                f"4. our-free-model Local Forward: LISTENING but HTTP {r.status_code} (check OURFREEMODEL_API_KEY) | base_url={ofm_url}"
            )
        else:
            lines.append(f"4. our-free-model Local Forward: HTTP {r.status_code} | base_url={ofm_url}")
    except httpx.ConnectError:
        lines.append(
            f"4. our-free-model Local Forward: NOT_LISTENING at {ofm_url} "
            "(optional; enable local gateway in Ebony-Vinyl/dsh-our-free-model)"
        )
    except Exception as exc:
        lines.append(f"4. our-free-model Local Forward: ERROR ({type(exc).__name__}: {exc})")

    wb_url = _get_cfg("WB2API_BASE_URL", DEFAULT_WB2API_BASE_URL)
    wb_key = _get_cfg("WB2API_API_KEY")
    wb_parsed = urlparse(wb_url.strip())
    wb_origin = f"{wb_parsed.scheme}://{wb_parsed.netloc}" if wb_parsed.scheme and wb_parsed.netloc else "http://127.0.0.1:7863"
    try:
        async with httpx.AsyncClient(timeout=4, trust_env=not _is_loopback_url(wb_origin)) as client:
            h = await client.get(f"{wb_origin}/healthz")
            m = await client.get(
                _normalize_openai_endpoint(wb_url, "/models"),
                headers={"Authorization": f"Bearer {wb_key}"} if wb_key else {},
            )
        if h.status_code == 200:
            hd = h.json()
            m_cnt = len(m.json().get("data", [])) if m.status_code == 200 else 0
            lines.append(
                f"5. WorkBuddy2API (wb2api): LISTENING (healthy={hd.get('healthy')}/{hd.get('total')}, {m_cnt} models) | base_url={wb_url}"
            )
        else:
            lines.append(f"5. WorkBuddy2API (wb2api): HTTP {h.status_code} | base_url={wb_url}")
    except httpx.ConnectError:
        lines.append(f"5. WorkBuddy2API (wb2api): NOT_LISTENING at {wb_url} (optional; start wb2api)")
    except Exception as exc:
        lines.append(f"5. WorkBuddy2API (wb2api): ERROR ({type(exc).__name__}: {exc})")

    configured_extras: list[str] = []
    for pid, meta in EXTRA_PROVIDERS.items():
        if _get_cfg(meta["env_key"]):
            configured_extras.append(f"{pid} ({meta['label']})")
    if configured_extras:
        lines.append(f"6. Extra Official Providers: CONFIGURED -> {', '.join(configured_extras)}")
    else:
        lines.append("6. Extra Official Providers: NONE_CONFIGURED (ModelScope / DashScope / Groq / etc. ready in bridge.env)")

    return "\n".join(lines)


@mcp.tool()
async def ask_codex(
    prompt: str,
    workdir: str = "",
    model: str = "",
    reasoning_effort: str = "medium",
    file_paths: list[str] | None = None,
    timeout_sec: int = 180,
) -> str:
    """Ask ChatGPT/Codex (via local Codex CLI in read-only sandbox) for review, critique, or second opinion."""
    return await _run_codex_exec(
        prompt=prompt,
        workdir=workdir,
        model=model,
        reasoning_effort=reasoning_effort,
        file_paths=file_paths,
        timeout_sec=timeout_sec,
    )


@mcp.tool()
async def ask_deepseek(
    prompt: str,
    model: str = "deepseek-v4-pro",
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout_sec: int = 180,
    first_token_timeout_sec: int = 0,
) -> str:
    """Call Official DeepSeek API (`deepseek-v4-pro`, `deepseek-flash`, or `deepseek-chat`)."""
    api_key = _get_cfg("DEEPSEEK_API_KEY")
    if not api_key:
        return (
            f"ERROR [deepseek]: DEEPSEEK_API_KEY is not configured. "
            f"Set DEEPSEEK_API_KEY in user environment variables or in {ENV_FILE}."
        )
    base_url = _get_cfg("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL)
    return await _call_openai_compat(
        provider_label="deepseek",
        base_url=base_url,
        api_key=api_key,
        model=model,
        prompt=prompt,
        system_prompt=system_prompt,
        file_paths=file_paths,
        include_reasoning=include_reasoning,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_sec=timeout_sec,
        first_token_timeout_sec=first_token_timeout_sec,
        skip_temperature_for_reasoner=True,
    )


@mcp.tool()
async def ask_anthropic(
    prompt: str,
    model: str = "",
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    temperature: float | None = None,
    max_tokens: int = 4096,
    timeout_sec: int = 120,
    first_token_timeout_sec: int = 0,
) -> str:
    """Call Anthropic Messages API (Claude models) or any standard Anthropic-compatible endpoint configured via ANTHROPIC_API_KEY / ANTHROPIC_BASE_URL."""
    api_key = _get_cfg("ANTHROPIC_API_KEY")
    if not api_key:
        return (
            f"ERROR [anthropic]: ANTHROPIC_API_KEY is not configured in {ENV_FILE}. "
            "To collaborate with Antigravity's built-in Claude quota without an external Anthropic API key, "
            "use Antigravity's native subagent or /swarm mode alongside `run_team`."
        )
    base_url = _get_cfg("ANTHROPIC_BASE_URL", DEFAULT_ANTHROPIC_BASE_URL)
    chosen_model = model.strip() or _get_cfg("ANTHROPIC_DEFAULT_MODEL", DEFAULT_ANTHROPIC_MODEL)
    return await _call_anthropic_messages(
        base_url=base_url,
        api_key=api_key,
        model=chosen_model,
        prompt=prompt,
        system_prompt=system_prompt,
        file_paths=file_paths,
        include_reasoning=include_reasoning,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_sec=timeout_sec,
        first_token_timeout_sec=first_token_timeout_sec,
    )


@mcp.tool()
async def list_ourfreemodel_models(query: str = "", limit: int = 80, timeout_sec: int = 10) -> str:
    """List currently available models exposed by DeepSeek Harness `our-free-model` local OpenAI gateway.

    Args:
        query: Optional case-insensitive substring filter (e.g. 'claude', 'gpt', 'kimi', 'qwen', 'our-free-model/').
        limit: Maximum number of model IDs to return (default 80).
        timeout_sec: Timeout in seconds.
    """
    base_url = _get_cfg("OURFREEMODEL_BASE_URL", DEFAULT_OURFREEMODEL_BASE_URL)
    api_key = _get_cfg("OURFREEMODEL_API_KEY")
    endpoint = _normalize_openai_endpoint(base_url, "/models")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(
            timeout=max(3, min(timeout_sec, 30)),
            trust_env=not _is_loopback_url(endpoint),
        ) as client:
            resp = await client.get(endpoint, headers=headers)
    except httpx.ConnectError:
        return (
            f"ERROR [our-free-model]: Could not connect to {endpoint}.\n"
            "Please open DeepSeek Harness -> our-free-model plugin settings -> "
            "enable local OpenAI forward/gateway, and keep DeepSeek Harness running."
        )
    except httpx.HTTPError as exc:
        return f"ERROR [our-free-model]: {type(exc).__name__}: {exc}"

    if resp.status_code >= 400:
        return (
            f"ERROR [our-free-model] HTTP {resp.status_code}: {resp.text[:800]}\n"
            f"If 401/403, copy the Gateway/Forward API Key from our-free-model settings into OURFREEMODEL_API_KEY in {ENV_FILE}."
        )

    try:
        data = resp.json()
    except ValueError:
        return f"ERROR [our-free-model]: Non-JSON response: {resp.text[:800]}"

    items = data.get("data", []) if isinstance(data, dict) else []
    model_ids = sorted(str(item.get("id", "")) for item in items if isinstance(item, dict) and item.get("id"))
    if query.strip():
        q = query.strip().lower()
        model_ids = [m for m in model_ids if q in m.lower()]
    total = len(model_ids)
    if total == 0:
        return f"Connected to {endpoint}, but 0 models matched query='{query}'."
    shown = model_ids[: max(1, min(limit, 300))]
    header = f"Available our-free-model models ({len(shown)}/{total} shown, query='{query}') at {base_url}:"
    return header + "\n" + "\n".join(f"- {mid}" for mid in shown)


@mcp.tool()
async def ask_ourfreemodel(
    prompt: str,
    model: str,
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout_sec: int = 180,
    first_token_timeout_sec: int = 0,
) -> str:
    """Call any model exposed by DeepSeek Harness `our-free-model` local OpenAI forward."""
    base_url = _get_cfg("OURFREEMODEL_BASE_URL", DEFAULT_OURFREEMODEL_BASE_URL)
    api_key = _get_cfg("OURFREEMODEL_API_KEY")
    return await _call_openai_compat(
        provider_label=f"our-free-model:{model}",
        base_url=base_url,
        api_key=api_key,
        model=model,
        prompt=prompt,
        system_prompt=system_prompt,
        file_paths=file_paths,
        include_reasoning=include_reasoning,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_sec=timeout_sec,
        first_token_timeout_sec=first_token_timeout_sec,
    )


@mcp.tool()
async def list_wb2api_models(query: str = "", limit: int = 80, timeout_sec: int = 10) -> str:
    """List currently available models exposed by local WorkBuddy2API (`wb2api-panel`) with credit rates."""
    base_url = _get_cfg("WB2API_BASE_URL", DEFAULT_WB2API_BASE_URL)
    api_key = _get_cfg("WB2API_API_KEY")
    endpoint = _normalize_openai_endpoint(base_url, "/models")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        async with httpx.AsyncClient(
            timeout=max(3, min(timeout_sec, 30)),
            trust_env=not _is_loopback_url(endpoint),
        ) as client:
            resp = await client.get(endpoint, headers=headers)
    except httpx.ConnectError:
        wb_hint = _get_cfg("WB2API_DIR", DEFAULT_WB2API_DIR) or "your wb2api-panel directory"
        return (
            f"ERROR [wb2api]: Could not connect to {endpoint}.\n"
            f"Please start wb2api.exe in {wb_hint} and check WB2API_BASE_URL in {ENV_FILE}."
        )
    except httpx.HTTPError as exc:
        return f"ERROR [wb2api]: {type(exc).__name__}: {exc}"

    if resp.status_code >= 400:
        return f"ERROR [wb2api] HTTP {resp.status_code}: {resp.text[:800]}"

    try:
        data = resp.json()
    except ValueError:
        return f"ERROR [wb2api]: Non-JSON response: {resp.text[:800]}"

    items = data.get("data", []) if isinstance(data, dict) else []
    q = query.strip().lower()
    rows: list[str] = []
    for item in sorted(items, key=lambda x: str(x.get("id", "")) if isinstance(x, dict) else ""):
        if not isinstance(item, dict) or not item.get("id"):
            continue
        mid = str(item["id"])
        if q and q not in mid.lower():
            continue
        cr = item.get("credits") or item.get("credit") or ""
        mods = (item.get("modalities") or {}).get("output") if isinstance(item.get("modalities"), dict) else None
        extra = " ".join(p for p in [f"credits={cr}" if cr else "", f"out={mods}" if mods else ""] if p)
        rows.append(f"- {mid}" + (f" ({extra})" if extra else ""))
    if not rows:
        return f"Connected to {endpoint}, but 0 models matched query='{query}'."
    shown = rows[: max(1, min(limit, 200))]
    return f"Available wb2api models ({len(shown)}/{len(rows)} shown) at {base_url}:\n" + "\n".join(shown)


@mcp.tool()
async def ask_wb2api(
    prompt: str,
    model: str = "cn:deepseek-v4-pro",
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    reasoning_effort: str = "medium",
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout_sec: int = 120,
    first_token_timeout_sec: int = 0,
) -> str:
    """Call a model exposed by local WorkBuddy2API (`wb2api-panel`, e.g. `cn:deepseek-v4-pro`, `cn:glm-5.4`, `cn:minimax-m4`, `cn:kimi-k3.1-pro`, `cn:step-5`, `cn:hy4flash-free`).

    Defaults to `reasoning_effort='medium'` and SSE streaming to avoid high-effort timeouts on long reviews.
    """
    base_url = _get_cfg("WB2API_BASE_URL", DEFAULT_WB2API_BASE_URL)
    api_key = _get_cfg("WB2API_API_KEY")
    async with _get_wb2api_sem():
        return await _call_openai_compat(
            provider_label=f"wb2api:{model}",
            base_url=base_url,
            api_key=api_key,
            model=model,
            prompt=prompt,
            system_prompt=system_prompt,
            file_paths=file_paths,
            include_reasoning=include_reasoning,
            reasoning_effort=reasoning_effort,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout_sec=timeout_sec,
            first_token_timeout_sec=first_token_timeout_sec,
        )


@mcp.tool()
async def list_provider_models(
    provider: str = "modelscope",
    query: str = "",
    limit: int = 60,
    timeout_sec: int = 12,
) -> str:
    """List available models from a configured official free-tier provider (`modelscope`, `dashscope`, `zhipu`, `siliconflow`, `volcengine`, `groq`, `nvidia`, `openrouter`)."""
    pid = provider.strip().lower()
    if pid not in EXTRA_PROVIDERS:
        return f"ERROR: Unknown provider '{provider}'. Supported: {', '.join(EXTRA_PROVIDERS.keys())}."
    meta = EXTRA_PROVIDERS[pid]
    api_key = _get_cfg(meta["env_key"])
    if not api_key:
        return f"ERROR [{pid}]: {meta['env_key']} is not set in {ENV_FILE}."
    base_url = _get_cfg(meta["env_url"], meta["default_url"])
    endpoint = _normalize_openai_endpoint(base_url, "/models")
    try:
        async with httpx.AsyncClient(
            timeout=max(5, min(timeout_sec, 30)),
            trust_env=not _is_loopback_url(endpoint),
        ) as client:
            resp = await client.get(endpoint, headers={"Authorization": f"Bearer {api_key}"})
    except httpx.HTTPError as exc:
        return f"ERROR [{pid}]: {type(exc).__name__}: {exc}"
    if resp.status_code >= 400:
        return f"ERROR [{pid}] HTTP {resp.status_code}: {resp.text[:600]}"
    try:
        data = resp.json()
    except ValueError:
        return f"ERROR [{pid}]: Non-JSON response: {resp.text[:600]}"
    items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    ids = sorted(str(x.get("id", "")) for x in items if isinstance(x, dict) and x.get("id"))
    q = query.strip().lower()
    if q:
        ids = [m for m in ids if q in m.lower()]
    if not ids:
        return f"Connected to {pid} ({endpoint}), 0 models matched query='{query}'."
    shown = ids[: max(1, min(limit, 200))]
    return f"Available {meta['label']} models ({len(shown)}/{len(ids)} shown) at {base_url}:\n" + "\n".join(
        f"- {m}" for m in shown
    )


@mcp.tool()
async def ask_provider(
    provider: str,
    prompt: str,
    model: str,
    system_prompt: str = "",
    file_paths: list[str] | None = None,
    include_reasoning: bool = False,
    temperature: float | None = None,
    max_tokens: int | None = None,
    timeout_sec: int = 120,
    first_token_timeout_sec: int = 0,
) -> str:
    """Call any configured official free-tier OpenAI-compatible provider (`modelscope`, `dashscope`, `zhipu`, `siliconflow`, `volcengine`, `groq`, `nvidia`, `openrouter`)."""
    pid = provider.strip().lower()
    if pid not in EXTRA_PROVIDERS:
        return f"ERROR: Unknown provider '{provider}'. Supported: {', '.join(EXTRA_PROVIDERS.keys())}."
    meta = EXTRA_PROVIDERS[pid]
    api_key = _get_cfg(meta["env_key"])
    if not api_key:
        return f"ERROR [{pid}]: {meta['env_key']} is not set. Fill it in {ENV_FILE}."
    base_url = _get_cfg(meta["env_url"], meta["default_url"])
    return await _call_openai_compat(
        provider_label=f"{pid}:{model}",
        base_url=base_url,
        api_key=api_key,
        model=model,
        prompt=prompt,
        system_prompt=system_prompt,
        file_paths=file_paths,
        include_reasoning=include_reasoning,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout_sec=timeout_sec,
        first_token_timeout_sec=first_token_timeout_sec,
    )


@mcp.tool()
async def multi_model_review(
    prompt: str,
    targets: list[str],
    workdir: str = "",
    file_paths: list[str] | None = None,
    git_diff: bool = False,
    system_prompt: str = "",
    include_reasoning: bool = False,
    save_report_path: str = "",
    timeout_sec: int = 180,
) -> str:
    """Send the same prompt/files (or git diff) in parallel to multiple models and return a side-by-side report.

    Supported target specs:
    - "anthropic" | "anthropic:<model>" | "claude:<model>" (e.g. "anthropic:claude-sonnet-4-6")
    - "deepseek" (uses deepseek-v4-pro) | "deepseek:<model>"
    - "ourfreemodel:<model>" (e.g. "ourfreemodel:qodercn/mmodel")
    - "wb2api:<model>" (e.g. "wb2api:cn:deepseek-v4-pro")
    - "<provider>:<model>" for modelscope, dashscope, zhipu, siliconflow, volcengine, groq, nvidia, openrouter
    - "codex" | "codex:<model>" | "codex:<model>:<effort>" (opt-in only; not recommended for routine use)
    """
    if not targets:
        return "ERROR: `targets` must be a non-empty list, e.g. ['deepseek:deepseek-v4-pro', 'dashscope:qwen4-max']."

    effective_prompt = prompt
    if git_diff:
        diff_block = await _collect_git_diff(workdir)
        effective_prompt = f"{diff_block}\n\n{prompt}"

    async def _dispatch(spec: str) -> tuple[str, str]:
        raw = spec.strip()
        lower = raw.lower()
        if lower == "codex" or lower.startswith("codex:"):
            parts = raw.split(":")
            c_model = parts[1].strip() if len(parts) >= 2 else ""
            c_effort = parts[2].strip() if len(parts) >= 3 and parts[2].strip() else "medium"
            res = await _run_codex_exec(
                prompt=f"{system_prompt}\n\n{effective_prompt}".strip() if system_prompt.strip() else effective_prompt,
                workdir=workdir,
                model=c_model,
                reasoning_effort=c_effort,
                file_paths=file_paths,
                timeout_sec=timeout_sec,
            )
            return raw, res

        if lower in ("anthropic", "claude") or lower.startswith("anthropic:") or lower.startswith("claude:"):
            a_model = raw.split(":", 1)[1].strip() if ":" in raw else ""
            res = await ask_anthropic(
                prompt=effective_prompt,
                model=a_model,
                system_prompt=system_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=timeout_sec,
            )
            return raw, res

        if lower == "deepseek" or lower.startswith("deepseek:"):
            d_model = raw.split(":", 1)[1].strip() if ":" in raw else "deepseek-v4-pro"
            res = await ask_deepseek(
                prompt=effective_prompt,
                model=d_model or "deepseek-v4-pro",
                system_prompt=system_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=timeout_sec,
            )
            return raw, res

        if lower.startswith("ourfreemodel:") or lower.startswith("ofm:"):
            o_model = raw.split(":", 1)[1].strip()
            if not o_model:
                return raw, "ERROR: Specify model ID after 'ourfreemodel:', e.g. 'ourfreemodel:qodercn/mmodel'."
            res = await ask_ourfreemodel(
                prompt=effective_prompt,
                model=o_model,
                system_prompt=system_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=timeout_sec,
            )
            return raw, res

        if lower.startswith("wb2api:") or lower.startswith("wb:"):
            w_model = raw.split(":", 1)[1].strip()
            if not w_model:
                return raw, "ERROR: Specify model ID after 'wb2api:', e.g. 'wb2api:cn:deepseek-v4-pro'."
            res = await ask_wb2api(
                prompt=effective_prompt,
                model=w_model,
                system_prompt=system_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=timeout_sec,
            )
            return raw, res

        if ":" in raw:
            prefix, rest = raw.split(":", 1)
            pl = prefix.strip().lower()
            if pl in EXTRA_PROVIDERS and rest.strip():
                res = await ask_provider(
                    provider=pl,
                    prompt=effective_prompt,
                    model=rest.strip(),
                    system_prompt=system_prompt,
                    file_paths=file_paths,
                    include_reasoning=include_reasoning,
                    timeout_sec=timeout_sec,
                )
                return raw, res

        return raw, f"ERROR: Unknown target '{raw}'. Use 'anthropic[:model]', 'deepseek[:model]', 'ourfreemodel:<model>', 'wb2api:<model>', '<extra_provider>:<model>', or 'codex'."

    results = await asyncio.gather(*(_dispatch(t) for t in targets), return_exceptions=True)
    sections: list[str] = []
    pairs: list[tuple[str, str]] = []
    for item in results:
        if isinstance(item, Exception):
            err_txt = f"{type(item).__name__}: {item}"
            pairs.append(("Target Error", err_txt))
            sections.append(f"## Target Error\n{err_txt}")
        else:
            label, text = item
            pairs.append((label, text))
            sections.append(f"## [{label}]\n\n{text}")
    alerts = await _collect_fast_runtime_alerts(pairs)
    banner = _format_alert_banner(alerts)
    if banner:
        sections.insert(0, banner)
    final_report = "\n\n---\n\n".join(sections)
    save_note = _save_report_safely(final_report, save_report_path)
    return f"{save_note}\n\n{final_report}" if save_note else final_report


@mcp.tool()
async def list_teams() -> str:
    """List all curated multi-model expert team presets (merged with optional external `teams.json`) available for `run_team`."""
    teams_map, note = _load_teams()
    lines: list[str] = [
        "Available Multi-Model Expert Teams (`run_team`):",
        "- Tip: pass `team='auto'` to let the server auto-select the best team (`code` / `paper` / `fast` / `redteam` / `daily_free` / `core`) based on files, git_diff, and prompt.",
    ]
    if note:
        lines.append(f"_Custom config: {note}_")
    lines.append("")
    for tid, info in teams_map.items():
        lines.append(f"### `{tid}` — {info['title']}")
        lines.append(f"{info['description']}")
        for m in info["members"]:
            fbs: list[str] = []
            if isinstance(m.get("fallbacks"), list):
                fbs.extend(str(x) for x in m["fallbacks"] if x)
            if m.get("fallback"):
                fbs.append(str(m["fallback"]))
            fb = f" (fallback: {' -> '.join(f'`{x}`' for x in fbs)})" if fbs else ""
            lines.append(f"  - {m['role']} -> `{m['target']}`{fb}")
        lines.append("")
    return "\n".join(lines).strip()


@mcp.tool()
async def run_team(
    prompt: str,
    team: str = "auto",
    file_paths: list[str] | None = None,
    git_diff: bool = False,
    extra_context: str = "",
    output_format: str = "auto",
    peer_review: bool = False,
    include_codex: bool = False,
    workdir: str = "",
    include_reasoning: bool = False,
    reasoning_effort: str = "",
    save_report_path: str = "",
    timeout_sec: int = 120,
) -> str:
    """Run a curated multi-model expert team in parallel with auto team selection, SSE streaming, TTFB circuit-breaking, dynamic failover, optional LLM-Council anonymous peer review, report archiving, and proactive low-quota alerts.

    Args:
        prompt: The question, task, or review request for the team.
        team: 'auto' (default: auto-selects `code`/`paper`/`fast`/`redteam`/`daily_free`/`core` by task/files/git_diff), or an explicit preset/custom team name.
        file_paths: Optional local text file paths (supports `path:start-end` line slices; sensitive files automatically blocked).
        git_diff: If True, collect staged + unstaged `git diff` from `workdir` (read-only) and attach it for review.
        extra_context: Optional shared background instructions appended to each member's system prompt.
        output_format: 'auto' (uses 'structured' for code/paper/redteam and 'concise' for others), 'concise', or 'structured' ([P0/P1/P2 | Location | Evidence | Fix]).
        peer_review: If True (LLM-Council Stage 2), anonymize Stage-1 expert outputs as Expert A/B/C and run a focused 2-reviewer blind cross-examination before Chairman synthesis. Best for high-stakes decisions or deep P0 conflicts.
        include_codex: Opt-in only (not recommended for routine use); adds local read-only Codex CLI as an extra reviewer.
        workdir: Optional workspace path passed to git_diff / Codex.
        include_reasoning: When True, include reasoning_content if returned by reasoning models.
        reasoning_effort: Optional reasoning effort for wb2api/codex ('low', 'medium', 'high'). Defaults to 'low' for 'fast' and 'medium' for others.
        save_report_path: Optional file path to archive the full raw multi-model Markdown report locally (sensitive paths blocked).
        timeout_sec: Total wall-clock budget per member in seconds (default 120, kept safely under Antigravity's 180s MCP limit).
    """
    teams_map, _ = _load_teams()
    raw_key = team.strip().lower()
    auto_reason = ""
    if not raw_key or raw_key == "auto":
        key, auto_reason = _select_auto_team(prompt, file_paths, git_diff, teams_map)
    else:
        key = raw_key
    if key not in teams_map:
        valid = ", ".join(f"'{k}'" for k in ("auto", *teams_map.keys()))
        return f"ERROR: Unknown team '{team}'. Valid teams: {valid}. Call `list_teams` for details."

    team_cfg = teams_map[key]
    members = [dict(m) for m in team_cfg["members"]]
    if include_codex:
        members.append(
            {
                "role": "本地仓库只读审计官 (ChatGPT Codex CLI)",
                "target": "codex",
                "system": (
                    "你担任团队的【本地仓库只读审计官】。结合本地工作区上下文核查代码、配置与事实一致性，"
                    "直接给出可验证的发现。"
                ),
            }
        )

    effective_prompt = prompt
    if git_diff:
        diff_block = await _collect_git_diff(workdir)
        effective_prompt = f"{diff_block}\n\n{prompt}"

    total_budget = max(20, min(int(timeout_sec), 165))
    eff = reasoning_effort.strip() or ("low" if key == "fast" else "medium")
    fmt_raw = output_format.strip().lower()
    if not fmt_raw or fmt_raw == "auto":
        fmt_mode = "structured" if key in ("code", "paper", "redteam") else "concise"
    else:
        fmt_mode = fmt_raw
    if fmt_mode == "structured":
        format_guide = (
            "\n输出要求：严格按清单条目输出，每条必须包含 `[严重度 P0/P1/P2] | 定位(文件/章节/公式) | 证据/反例 | 最小修改建议`，"
            "只报可验证硬伤，总字数控制在 1000 字以内。"
        )
    else:
        format_guide = "\n输出要求：直奔核心问题，分点列出具体定位与修改建议，避免冗长铺垫，总字数控制在 1000 字以内。"

    # Pre-compute configured global auto-fallback routes so external users with partial keys still succeed.
    auto_pool = [r for r in _AUTO_FALLBACK_ROUTES if _is_spec_configured(r)]

    async def _invoke_spec(spec: str, sys_prompt: str, member_timeout: int, ttfb_timeout: int) -> str:
        lower = spec.lower()
        if lower == "codex" or lower.startswith("codex:"):
            parts = spec.split(":")
            c_model = parts[1].strip() if len(parts) >= 2 else ""
            c_effort = parts[2].strip() if len(parts) >= 3 and parts[2].strip() else eff
            return await _run_codex_exec(
                prompt=f"{sys_prompt}\n\n{effective_prompt}",
                workdir=workdir,
                model=c_model,
                reasoning_effort=c_effort,
                file_paths=file_paths,
                timeout_sec=member_timeout,
            )

        if lower in ("anthropic", "claude") or lower.startswith("anthropic:") or lower.startswith("claude:"):
            a_model = spec.split(":", 1)[1].strip() if ":" in spec else ""
            return await ask_anthropic(
                prompt=effective_prompt,
                model=a_model,
                system_prompt=sys_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=member_timeout,
                first_token_timeout_sec=ttfb_timeout,
            )

        if lower == "deepseek" or lower.startswith("deepseek:"):
            d_model = spec.split(":", 1)[1].strip() if ":" in spec else "deepseek-v4-pro"
            return await ask_deepseek(
                prompt=effective_prompt,
                model=d_model or "deepseek-v4-pro",
                system_prompt=sys_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=member_timeout,
                first_token_timeout_sec=ttfb_timeout,
            )

        if lower.startswith("ourfreemodel:") or lower.startswith("ofm:"):
            o_model = spec.split(":", 1)[1].strip()
            return await ask_ourfreemodel(
                prompt=effective_prompt,
                model=o_model,
                system_prompt=sys_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                timeout_sec=member_timeout,
                first_token_timeout_sec=ttfb_timeout,
            )

        if lower.startswith("wb2api:") or lower.startswith("wb:"):
            w_model = spec.split(":", 1)[1].strip()
            return await ask_wb2api(
                prompt=effective_prompt,
                model=w_model,
                system_prompt=sys_prompt,
                file_paths=file_paths,
                include_reasoning=include_reasoning,
                reasoning_effort=eff,
                timeout_sec=member_timeout,
                first_token_timeout_sec=ttfb_timeout,
            )

        if ":" in spec:
            prefix, rest = spec.split(":", 1)
            pl = prefix.strip().lower()
            if pl in EXTRA_PROVIDERS and rest.strip():
                return await ask_provider(
                    provider=pl,
                    prompt=effective_prompt,
                    model=rest.strip(),
                    system_prompt=sys_prompt,
                    file_paths=file_paths,
                    include_reasoning=include_reasoning,
                    timeout_sec=member_timeout,
                    first_token_timeout_sec=ttfb_timeout,
                )

        return f"ERROR: Unsupported target spec '{spec}'."

    async def _run_member(member: dict[str, Any], member_idx: int) -> tuple[str, str]:
        role_label = str(member["role"])
        primary = str(member["target"]).strip()
        raw_candidates: list[str] = [primary]
        if isinstance(member.get("fallbacks"), list):
            raw_candidates.extend(str(x).strip() for x in member["fallbacks"] if str(x).strip())
        if member.get("fallback"):
            raw_candidates.append(str(member["fallback"]).strip())

        # Deduplicate while preserving order, filtering out clearly unconfigured providers
        configured_chain: list[str] = []
        seen: set[str] = set()
        for c in raw_candidates:
            if c and c not in seen and _is_spec_configured(c):
                configured_chain.append(c)
                seen.add(c)

        # If user doesn't have the preset's local gateways/keys, dynamically add an available configured route
        if not configured_chain and auto_pool:
            pick = auto_pool[member_idx % len(auto_pool)]
            configured_chain.append(pick)
            seen.add(pick)
        elif len(configured_chain) == 1 and auto_pool:
            for alt in auto_pool:
                if alt not in seen:
                    configured_chain.append(alt)
                    seen.add(alt)
                    break

        if not configured_chain:
            configured_chain = [primary]

        sys_prompt = str(member["system"]) + format_guide
        if extra_context.strip():
            sys_prompt = f"{sys_prompt}\n\n补充背景：\n{extra_context.strip()}"

        t_start = time.monotonic()
        errors: list[str] = []
        for i, spec in enumerate(configured_chain[:3]):
            remaining = int(total_budget - (time.monotonic() - t_start))
            if i > 0 and remaining < 20:
                break
            has_next = i < (min(len(configured_chain), 3) - 1) and remaining >= 50
            # Enable TTFB circuit-breaker when a backup route exists so a hung endpoint cannot burn the whole budget.
            ttfb = 30 if has_next else 0
            step_budget = min(remaining, 95) if i > 0 else remaining
            res = await _invoke_spec(spec, sys_prompt, max(15, step_budget), ttfb)
            if not res.startswith("ERROR"):
                if spec != primary:
                    return role_label, f"> [主路线 `{primary}` 不可用或未配置，已自动路由至 `{spec}`]\n\n{res}"
                return role_label, res
            errors.append(f"[{spec}] {res}")

        return role_label, "\n\n".join(errors) if errors else f"ERROR: All routes failed for `{role_label}`."

    t_team_start = time.monotonic()
    results = await asyncio.gather(*(_run_member(m, idx) for idx, m in enumerate(members)), return_exceptions=True)
    route_tag = f" (auto -> `{key}`: {auto_reason}, format=`{fmt_mode}`)" if auto_reason else f" (format=`{fmt_mode}`)"
    council_tag = " + Stage-2 Anonymous Peer Review" if peer_review else ""
    header = f"# Team Run: `{key}` — {team_cfg['title']} ({len(members)} members){route_tag}{council_tag}\n"
    sections: list[str] = [header]
    pairs: list[tuple[str, str]] = []
    valid_stage1: list[tuple[str, str]] = []
    for item in results:
        if isinstance(item, Exception):
            err_txt = f"{type(item).__name__}: {item}"
            pairs.append(("Member Error", err_txt))
            sections.append(f"## Member Error\n{err_txt}")
        else:
            role_label, text = item
            pairs.append((role_label, text))
            sections.append(f"## {role_label}\n\n{text}")
            if not text.lstrip().startswith("ERROR") and "[Fallback" not in text[:120]:
                valid_stage1.append((role_label, text))

    # Optional LLM-Council Stage 2: Anonymized Peer Cross-Examination (Expert A/B/C...)
    if peer_review and len(valid_stage1) >= 2:
        rem_stage2 = int(min(total_budget + 35, 165) - (time.monotonic() - t_team_start))
        if rem_stage2 >= 25:
            anon_blocks: list[str] = []
            anon_key_lines: list[str] = []
            for idx_s, (r_label, r_text) in enumerate(valid_stage1):
                code = chr(ord("A") + idx_s) if idx_s < 26 else str(idx_s + 1)
                # Strip provider footer & route banners so Stage-2 judges cannot see model/provider identity.
                cleaned_body = re.sub(r"\n---\n\[[^\]]+\]\s*$", "", r_text.strip(), flags=re.DOTALL)
                cleaned_body = re.sub(r"^> \[主路线[^\n]+\]\s*", "", cleaned_body).strip()
                anon_blocks.append(f"### 专家 {code}\n{cleaned_body[:3200]}")
                anon_key_lines.append(f"- **专家 {code}** = {r_label}")

            stage2_prompt = (
                f"原始任务：\n{prompt[:1500]}\n\n"
                "以下是多位匿名专家的独立初审意见（已隐去模型身份以消除品牌偏见）：\n\n"
                + "\n\n".join(anon_blocks)
                + "\n\n请你作为独立交叉评审官，严格完成以下三项（总字数 ≤ 700 字）：\n"
                "1. **最强实锤排序**：哪位专家（如 专家 A/B）指出的核心硬伤最具说服力？说明依据；\n"
                "2. **抓出疑似误报/幻觉**：哪位专家的哪条意见缺乏依据、自相矛盾或属于吹毛求疵？\n"
                "3. **独苗高价值发现**：有没有仅由某一位专家独自发现、但极可能真实致命的盲区？"
            )
            stage2_sys = (
                "你担任 LLM Council 第二阶段【匿名交叉评审官】。"
                "你不知道各专家背后的模型品牌，只能基于逻辑严密性、反例质量与证据力度客观评判。"
            )
            # Pick up to 2 distinct configured routes for Stage 2 judges
            judge_specs: list[str] = []
            for m in members:
                cand = str(m.get("target") or "").strip()
                if cand and cand not in judge_specs and _is_spec_configured(cand):
                    judge_specs.append(cand)
                if len(judge_specs) >= 2:
                    break
            for cand in auto_pool:
                if len(judge_specs) >= 2:
                    break
                if cand not in judge_specs:
                    judge_specs.append(cand)

            async def _run_judge(j_idx: int, j_spec: str) -> tuple[str, str]:
                j_label = f"交叉评审官 #{j_idx + 1} (`{j_spec}`)"
                orig_effective = effective_prompt
                try:
                    # Pass only stage2_prompt directly without re-sending giant raw files twice
                    j_lower = j_spec.lower()
                    s2_budget = min(rem_stage2, 60)
                    if j_lower in ("anthropic", "claude") or j_lower.startswith("anthropic:") or j_lower.startswith("claude:"):
                        m_id = j_spec.split(":", 1)[1].strip() if ":" in j_spec else ""
                        res = await ask_anthropic(prompt=stage2_prompt, model=m_id, system_prompt=stage2_sys, timeout_sec=s2_budget)
                    elif j_lower == "deepseek" or j_lower.startswith("deepseek:"):
                        m_id = j_spec.split(":", 1)[1].strip() if ":" in j_spec else "deepseek-v4-pro"
                        res = await ask_deepseek(prompt=stage2_prompt, model=m_id or "deepseek-v4-pro", system_prompt=stage2_sys, timeout_sec=s2_budget)
                    elif j_lower.startswith("wb2api:") or j_lower.startswith("wb:"):
                        res = await ask_wb2api(prompt=stage2_prompt, model=j_spec.split(":", 1)[1].strip(), system_prompt=stage2_sys, reasoning_effort="low", timeout_sec=s2_budget)
                    elif j_lower.startswith("ourfreemodel:") or j_lower.startswith("ofm:"):
                        res = await ask_ourfreemodel(prompt=stage2_prompt, model=j_spec.split(":", 1)[1].strip(), system_prompt=stage2_sys, timeout_sec=s2_budget)
                    elif ":" in j_spec and j_spec.split(":", 1)[0].strip().lower() in EXTRA_PROVIDERS:
                        p_id, m_id = j_spec.split(":", 1)
                        res = await ask_provider(provider=p_id.strip().lower(), prompt=stage2_prompt, model=m_id.strip(), system_prompt=stage2_sys, timeout_sec=s2_budget)
                    else:
                        res = f"ERROR: Unsupported Stage-2 judge '{j_spec}'."
                    return j_label, res
                finally:
                    _ = orig_effective

            if judge_specs:
                judge_results = await asyncio.gather(*(_run_judge(i, sp) for i, sp in enumerate(judge_specs)), return_exceptions=True)
                s2_parts: list[str] = ["## Stage 2: 匿名交叉互评（LLM Council Peer Review）\n"]
                s2_parts.append("### 匿名身份对照（仅交由主控 Chairman 终审使用）\n" + "\n".join(anon_key_lines))
                for jr in judge_results:
                    if isinstance(jr, Exception):
                        s2_parts.append(f"### Judge Error\n{type(jr).__name__}: {jr}")
                    else:
                        jl, jt = jr
                        pairs.append((jl, jt))
                        s2_parts.append(f"### {jl}\n\n{jt}")
                sections.append("\n\n".join(s2_parts))
        else:
            sections.append("## Stage 2: 匿名交叉互评（已跳过）\n\n> 剩余总预算不足 25s，已保留全部 Stage-1 初审结果交由主控裁决。")

    alerts = await _collect_fast_runtime_alerts(pairs)
    banner = _format_alert_banner(alerts)
    if banner:
        sections.insert(1, banner)
    final_report = "\n\n---\n\n".join(sections)
    save_note = _save_report_safely(final_report, save_report_path)
    return f"{save_note}\n\n{final_report}" if save_note else final_report


# ── Quota & Usage Dashboard (Native Antigravity MCP App) ──────────────────────


async def _fetch_deepseek_quota() -> dict[str, Any]:
    api_key = _get_cfg("DEEPSEEK_API_KEY")
    base_url = _get_cfg("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL)
    if not api_key:
        return {
            "configured": False,
            "status": "unconfigured",
            "base_url": base_url,
            "is_available": False,
            "balances": [],
            "error": "未配置 DEEPSEEK_API_KEY",
        }
    parsed = urlparse(base_url.strip())
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else "https://api.deepseek.com"
    endpoint = f"{origin}/user/balance"
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=not _is_loopback_url(endpoint)) as client:
            resp = await client.get(endpoint, headers={"Authorization": f"Bearer {api_key}"})
        if resp.status_code == 200:
            data = resp.json()
            return {
                "configured": True,
                "status": "ok",
                "base_url": base_url,
                "is_available": bool(data.get("is_available", False)),
                "balances": data.get("balance_infos") or [],
                "error": "",
            }
        return {
            "configured": True,
            "status": "error",
            "base_url": base_url,
            "is_available": False,
            "balances": [],
            "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
        }
    except Exception as exc:
        return {
            "configured": True,
            "status": "error",
            "base_url": base_url,
            "is_available": False,
            "balances": [],
            "error": f"{type(exc).__name__}: {exc}",
        }


async def _read_codex_quota() -> dict[str, Any]:
    if not _codex_enabled():
        return {
            "enabled": False,
            "installed": False,
            "login_status": "默认已隐藏（不推荐直接接入 GPT；如需查看请设 ENABLE_CODEX=1）",
            "plan_type": "",
            "snapshot_at": "",
            "primary": None,
            "secondary": None,
            "credits": None,
            "rate_limit_reached_type": None,
        }
    now = int(time.time())
    codex_cmd = _resolve_codex_cmd()
    login_status = "未安装"
    installed = bool(codex_cmd)
    if codex_cmd:
        try:
            proc = await asyncio.create_subprocess_exec(
                *codex_cmd,
                "login",
                "status",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=6)
            login_status = (
                out_b.decode("utf-8", errors="replace") + " " + err_b.decode("utf-8", errors="replace")
            ).strip() or f"exit {proc.returncode}"
        except Exception as exc:
            login_status = f"检查异常: {exc}"

    result: dict[str, Any] = {
        "enabled": True,
        "installed": installed,
        "login_status": login_status,
        "plan_type": "",
        "snapshot_at": "",
        "primary": None,
        "secondary": None,
        "credits": None,
        "rate_limit_reached_type": None,
    }

    sessions_dir = Path.home() / ".codex" / "sessions"
    if not sessions_dir.is_dir():
        return result

    try:
        files = sorted(sessions_dir.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return result

    def _shape_window(win: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(win, dict):
            return None
        used = float(win.get("used_percent") or 0.0)
        resets_at = int(win.get("resets_at") or 0)
        expired = resets_at > 0 and resets_at <= now
        return {
            "used_percent": round(used, 1),
            "remaining_percent": round(max(0.0, 100.0 - used), 1),
            "window_minutes": int(win.get("window_minutes") or 0),
            "resets_at": resets_at,
            "resets_in_sec": max(0, resets_at - now) if resets_at > 0 else 0,
            "window_expired": expired,
        }

    for f in files[:15]:
        try:
            lines = f.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if "rate_limits" not in line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            payload = ev.get("payload")
            if not isinstance(payload, dict):
                continue
            rl = payload.get("rate_limits")
            if isinstance(rl, dict) and (rl.get("primary") or rl.get("secondary")):
                result["plan_type"] = str(rl.get("plan_type") or "")
                result["snapshot_at"] = str(ev.get("timestamp") or "")
                result["primary"] = _shape_window(rl.get("primary"))
                result["secondary"] = _shape_window(rl.get("secondary"))
                result["credits"] = rl.get("credits")
                result["rate_limit_reached_type"] = rl.get("rate_limit_reached_type")
                return result
    return result


async def _fetch_ourfreemodel_quota() -> dict[str, Any]:
    now_ms = int(time.time() * 1000)
    today = datetime.now().strftime("%Y-%m-%d")
    base_url = _get_cfg("OURFREEMODEL_BASE_URL", DEFAULT_OURFREEMODEL_BASE_URL)
    api_key = _get_cfg("OURFREEMODEL_API_KEY")
    models_endpoint = _normalize_openai_endpoint(base_url, "/models")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    listening = False
    model_count = 0
    gateway_error = ""
    try:
        async with httpx.AsyncClient(timeout=4, trust_env=not _is_loopback_url(models_endpoint)) as client:
            r = await client.get(models_endpoint, headers=headers)
        if r.status_code == 200:
            listening = True
            body = r.json()
            model_count = len(body.get("data", [])) if isinstance(body, dict) else 0
        else:
            gateway_error = f"HTTP {r.status_code}"
    except httpx.ConnectError:
        gateway_error = "网关未监听（请启动 our-free-model 独立服务或 DeepSeek Harness）"
    except Exception as exc:
        gateway_error = f"{type(exc).__name__}: {exc}"

    standalone_dir = Path.home() / ".our-free-model" / "channel-pack"
    legacy_dsh_dir = Path.home() / ".dsh" / "channel-pack"
    dsh_dir = standalone_dir if (standalone_dir.is_dir() or ":18900" in base_url) else legacy_dsh_dir
    providers: dict[str, dict[str, Any]] = {}

    # 1. Read strictly non-secret account metadata (enabled, expiry, cooldowns)
    state_file = dsh_dir / "state.json"
    if state_file.is_file():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8", errors="replace"))
            for acc in st.get("accounts") or []:
                if not isinstance(acc, dict):
                    continue
                prov = str(acc.get("provider") or "unknown")
                entry = providers.setdefault(
                    prov,
                    {
                        "provider": prov,
                        "accounts": 0,
                        "enabled": False,
                        "expires_at": 0,
                        "expires_in_sec": None,
                        "active_cooldowns": [],
                        "today_requests": 0,
                        "today_tokens": 0,
                        "today_errors": 0,
                        "total_requests": 0,
                        "total_tokens": 0,
                        "checkin": "",
                    },
                )
                entry["accounts"] += 1
                if acc.get("enabled"):
                    entry["enabled"] = True
                exp = int(acc.get("expiresAt") or 0)
                if exp > entry["expires_at"]:
                    entry["expires_at"] = exp
                    entry["expires_in_sec"] = int((exp - now_ms) / 1000)
                rl_map = acc.get("modelRateLimits") or {}
                if isinstance(rl_map, dict):
                    for m_name, until_ms in rl_map.items():
                        if isinstance(until_ms, (int, float)) and until_ms > now_ms:
                            entry["active_cooldowns"].append(
                                {"model": str(m_name), "until_ms": int(until_ms), "wait_sec": int((until_ms - now_ms) / 1000)}
                            )
        except Exception:
            pass

    # 2. Read token-ledger.json (today + cumulative token & request stats)
    today_models: list[dict[str, Any]] = []
    ledger_file = dsh_dir / "token-ledger.json"
    if ledger_file.is_file():
        try:
            lg = json.loads(ledger_file.read_text(encoding="utf-8", errors="replace"))
            days = lg.get("days") or {}
            for day_key, bucket in days.items():
                if not isinstance(bucket, dict):
                    continue
                for composite, stats in bucket.items():
                    if not isinstance(stats, dict):
                        continue
                    parts = str(composite).split("|")
                    prov = parts[1] if len(parts) >= 2 else "unknown"
                    model_name = parts[3] if len(parts) >= 4 else composite
                    req = int(stats.get("requests") or 0)
                    errs = int(stats.get("errors") or 0)
                    inp = int(stats.get("inputTokens") or 0)
                    out = int(stats.get("outputTokens") or 0)
                    tok = inp + out
                    entry = providers.setdefault(
                        prov,
                        {
                            "provider": prov,
                            "accounts": 0,
                            "enabled": False,
                            "expires_at": 0,
                            "expires_in_sec": None,
                            "active_cooldowns": [],
                            "today_requests": 0,
                            "today_tokens": 0,
                            "today_errors": 0,
                            "total_requests": 0,
                            "total_tokens": 0,
                            "checkin": "",
                        },
                    )
                    entry["total_requests"] += req
                    entry["total_tokens"] += tok
                    if day_key == today:
                        entry["today_requests"] += req
                        entry["today_tokens"] += tok
                        entry["today_errors"] += errs
                        tps_cnt = int(stats.get("tpsCount") or 0)
                        avg_tps = round(float(stats.get("tpsSum") or 0.0) / tps_cnt, 1) if tps_cnt > 0 else 0.0
                        today_models.append(
                            {
                                "provider": prov,
                                "model": model_name,
                                "requests": req,
                                "errors": errs,
                                "input_tokens": inp,
                                "output_tokens": out,
                                "total_tokens": tok,
                                "avg_tps": avg_tps,
                            }
                        )
        except Exception:
            pass

    # 3. Read auto-checkin.json summary
    checkin_summary = ""
    checkin_date = ""
    checkin_file = dsh_dir / "auto-checkin.json"
    if checkin_file.is_file():
        try:
            ck = json.loads(checkin_file.read_text(encoding="utf-8", errors="replace"))
            checkin_summary = str(ck.get("lastResult") or "")
            checkin_date = str(ck.get("lastDate") or "")
            for ch in ck.get("channels") or []:
                if isinstance(ch, dict):
                    p_name = str(ch.get("provider") or "")
                    if p_name in providers:
                        providers[p_name]["checkin"] = str(ch.get("text") or "")
        except Exception:
            pass

    # Sort providers: active main channels (qodercn/loomy) first, then today used, then alphabetical
    def _prov_sort(item: dict[str, Any]) -> tuple[int, int, str]:
        p = item["provider"]
        prio = 0 if p in ("qodercn", "loomy") else (1 if item["today_requests"] > 0 else 2)
        return (prio, -item["today_tokens"], p)

    provider_list = sorted(providers.values(), key=_prov_sort)
    today_models.sort(key=lambda x: (-x["total_tokens"], -x["requests"]))

    configured = bool(api_key or listening or standalone_dir.parent.is_dir() or legacy_dsh_dir.is_dir())
    return {
        "configured": configured,
        "listening": listening,
        "base_url": base_url,
        "key_set": bool(api_key),
        "model_count": model_count,
        "error": gateway_error,
        "checkin_date": checkin_date,
        "checkin_summary": checkin_summary,
        "providers": provider_list,
        "today_models": today_models[:20],
    }


def _read_bridge_usage() -> dict[str, Any]:
    today = datetime.now().strftime("%Y-%m-%d")
    today_calls = 0
    today_tokens = 0
    total_calls = 0
    total_tokens = 0
    by_model: dict[str, dict[str, Any]] = {}
    by_provider_today: dict[str, dict[str, int]] = {}
    recent: list[dict[str, Any]] = []

    if USAGE_LOG_FILE.is_file():
        try:
            for line in USAGE_LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                total_calls += 1
                tok = int(rec.get("total_tokens") or 0)
                total_tokens += tok
                prov = str(rec.get("provider") or "")
                if rec.get("day") == today:
                    today_calls += 1
                    today_tokens += tok
                    if prov:
                        pt = by_provider_today.setdefault(prov, {"calls": 0, "tokens": 0})
                        pt["calls"] += 1
                        pt["tokens"] += tok
                m_key = f"{prov or '?'}:{rec.get('model', '?')}"
                agg = by_model.setdefault(
                    m_key,
                    {"key": m_key, "provider": prov, "model": rec.get("model", ""), "calls": 0, "ok": 0, "tokens": 0},
                )
                agg["calls"] += 1
                if rec.get("ok"):
                    agg["ok"] += 1
                agg["tokens"] += tok
                recent.append(rec)
        except OSError:
            pass

    models_sorted = sorted(by_model.values(), key=lambda x: (-x["tokens"], -x["calls"]))
    return {
        "today_calls": today_calls,
        "today_tokens": today_tokens,
        "total_calls": total_calls,
        "total_tokens": total_tokens,
        "by_model": models_sorted[:15],
        "by_provider_today": by_provider_today,
        "recent": list(reversed(recent[-12:])),
    }


async def _fetch_wb2api_quota() -> dict[str, Any]:
    now = int(time.time())
    base_url = _get_cfg("WB2API_BASE_URL", DEFAULT_WB2API_BASE_URL)
    api_key = _get_cfg("WB2API_API_KEY")
    wb_dir_raw = _get_cfg("WB2API_DIR", DEFAULT_WB2API_DIR)
    wb_dir = Path(wb_dir_raw).expanduser() if wb_dir_raw else None
    parsed = urlparse(base_url.strip())
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else "http://127.0.0.1:7863"

    listening = False
    healthy_accounts = 0
    total_accounts = 0
    realm_servable: dict[str, Any] = {}
    model_count = 0
    error = ""

    try:
        async with httpx.AsyncClient(timeout=4, trust_env=not _is_loopback_url(origin)) as client:
            h = await client.get(f"{origin}/healthz")
            if h.status_code == 200:
                listening = True
                hd = h.json()
                healthy_accounts = int(hd.get("healthy") or 0)
                total_accounts = int(hd.get("total") or 0)
                realm_servable = hd.get("realm_servable") or {}
                m = await client.get(
                    _normalize_openai_endpoint(base_url, "/models"),
                    headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
                )
                if m.status_code == 200:
                    model_count = len(m.json().get("data", []))
            else:
                error = f"HTTP {h.status_code}"
    except httpx.ConnectError:
        error = "服务未启动（双击 wb2api.exe 后可用）"
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"

    total_credits = 0
    expiring_credits = 0
    earliest_expiry = ""
    earliest_expiry_in_sec: int | None = None
    earliest_remaining = 0
    last_checkin_day = ""
    expiry_buckets: list[dict[str, Any]] = []
    req_count = 0
    tok_count = 0

    state_file = (wb_dir / "data" / "state.json") if wb_dir else None
    if state_file and state_file.is_file():
        try:
            st = json.loads(state_file.read_text(encoding="utf-8", errors="replace"))
            accounts = st.get("accounts") or {}
            if isinstance(accounts, dict):
                for _uid, acc in accounts.items():
                    if not isinstance(acc, dict) or acc.get("disabled"):
                        continue
                    total_credits += int(acc.get("credits") or 0)
                    expiring_credits += int(acc.get("credits_expiring") or 0)
                    if acc.get("last_checkin_day"):
                        last_checkin_day = max(last_checkin_day, str(acc["last_checkin_day"]))
                    tu = acc.get("token_usage") or {}
                    if isinstance(tu, dict):
                        req_count += int(tu.get("request_count") or 0)
                        tok_count += int(tu.get("total_tokens") or 0)
                    ee = str(acc.get("credits_earliest_expiry") or "")
                    if ee:
                        try:
                            dt_exp = datetime.fromisoformat(ee)
                            sec_left = int(dt_exp.timestamp() - now)
                            if earliest_expiry_in_sec is None or sec_left < earliest_expiry_in_sec:
                                earliest_expiry_in_sec = sec_left
                                earliest_expiry = ee
                                earliest_remaining = int(acc.get("credits_earliest_remaining") or 0)
                        except ValueError:
                            pass
                    for b in acc.get("credits_expiry_buckets") or []:
                        if isinstance(b, dict) and int(b.get("remain") or 0) > 0:
                            expiry_buckets.append(
                                {
                                    "date": str(b.get("date") or ""),
                                    "expires_at": str(b.get("expires_at") or ""),
                                    "remain": int(b.get("remain") or 0),
                                }
                            )
        except Exception:
            pass

    expiry_buckets.sort(key=lambda x: x["date"])
    configured = bool(api_key or wb_dir_raw or listening)
    return {
        "configured": configured,
        "listening": listening,
        "base_url": base_url,
        "panel_url": f"{origin}/panel/",
        "healthy_accounts": healthy_accounts,
        "total_accounts": total_accounts,
        "realm_servable": realm_servable,
        "model_count": model_count,
        "error": error,
        "credits": total_credits,
        "credits_expiring": expiring_credits,
        "earliest_expiry": earliest_expiry,
        "earliest_expiry_in_sec": earliest_expiry_in_sec,
        "earliest_remaining": earliest_remaining,
        "last_checkin_day": last_checkin_day,
        "expiry_buckets": expiry_buckets[:8],
        "request_count": req_count,
        "total_tokens": tok_count,
    }


async def _fetch_anthropic_quota(bridge: dict[str, Any]) -> dict[str, Any]:
    api_key = _get_cfg("ANTHROPIC_API_KEY")
    base_url = _get_cfg("ANTHROPIC_BASE_URL", DEFAULT_ANTHROPIC_BASE_URL)
    default_model = _get_cfg("ANTHROPIC_DEFAULT_MODEL", DEFAULT_ANTHROPIC_MODEL)
    today_st = (bridge.get("by_provider_today") or {}).get("anthropic", {"calls": 0, "tokens": 0})
    if not api_key:
        return {
            "configured": False,
            "status": "unconfigured",
            "base_url": base_url,
            "default_model": default_model,
            "model_count": 0,
            "detail": "",
            "today_calls": today_st["calls"],
            "today_tokens": today_st["tokens"],
        }
    cleaned = base_url.strip().rstrip("/")
    models_url = f"{cleaned}/models" if cleaned.endswith("/v1") else f"{cleaned}/v1/models"
    status = "configured"
    model_count = 0
    detail = ""
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=not _is_loopback_url(models_url)) as client:
            r = await client.get(
                models_url,
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            )
        if r.status_code == 200:
            status = "ok"
            try:
                body = r.json()
                items = body.get("data", []) if isinstance(body, dict) else []
                model_count = len(items)
            except ValueError:
                pass
        elif r.status_code in (401, 403):
            status = "auth_error"
            detail = f"HTTP {r.status_code} (检查 ANTHROPIC_API_KEY)"
        else:
            status = "configured"
            detail = f"/v1/models HTTP {r.status_code}"
    except Exception as exc:
        status = "error"
        detail = f"{type(exc).__name__}"
    return {
        "configured": True,
        "status": status,
        "base_url": base_url,
        "default_model": default_model,
        "model_count": model_count,
        "detail": detail,
        "today_calls": today_st["calls"],
        "today_tokens": today_st["tokens"],
    }


async def _fetch_extra_providers_quota(bridge: dict[str, Any]) -> list[dict[str, Any]]:
    per_prov_today: dict[str, dict[str, int]] = bridge.get("by_provider_today") or {}

    async def _probe_one(pid: str, meta: dict[str, str]) -> dict[str, Any] | None:
        key = _get_cfg(meta["env_key"])
        if not key:
            return None
        base_url = _get_cfg(meta["env_url"], meta["default_url"])
        endpoint = _normalize_openai_endpoint(base_url, "/models")
        status = "configured"
        model_count = 0
        detail = ""
        try:
            async with httpx.AsyncClient(timeout=5, trust_env=not _is_loopback_url(endpoint)) as client:
                r = await client.get(endpoint, headers={"Authorization": f"Bearer {key}"})
            if r.status_code == 200:
                status = "ok"
                try:
                    body = r.json()
                    items = body.get("data", []) if isinstance(body, dict) else (body if isinstance(body, list) else [])
                    model_count = len(items)
                except ValueError:
                    pass
            elif r.status_code in (401, 403):
                status = "auth_error"
                detail = f"HTTP {r.status_code} (检查 Key)"
            else:
                # Some providers (e.g. Volcengine Ark / Zhipu) may not expose /models; key may still work for chat
                status = "configured"
                detail = f"/models HTTP {r.status_code}"
        except Exception as exc:
            status = "error"
            detail = f"{type(exc).__name__}"

        today_st = per_prov_today.get(pid, {"calls": 0, "tokens": 0})
        return {
            "id": pid,
            "label": meta["label"],
            "base_url": base_url,
            "status": status,
            "model_count": model_count,
            "detail": detail,
            "quota_note": meta["quota_note"],
            "today_calls": today_st["calls"],
            "today_tokens": today_st["tokens"],
        }

    probed = await asyncio.gather(*(_probe_one(pid, m) for pid, m in EXTRA_PROVIDERS.items()))
    return [x for x in probed if x is not None]


async def _collect_quota_snapshot() -> dict[str, Any]:
    bridge = _read_bridge_usage()
    teams_map, teams_note = _load_teams()
    ds, ant, cx, ofm, wb, extras = await asyncio.gather(
        _fetch_deepseek_quota(),
        _fetch_anthropic_quota(bridge),
        _read_codex_quota(),
        _fetch_ourfreemodel_quota(),
        _fetch_wb2api_quota(),
        _fetch_extra_providers_quota(bridge),
    )
    teams_meta = [
        {
            "id": tid,
            "title": info["title"],
            "description": info["description"],
            "members": [m["role"] for m in info["members"]],
        }
        for tid, info in teams_map.items()
    ]
    snap: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "local_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "config_info": {
            "env_file": str(ENV_FILE),
            "env_exists": ENV_FILE.is_file(),
            "teams_file": str(TEAMS_FILE),
            "teams_custom": TEAMS_FILE.is_file(),
            "teams_note": teams_note,
            "enable_codex": _codex_enabled(),
            "quota_alerts_enabled": _quota_alerts_enabled(),
        },
        "deepseek": ds,
        "anthropic": ant,
        "codex": cx,
        "ourfreemodel": ofm,
        "wb2api": wb,
        "extra_providers": extras,
        "bridge_usage": bridge,
        "teams": teams_meta,
    }
    snap["alerts"] = _build_snapshot_alerts(snap)
    return snap


def _format_quota_summary(snap: dict[str, Any]) -> str:
    lines: list[str] = [f"多模型额度快照 ({snap['local_time']}):"]
    alerts = snap.get("alerts") or []
    if alerts:
        lines.append("⚠️ 额度与状态预警:")
        for a in alerts:
            icon = "[严重]" if a.get("level") == "danger" else "[提醒]"
            lines.append(f"  - {icon} {a.get('source')}: {a.get('message')} -> {a.get('suggestion')}")
    ds = snap["deepseek"]
    if ds["configured"]:
        if ds["status"] == "ok" and ds["balances"]:
            bal_str = ", ".join(
                f"{b.get('total_balance')} {b.get('currency')} (充值 {b.get('topped_up_balance')}, 赠送 {b.get('granted_balance')})"
                for b in ds["balances"]
            )
            lines.append(f"- DeepSeek 官方余额: {bal_str} (可用={ds['is_available']})")
        else:
            lines.append(f"- DeepSeek 官方余额: {ds.get('error') or ds['status']}")

    ant = snap.get("anthropic") or {}
    if ant.get("configured"):
        st = f"在线 ({ant.get('model_count', 0)} 模型)" if ant.get("status") == "ok" else (ant.get("detail") or ant.get("status"))
        lines.append(
            f"- Anthropic Messages API (Claude): {st} | 默认 {ant.get('default_model')} | 今日 {ant.get('today_calls', 0)} 次 / {ant.get('today_tokens', 0)} tok"
        )

    cx = snap["codex"]
    if cx.get("enabled"):
        p = cx.get("primary")
        s = cx.get("secondary")
        if p or s:
            p_txt = (
                f"5h窗口 剩 {p['remaining_percent']}% (已用 {p['used_percent']}%{'，已过重置点' if p['window_expired'] else ''})"
                if p
                else "5h窗口 N/A"
            )
            s_txt = (
                f"7天窗口 剩 {s['remaining_percent']}% (已用 {s['used_percent']}%{'，已过重置点' if s['window_expired'] else ''})"
                if s
                else "7天窗口 N/A"
            )
            lines.append(f"- ChatGPT / Codex ({cx.get('plan_type') or 'unknown'}): {p_txt} | {s_txt} [快照于 {cx.get('snapshot_at')}]")
        else:
            lines.append(f"- ChatGPT / Codex: {cx.get('login_status')} (尚无本地限额快照)")

    wb = snap.get("wb2api") or {}
    if wb.get("configured"):
        wb_st = f"在线 ({wb.get('model_count', 0)} 模型)" if wb.get("listening") else f"离线 ({wb.get('error', '')})"
        exp_note = ""
        if wb.get("earliest_remaining") and wb.get("earliest_expiry"):
            exp_note = f"，其中 {wb['earliest_remaining']} 积分将于 {wb['earliest_expiry'][:16].replace('T', ' ')} 过期"
        lines.append(f"- WorkBuddy (wb2api): {wb_st} | 积分 {wb.get('credits', 0)}{exp_note}")

    ofm = snap["ourfreemodel"]
    if ofm.get("configured"):
        if ofm["listening"]:
            lines.append(f"- our-free-model 网关: 在线 ({ofm['model_count']} 模型 @ {ofm['base_url']})")
        else:
            lines.append(f"- our-free-model 网关: 离线 ({ofm.get('error')})")

    for ex in snap.get("extra_providers") or []:
        st = f"在线 ({ex['model_count']} 模型)" if ex["status"] == "ok" else (ex["detail"] or ex["status"])
        lines.append(f"- {ex['label']} ({ex['id']}): {st} | 今日 {ex['today_calls']} 次 / {ex['today_tokens']} tok | {ex['quota_note']}")

    bu = snap["bridge_usage"]
    lines.append(f"- 本桥接累计记录: 今日 {bu['today_calls']} 次 ({bu['today_tokens']} tokens) / 总计 {bu['total_calls']} 次 ({bu['total_tokens']} tokens)")
    return "\n".join(lines)


@mcp.resource(
    QUOTA_APP_URI,
    name="多模型额度看板",
    description="Interactive quota & usage dashboard for DeepSeek Official, ChatGPT Codex, and our-free-model.",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def quota_app_html() -> str:
    if QUOTA_HTML_FILE.is_file():
        return QUOTA_HTML_FILE.read_text(encoding="utf-8")
    return "<!doctype html><html><body><h3>quota_app.html 尚未生成</h3></body></html>"


@mcp.tool(
    name="open_quota_panel",
    title="多模型额度",
    meta=QUOTA_PANE_META,
    structured_output=False,
)
async def open_quota_panel() -> CallToolResult:
    """Open the interactive Multi-Model Quota & Usage Dashboard in the side pane (or sidebar global view)."""
    snap = await _collect_quota_snapshot()
    return CallToolResult(
        content=[TextContent(type="text", text=_format_quota_summary(snap))],
        structuredContent=snap,
    )


@mcp.tool(
    name="get_quota_snapshot",
    title="刷新多模型额度",
    meta=APP_AND_MODEL_META,
    structured_output=False,
)
async def get_quota_snapshot() -> CallToolResult:
    """Fetch live quota/balance snapshot for DeepSeek Official API, ChatGPT Codex, and our-free-model gateway."""
    snap = await _collect_quota_snapshot()
    return CallToolResult(
        content=[TextContent(type="text", text=_format_quota_summary(snap))],
        structuredContent=snap,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
