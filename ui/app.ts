import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';

type BalanceInfo = {
  currency?: string;
  total_balance?: string;
  granted_balance?: string;
  topped_up_balance?: string;
};

type CodexWindow = {
  used_percent: number;
  remaining_percent: number;
  window_minutes: number;
  resets_at: number;
  resets_in_sec: number;
  window_expired: boolean;
};

type QuotaSnapshot = {
  generated_at: string;
  local_time: string;
  config_info?: {
    env_file: string;
    env_exists: boolean;
    teams_file: string;
    teams_custom: boolean;
    teams_note: string;
    enable_codex: boolean;
  };
  deepseek: {
    configured: boolean;
    status: string;
    base_url: string;
    is_available: boolean;
    balances: BalanceInfo[];
    error: string;
  };
  anthropic?: {
    configured: boolean;
    status: string;
    base_url: string;
    default_model: string;
    model_count: number;
    detail: string;
    today_calls: number;
    today_tokens: number;
  };
  codex: {
    enabled?: boolean;
    installed: boolean;
    login_status: string;
    plan_type: string;
    snapshot_at: string;
    primary: CodexWindow | null;
    secondary: CodexWindow | null;
    credits?: { has_credits?: boolean; unlimited?: boolean; balance?: string } | null;
    rate_limit_reached_type?: string | null;
  };
  ourfreemodel: {
    configured?: boolean;
    listening: boolean;
    base_url: string;
    key_set: boolean;
    model_count: number;
    error: string;
    checkin_date: string;
    checkin_summary: string;
    providers: Array<{
      provider: string;
      accounts: number;
      enabled: boolean;
      expires_at: number;
      expires_in_sec: number | null;
      active_cooldowns: Array<{ model: string; wait_sec: number }>;
      today_requests: number;
      today_tokens: number;
      today_errors: number;
      total_requests: number;
      total_tokens: number;
      checkin: string;
    }>;
    today_models: Array<{
      provider: string;
      model: string;
      requests: number;
      errors: number;
      input_tokens: number;
      output_tokens: number;
      total_tokens: number;
      avg_tps: number;
    }>;
  };
  wb2api?: {
    configured?: boolean;
    listening: boolean;
    base_url: string;
    panel_url: string;
    healthy_accounts: number;
    total_accounts: number;
    realm_servable: Record<string, boolean>;
    model_count: number;
    error: string;
    credits: number;
    credits_expiring: number;
    earliest_expiry: string;
    earliest_expiry_in_sec: number | null;
    earliest_remaining: number;
    last_checkin_day: string;
    expiry_buckets: Array<{ date: string; expires_at: string; remain: number }>;
    request_count: number;
    total_tokens: number;
  };
  extra_providers?: Array<{
    id: string;
    label: string;
    base_url: string;
    status: string;
    model_count: number;
    detail: string;
    quota_note: string;
    today_calls: number;
    today_tokens: number;
  }>;
  bridge_usage: {
    today_calls: number;
    today_tokens: number;
    total_calls: number;
    total_tokens: number;
    by_model: Array<{
      key: string;
      provider: string;
      model: string;
      calls: number;
      ok: number;
      tokens: number;
    }>;
    recent: Array<{
      ts: number;
      provider: string;
      model: string;
      ok: boolean;
      latency_ms: number;
      total_tokens: number;
      error?: string;
    }>;
  };
  teams: Array<{
    id: string;
    title: string;
    description: string;
    members: string[];
  }>;
  alerts?: Array<{
    level: 'danger' | 'warn' | string;
    source: string;
    message: string;
    suggestion: string;
  }>;
};

let currentSnap: QuotaSnapshot | null = null;
let activeTab: 'models' | 'bridge' | 'teams' = 'models';
let showUnconfigured = false;
let isRefreshing = false;
let lastError = '';

const root = document.getElementById('app')!;

function esc(str: unknown): string {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtNum(n: number | undefined | null): string {
  const v = Number(n || 0);
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(2)}M`;
  if (v >= 10_000) return `${(v / 1_000).toFixed(1)}k`;
  return v.toLocaleString('en-US');
}

function fmtDuration(sec: number): string {
  if (sec <= 0) return '现在';
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}天${h}小时`;
  if (h > 0) return `${h}小时${m}分`;
  return `${Math.max(1, m)}分钟`;
}

function fmtUnixLocal(tsSec: number): string {
  if (!tsSec) return '—';
  const d = new Date(tsSec * 1000);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  const hh = String(d.getHours()).padStart(2, '0');
  const mi = String(d.getMinutes()).padStart(2, '0');
  return `${mm}-${dd} ${hh}:${mi}`;
}

function fmtIsoLocal(iso: string): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return fmtUnixLocal(Math.floor(d.getTime() / 1000));
}

function barTone(remainingPct: number): 'ok' | 'warn' | 'danger' {
  if (remainingPct >= 40) return 'ok';
  if (remainingPct >= 15) return 'warn';
  return 'danger';
}

function renderCodexBar(label: string, win: CodexWindow | null): string {
  if (!win) {
    return `<div class="meter-row"><div class="meter-head"><span>${esc(label)}</span><span class="muted">暂无数据</span></div></div>`;
  }
  const rem = win.window_expired ? 100 : win.remaining_percent;
  const tone = win.window_expired ? 'ok' : barTone(rem);
  const sub = win.window_expired
    ? `已过重置点 (${fmtUnixLocal(win.resets_at)}) · 下次调用刷新`
    : `已用 ${win.used_percent}% · ${fmtDuration(win.resets_in_sec)}后重置 (${fmtUnixLocal(win.resets_at)})`;
  return `
    <div class="meter-row">
      <div class="meter-head">
        <span>${esc(label)}</span>
        <strong class="tone-${tone}">${win.window_expired ? '已重置' : `剩 ${rem}%`}</strong>
      </div>
      <div class="meter-track"><div class="meter-fill tone-${tone}" style="width:${Math.max(2, Math.min(100, rem))}%"></div></div>
      <div class="meter-sub">${esc(sub)}</div>
    </div>
  `;
}

function renderDeepSeekCard(snap: QuotaSnapshot): string {
  const ds = snap.deepseek;
  if (!ds.configured && !showUnconfigured) return '';
  const ok = ds.status === 'ok' && ds.is_available;
  const badge = !ds.configured
    ? `<span class="badge warn">未配置</span>`
    : ok
      ? `<span class="badge ok">可用</span>`
      : `<span class="badge danger">异常</span>`;

  let body = '';
  if (ds.status === 'ok' && ds.balances.length > 0) {
    const main = ds.balances[0];
    const sym = main.currency === 'CNY' ? '¥' : main.currency === 'USD' ? '$' : '';
    const extra = ds.balances
      .slice(1)
      .map((b) => `${b.total_balance} ${b.currency}`)
      .join(' · ');
    body = `
      <div class="hero-val">${esc(sym)}${esc(main.total_balance)} <span class="hero-unit">${esc(main.currency || '')}</span></div>
      <div class="kv-row">
        <span>充值余额 <strong>${esc(sym)}${esc(main.topped_up_balance)}</strong></span>
        <span>赠送余额 <strong>${esc(sym)}${esc(main.granted_balance)}</strong></span>
      </div>
      ${extra ? `<div class="muted small">其他币种：${esc(extra)}</div>` : ''}
      <div class="pill-row">
        <span class="chip">deepseek-v4-pro</span>
        <span class="chip">deepseek-flash</span>
      </div>
    `;
  } else {
    body = `<div class="err-box">${esc(ds.error || '无法读取余额')}</div>`;
  }

  return `
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">DeepSeek 官方 API</div>
          <div class="card-sub">实时账户余额</div>
        </div>
        ${badge}
      </div>
      ${body}
    </section>
  `;
}

function renderAnthropicCard(snap: QuotaSnapshot): string {
  const ant = snap.anthropic;
  if (!ant) return '';
  if (!ant.configured && !showUnconfigured) return '';
  const badge = !ant.configured
    ? `<span class="badge warn">未配置</span>`
    : ant.status === 'ok'
      ? `<span class="badge ok">在线${ant.model_count ? ` · ${ant.model_count} 模型` : ''}</span>`
      : ant.status === 'configured'
        ? `<span class="badge ok">已配置</span>`
        : `<span class="badge danger">异常</span>`;

  const body = !ant.configured
    ? `<div class="muted small">在 <code>bridge.env</code> 填写 <code>ANTHROPIC_API_KEY</code>（可选 <code>ANTHROPIC_BASE_URL</code>）即可直连 Claude 家族；也可通过 Antigravity 原生子智能体 / <code>/swarm</code> 合法联动内置 Claude 额度。</div>`
    : `
      <div class="kv-row">
        <span>今日调用 <strong>${ant.today_calls} 次</strong></span>
        <span>今日 Token <strong>${fmtNum(ant.today_tokens)}</strong></span>
      </div>
      ${ant.detail ? `<div class="muted small">${esc(ant.detail)}</div>` : ''}
      <div class="pill-row">
        <span class="chip">anthropic:${esc(ant.default_model)}</span>
      </div>
    `;

  return `
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">Anthropic Messages API (Claude)</div>
          <div class="card-sub">${esc(ant.base_url)}</div>
        </div>
        ${badge}
      </div>
      ${body}
    </section>
  `;
}

function renderCodexCard(snap: QuotaSnapshot): string {
  const cx = snap.codex;
  if (!cx.enabled && !showUnconfigured) return '';
  if (!cx.enabled) {
    return `
      <section class="card">
        <div class="card-head">
          <div>
            <div class="card-title">ChatGPT / Codex CLI</div>
            <div class="card-sub">可选后端（默认关闭）</div>
          </div>
          <span class="badge warn">已隐藏</span>
        </div>
        <div class="muted small">${esc(cx.login_status)}</div>
      </section>
    `;
  }
  const loggedIn = cx.login_status.toLowerCase().includes('logged in');
  const plan = cx.plan_type ? cx.plan_type.toUpperCase() : 'CLI';
  const badge = !cx.installed
    ? `<span class="badge danger">未安装</span>`
    : loggedIn
      ? `<span class="badge ok">${esc(plan)} · 已登录</span>`
      : `<span class="badge warn">未登录</span>`;

  let body = '';
  if (cx.primary || cx.secondary) {
    const credits = cx.credits?.balance ? `额外 Credits: ${cx.credits.balance}` : '';
    body = `
      ${renderCodexBar('5 小时滚动额度', cx.primary)}
      ${renderCodexBar('7 天周总额度', cx.secondary)}
      <div class="muted small foot-note">
        快照时间：${esc(fmtIsoLocal(cx.snapshot_at))}${credits ? ` · ${esc(credits)}` : ''}
      </div>
    `;
  } else {
    body = `<div class="muted small">状态：${esc(cx.login_status)}<br/>尚未在本机 Codex 会话中发现限额快照，调用一次 Codex 后自动显示。</div>`;
  }

  return `
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">ChatGPT / Codex</div>
          <div class="card-sub">套餐限额窗口</div>
        </div>
        ${badge}
      </div>
      ${body}
    </section>
  `;
}

function renderWb2apiCard(snap: QuotaSnapshot): string {
  const wb = snap.wb2api;
  if (!wb) return '';
  if (!wb.configured && !wb.listening && !showUnconfigured) return '';
  const badge = wb.listening
    ? `<span class="badge ok">在线 · ${wb.model_count} 模型</span>`
    : `<span class="badge warn">未运行</span>`;

  const urgent =
    wb.earliest_expiry_in_sec !== null &&
    wb.earliest_expiry_in_sec > 0 &&
    wb.earliest_expiry_in_sec <= 7 * 86400 &&
    wb.earliest_remaining > 0;

  const expBox = urgent
    ? `<div class="warn-box">⚠️ <strong>${fmtNum(wb.earliest_remaining)} 积分</strong>将在 <strong>${esc(
        fmtDuration(wb.earliest_expiry_in_sec!)
      )}</strong> 后过期 (${esc(fmtIsoLocal(wb.earliest_expiry))})，建议优先使用 <code>credits</code> 团消耗！</div>`
    : '';

  const buckets = wb.expiry_buckets.slice(0, 4).map((b) => `${b.date}: ${fmtNum(b.remain)}`).join(' · ');

  return `
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">WorkBuddy (wb2api)</div>
          <div class="card-sub">${esc(wb.base_url)}</div>
        </div>
        ${badge}
      </div>
      <div class="hero-val">${fmtNum(wb.credits)} <span class="hero-unit">积分</span></div>
      ${expBox}
      ${wb.error ? `<div class="err-box">${esc(wb.error)}</div>` : ''}
      <div class="kv-row">
        <span>临期池 <strong>${fmtNum(wb.credits_expiring)}</strong></span>
        <span>可用账号 <strong>${wb.healthy_accounts}/${wb.total_accounts}</strong></span>
        ${wb.last_checkin_day ? `<span>最近签到 <strong>${esc(wb.last_checkin_day)}</strong></span>` : ''}
      </div>
      <div class="pill-row">
        <span class="chip">cn:deepseek-v4-pro</span>
        <span class="chip">cn:glm-5.4</span>
        <span class="chip">cn:minimax-m4</span>
        <span class="chip">cn:kimi-k3.1-pro</span>
        <span class="chip">cn:step-5</span>
      </div>
      ${buckets ? `<div class="muted tiny foot-note">到期分布：${esc(buckets)}</div>` : ''}
    </section>
  `;
}

function renderExtraProvidersCard(snap: QuotaSnapshot): string {
  const list = snap.extra_providers || [];
  if (!list.length) return '';
  const rows = list
    .map((ex) => {
      const cls = ex.status === 'ok' ? 'ok' : ex.status === 'configured' ? 'neutral' : 'danger';
      const right =
        ex.status === 'ok'
          ? `${ex.model_count ? `${ex.model_count} 模型 · ` : ''}今日 ${ex.today_calls} 次 / ${fmtNum(ex.today_tokens)} tok`
          : ex.detail || ex.status;
      return `
        <div class="prov-item">
          <div class="prov-left">
            <span class="dot dot-${cls}"></span>
            <div>
              <strong>${esc(ex.label)}</strong>
              <div class="muted tiny">${esc(ex.quota_note)}</div>
            </div>
          </div>
          <div class="prov-right muted small">${esc(right)}</div>
        </div>
      `;
    })
    .join('');

  return `
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">官方免费池扩展</div>
          <div class="card-sub">bridge.env 已配置 ${list.length} 家</div>
        </div>
        <span class="badge ok">已接入</span>
      </div>
      <div class="prov-list">${rows}</div>
    </section>
  `;
}

function renderOfmCard(snap: QuotaSnapshot): string {
  const ofm = snap.ourfreemodel;
  if (!ofm.configured && !ofm.listening && !showUnconfigured) return '';
  const badge = ofm.listening
    ? `<span class="badge ok">在线 · ${ofm.model_count} 模型</span>`
    : `<span class="badge warn">未监听</span>`;

  const provRows = ofm.providers
    .filter((p) => p.enabled || p.today_requests > 0)
    .slice(0, 8)
    .map((p) => {
      const expExpired = p.expires_in_sec !== null && p.expires_in_sec <= 0;
      const expTxt =
        p.expires_in_sec === null
          ? '长期'
          : expExpired
            ? '凭据已过期'
            : `剩 ${fmtDuration(p.expires_in_sec)}`;
      const cdTxt =
        p.active_cooldowns.length > 0 ? `冷却 ${p.active_cooldowns.length} 模型` : '';
      const healthy = p.enabled && !expExpired && !cdTxt && p.today_errors === 0;
      const statusCls = healthy
        ? 'ok'
        : expExpired || cdTxt || p.today_errors > 0
          ? 'warn'
          : 'neutral';
      const rightMeta = cdTxt || (p.today_requests > 0 ? `今日 ${p.today_requests} 次 / ${fmtNum(p.today_tokens)} tok` : expTxt);
      return `
        <div class="prov-item">
          <div class="prov-left">
            <span class="dot dot-${statusCls}"></span>
            <strong>${esc(p.provider)}</strong>
          </div>
          <div class="prov-right muted small" title="${esc(expTxt)} ${esc(p.checkin)}">${esc(rightMeta)}</div>
        </div>
      `;
    })
    .join('');

  return `
    <section class="card">
      <div class="card-head">
        <div>
          <div class="card-title">our-free-model 本地网关</div>
          <div class="card-sub">${esc(ofm.base_url)}</div>
        </div>
        ${badge}
      </div>
      ${ofm.error ? `<div class="err-box">${esc(ofm.error)}</div>` : ''}
      <div class="prov-list">${provRows || '<div class="muted small">暂无已启用渠道记录</div>'}</div>
      ${
        ofm.checkin_summary
          ? `<div class="muted small foot-note">签到 (${esc(ofm.checkin_date)})：${esc(ofm.checkin_summary)}</div>`
          : ''
      }
    </section>
  `;
}

function renderTabBody(snap: QuotaSnapshot): string {
  if (activeTab === 'models') {
    const rows = snap.ourfreemodel.today_models;
    if (!rows.length) {
      return `<div class="empty">今日暂无 our-free-model 网关调用记录。</div>`;
    }
    return `
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>渠道 / 模型</th><th class="num">次数</th><th class="num">Tokens</th><th class="num">速度</th></tr>
          </thead>
          <tbody>
            ${rows
              .map(
                (r) => `
                <tr>
                  <td>
                    <div class="m-name">${esc(r.model)}</div>
                    <div class="muted tiny">${esc(r.provider)}${r.errors ? ` · <span class="tone-danger">${r.errors} 失败</span>` : ''}</div>
                  </td>
                  <td class="num">${r.requests}</td>
                  <td class="num">${fmtNum(r.total_tokens)}</td>
                  <td class="num">${r.avg_tps ? `${r.avg_tps} t/s` : '—'}</td>
                </tr>`
              )
              .join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  if (activeTab === 'bridge') {
    const bu = snap.bridge_usage;
    const recentHtml = bu.recent.length
      ? bu.recent
          .map(
            (r) => `
            <div class="log-item">
              <span class="dot ${r.ok ? 'dot-ok' : 'dot-danger'}"></span>
              <div class="log-main">
                <div class="m-name">${esc(r.model)}</div>
                <div class="muted tiny">${esc(fmtUnixLocal(r.ts))} · ${(r.latency_ms / 1000).toFixed(1)}s · ${fmtNum(r.total_tokens)} tok${r.error ? ` · ${esc(r.error)}` : ''}</div>
              </div>
            </div>`
          )
          .join('')
      : `<div class="empty">尚无 Antigravity 桥接日志，从下次通过 MCP 调用开始自动记录。</div>`;

    return `
      <div class="stat-strip">
        <div class="stat-box"><div class="muted tiny">今日调用</div><strong>${bu.today_calls} 次</strong></div>
        <div class="stat-box"><div class="muted tiny">今日 Token</div><strong>${fmtNum(bu.today_tokens)}</strong></div>
        <div class="stat-box"><div class="muted tiny">累计调用</div><strong>${bu.total_calls} 次</strong></div>
        <div class="stat-box"><div class="muted tiny">累计 Token</div><strong>${fmtNum(bu.total_tokens)}</strong></div>
      </div>
      <div class="log-list">${recentHtml}</div>
    `;
  }

  // teams tab
  return `
    <div class="team-list">
      ${snap.teams
        .map(
          (t) => `
          <div class="team-item">
            <div class="team-head">
              <strong>${esc(t.title)}</strong>
              <span class="chip">team="${esc(t.id)}"</span>
            </div>
            <div class="muted small">${esc(t.description)}</div>
            <div class="pill-row">
              ${t.members.map((m) => `<span class="mini-pill">${esc(m)}</span>`).join('')}
            </div>
          </div>`
        )
        .join('')}
    </div>
  `;
}

function render(): void {
  if (!currentSnap) {
    root.innerHTML = `
      <div class="wrap">
        <header class="topbar">
          <div>
            <h1>多模型额度看板</h1>
            <div class="muted small">DeepSeek · ChatGPT Codex · our-free-model</div>
          </div>
          <button id="btn-refresh" class="btn" ${isRefreshing ? 'disabled' : ''}>${isRefreshing ? '刷新中…' : '刷新'}</button>
        </header>
        ${lastError ? `<div class="err-box">${esc(lastError)}</div>` : `<div class="empty">正在拉取最新额度快照…</div>`}
      </div>
    `;
    bindEvents();
    return;
  }

  const cardsHtml = [
    renderDeepSeekCard(currentSnap),
    renderAnthropicCard(currentSnap),
    renderWb2apiCard(currentSnap),
    renderOfmCard(currentSnap),
    renderExtraProvidersCard(currentSnap),
    renderCodexCard(currentSnap),
  ]
    .filter(Boolean)
    .join('');

  const emptyGuide = !cardsHtml
    ? `<section class="card">
        <div class="card-title">尚未检测到已配置的外部后端</div>
        <div class="muted small">
          请在 <code>${esc(currentSnap.config_info?.env_file || 'bridge.env')}</code> 中填入任意一个平台的 API Key（推荐阿里云百炼 <code>DASHSCOPE_API_KEY</code>、魔搭社区 <code>MODELSCOPE_API_KEY</code>、<code>DEEPSEEK_API_KEY</code> 或 <code>ANTHROPIC_API_KEY</code>），保存后点击右上角「立即刷新」即刻生效。
        </div>
      </section>`
    : '';

  const cfgMeta = currentSnap.config_info
    ? `<div class="muted tiny">配置：<code>${esc(currentSnap.config_info.env_file)}</code>${
        currentSnap.config_info.teams_custom ? ` · 已加载自定义 <code>teams.json</code>` : ''
      }</div>`
    : '';

  const alertItems = currentSnap.alerts || [];
  const alertsHtml = alertItems.length
    ? `<div style="display:flex;flex-direction:column;gap:6px">${alertItems
        .map((a) => {
          const cls = a.level === 'danger' ? 'err-box' : 'warn-box';
          const icon = a.level === 'danger' ? '🔴' : '⚠️';
          return `<div class="${cls}">${icon} <strong>${esc(a.source)}</strong>：${esc(a.message)}<div class="tiny" style="opacity:.9;margin-top:2px">${esc(a.suggestion)}</div></div>`;
        })
        .join('')}</div>`
    : '';

  root.innerHTML = `
    <div class="wrap">
      <header class="topbar">
        <div>
          <h1>多模型额度看板</h1>
          <div class="muted small">更新于 ${esc(currentSnap.local_time)}</div>
        </div>
        <div style="display:flex;gap:6px;align-items:center">
          <button id="btn-toggle-unconf" class="btn">${showUnconfigured ? '仅看已配置' : '显示全部'}</button>
          <button id="btn-refresh" class="btn" ${isRefreshing ? 'disabled' : ''}>${isRefreshing ? '刷新中…' : '立即刷新'}</button>
        </div>
      </header>
      ${lastError ? `<div class="err-box">${esc(lastError)}</div>` : ''}
      ${alertsHtml}
      ${cardsHtml ? `<div class="grid">${cardsHtml}</div>` : emptyGuide}
      <section class="card details-card">
        <div class="tabs">
          <button class="tab ${activeTab === 'models' ? 'active' : ''}" data-tab="models">今日模型明细</button>
          <button class="tab ${activeTab === 'bridge' ? 'active' : ''}" data-tab="bridge">桥接调用日志</button>
          <button class="tab ${activeTab === 'teams' ? 'active' : ''}" data-tab="teams">${currentSnap.teams.length} 支专家团队</button>
        </div>
        <div class="tab-body">${renderTabBody(currentSnap)}</div>
      </section>
      ${cfgMeta}
    </div>
  `;
  bindEvents();
}

function bindEvents(): void {
  const btn = document.getElementById('btn-refresh');
  if (btn) {
    btn.addEventListener('click', () => {
      void refreshLive();
    });
  }
  const toggleBtn = document.getElementById('btn-toggle-unconf');
  if (toggleBtn) {
    toggleBtn.addEventListener('click', () => {
      showUnconfigured = !showUnconfigured;
      render();
    });
  }
  document.querySelectorAll<HTMLButtonElement>('.tab').forEach((el) => {
    el.addEventListener('click', () => {
      const next = el.dataset.tab as 'models' | 'bridge' | 'teams' | undefined;
      if (next && next !== activeTab) {
        activeTab = next;
        render();
      }
    });
  });
}

const app = new App({ name: 'Multi-Model Quota', version: '1.2.0' }, {});

async function refreshLive(): Promise<void> {
  if (isRefreshing) return;
  isRefreshing = true;
  lastError = '';
  render();
  try {
    const res = await app.callServerTool({
      name: 'get_quota_snapshot',
      arguments: {},
    });
    if (res?.structuredContent) {
      currentSnap = res.structuredContent as unknown as QuotaSnapshot;
    } else if (res?.isError) {
      lastError = '刷新失败：工具返回错误';
    }
  } catch (err) {
    lastError = `刷新失败：${err instanceof Error ? err.message : String(err)}`;
  } finally {
    isRefreshing = false;
    render();
  }
}

app.ontoolinput = () => {
  if (!currentSnap) render();
};

app.ontoolresult = (result) => {
  if (result?.structuredContent) {
    currentSnap = result.structuredContent as unknown as QuotaSnapshot;
    lastError = '';
    render();
  }
};

app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

async function boot(): Promise<void> {
  render();
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  // If opened from sidebar/pane without initial tool result, fetch snapshot automatically.
  setTimeout(() => {
    if (!currentSnap && !isRefreshing) {
      void refreshLive();
    }
  }, 250);
}

void boot();
