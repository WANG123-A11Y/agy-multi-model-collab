import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import * as esbuild from 'esbuild';

const buildDir = path.dirname(fileURLToPath(import.meta.url));
const outHtmlPath = path.resolve(buildDir, '..', 'scripts', 'quota_app.html');

const result = await esbuild.build({
  entryPoints: [path.join(buildDir, 'app.ts')],
  bundle: true,
  format: 'iife',
  target: 'es2022',
  minify: true,
  write: false,
});

const jsBundle = result.outputFiles[0].text.replace(/<\/script>/gi, '<\\/script>');

const css = `
:root {
  color-scheme: light dark;
  --bg: var(--color-background-primary, #111318);
  --bg-card: var(--color-background-secondary, #191d25);
  --bg-subtle: var(--color-background-tertiary, #222834);
  --fg: var(--color-text-primary, #eef1f6);
  --fg-muted: var(--color-text-secondary, #98a2b3);
  --border: var(--color-border-primary, rgba(255,255,255,0.10));
  --ok: var(--color-text-success, #22c55e);
  --ok-bg: var(--color-background-success, rgba(34,197,94,0.14));
  --warn: var(--color-text-warning, #f59e0b);
  --warn-bg: var(--color-background-warning, rgba(245,158,11,0.15));
  --danger: var(--color-text-danger, #ef4444);
  --danger-bg: var(--color-background-danger, rgba(239,68,68,0.15));
  --accent: var(--color-text-info, #3b82f6);
  --accent-bg: var(--color-background-info, rgba(59,130,246,0.14));
  --font: var(--font-sans, "Segoe UI", system-ui, -apple-system, sans-serif);
}
[data-theme="light"] {
  --bg: var(--color-background-primary, #f7f8fa);
  --bg-card: var(--color-background-secondary, #ffffff);
  --bg-subtle: var(--color-background-tertiary, #f0f2f6);
  --fg: var(--color-text-primary, #181c23);
  --fg-muted: var(--color-text-secondary, #647084);
  --border: var(--color-border-primary, rgba(15,23,42,0.10));
}
* { box-sizing: border-box; }
html, body {
  margin: 0; padding: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font);
  font-size: 13px;
  line-height: 1.45;
}
.wrap {
  padding: 14px;
  max-width: 1120px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
h1 { margin: 0; font-size: 16px; font-weight: 650; letter-spacing: -0.01em; }
.muted { color: var(--fg-muted); }
.small { font-size: 12px; }
.tiny { font-size: 11px; }
.btn {
  appearance: none;
  border: 1px solid var(--border);
  background: var(--bg-card);
  color: var(--fg);
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 12px;
  font-weight: 550;
  cursor: pointer;
  transition: opacity .15s, background .15s;
}
.btn:hover:not(:disabled) { background: var(--bg-subtle); }
.btn:disabled { opacity: 0.55; cursor: default; }
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 12px;
}
.card {
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 13px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.card-title { font-size: 13.5px; font-weight: 650; }
.card-sub { font-size: 11.5px; color: var(--fg-muted); margin-top: 1px; }
.badge {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
}
.badge.ok { color: var(--ok); background: var(--ok-bg); }
.badge.warn { color: var(--warn); background: var(--warn-bg); }
.badge.danger { color: var(--danger); background: var(--danger-bg); }
.hero-val { font-size: 26px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.15; }
.hero-unit { font-size: 13px; font-weight: 550; color: var(--fg-muted); }
.kv-row {
  display: flex; flex-wrap: wrap; gap: 12px;
  font-size: 12px; color: var(--fg-muted);
}
.kv-row strong { color: var(--fg); font-weight: 600; }
.pill-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 2px; }
.chip {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 6px;
  background: var(--bg-subtle);
  border: 1px solid var(--border);
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}
.mini-tag {
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--accent-bg);
  color: var(--accent);
  font-weight: 600;
}
.mini-pill {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--bg-subtle);
  color: var(--fg);
}
.meter-row { display: flex; flex-direction: column; gap: 4px; }
.meter-head { display: flex; justify-content: space-between; font-size: 12px; }
.meter-track {
  height: 7px; border-radius: 999px;
  background: var(--bg-subtle); overflow: hidden;
}
.meter-fill { height: 100%; border-radius: 999px; transition: width .3s ease; }
.meter-fill.tone-ok { background: var(--ok); }
.meter-fill.tone-warn { background: var(--warn); }
.meter-fill.tone-danger { background: var(--danger); }
.tone-ok { color: var(--ok); }
.tone-warn { color: var(--warn); }
.tone-danger { color: var(--danger); }
.meter-sub { font-size: 11px; color: var(--fg-muted); }
.foot-note { border-top: 1px solid var(--border); padding-top: 7px; margin-top: 2px; }
.prov-list { display: flex; flex-direction: column; gap: 6px; }
.prov-item {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 4px 6px; border-radius: 7px; background: var(--bg-subtle);
}
.prov-left { display: flex; align-items: center; gap: 6px; font-size: 12px; }
.prov-right { text-align: right; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; display: inline-block; }
.dot-ok { background: var(--ok); }
.dot-warn { background: var(--warn); }
.dot-danger { background: var(--danger); }
.dot-neutral { background: var(--fg-muted); opacity: 0.55; }
.err-box {
  padding: 8px 10px; border-radius: 8px;
  background: var(--danger-bg); color: var(--danger);
  font-size: 12px; word-break: break-word;
}
.warn-box {
  padding: 8px 10px; border-radius: 8px;
  background: var(--warn-bg); color: var(--warn);
  font-size: 12px; line-height: 1.45; word-break: break-word;
}
.warn-box code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  background: rgba(0,0,0,0.16); padding: 1px 4px; border-radius: 4px;
}
.details-card { padding: 10px 14px 14px; }
.tabs { display: flex; gap: 6px; border-bottom: 1px solid var(--border); padding-bottom: 8px; flex-wrap: wrap; }
.tab {
  appearance: none; border: 1px solid transparent; background: transparent;
  color: var(--fg-muted); padding: 5px 10px; border-radius: 7px;
  font-size: 12px; font-weight: 550; cursor: pointer;
}
.tab:hover { background: var(--bg-subtle); color: var(--fg); }
.tab.active {
  background: var(--accent-bg); color: var(--accent); border-color: transparent;
}
.tab-body { margin-top: 6px; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th {
  text-align: left; font-weight: 600; color: var(--fg-muted);
  padding: 6px 6px; border-bottom: 1px solid var(--border); font-size: 11px;
}
td { padding: 7px 6px; border-bottom: 1px solid var(--border); vertical-align: top; }
tr:last-child td { border-bottom: none; }
.num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.m-name { font-weight: 550; word-break: break-word; }
.stat-strip {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(95px, 1fr));
  gap: 8px; margin-bottom: 10px;
}
.stat-box {
  background: var(--bg-subtle); border-radius: 8px; padding: 8px 10px;
  display: flex; flex-direction: column; gap: 2px;
}
.stat-box strong { font-size: 14px; }
.log-list, .team-list { display: flex; flex-direction: column; gap: 7px; }
.log-item {
  display: flex; align-items: flex-start; gap: 8px;
  padding: 6px 8px; border-radius: 8px; background: var(--bg-subtle);
}
.log-main { min-width: 0; flex: 1; }
.team-item {
  padding: 9px 10px; border-radius: 9px; background: var(--bg-subtle);
  display: flex; flex-direction: column; gap: 5px;
}
.team-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.empty { padding: 18px 8px; text-align: center; color: var(--fg-muted); font-size: 12.5px; }
`;

const html = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>多模型额度看板</title>
  <style>${css}</style>
</head>
<body>
  <div id="app"></div>
  <script>${jsBundle}</script>
</body>
</html>
`;

fs.writeFileSync(outHtmlPath, html, 'utf8');
console.log(`Built ${outHtmlPath} (${Buffer.byteLength(html, 'utf8')} bytes)`);
