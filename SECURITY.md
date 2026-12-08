# 安全策略 / Security Policy

## 支持的版本 / Supported Versions

仅对最新正式发布的 Minor 版本及 `main` 分支提供安全修复支持：

| Version | Supported |
| :--- | :--- |
| `1.4.x` (Latest) | ✅ Supported |
| `< 1.4.0` | ❌ Please upgrade to the latest release |

---

## 安全设计边界 / Security Design Boundaries

本插件涉及本地 API Key 读取、本地文件附加（`file_paths`）与跨端模型调用，核心安全约定如下：

1. **密钥不入仓、不回显**：API Key 仅从 OS 环境变量或本机 `${PLUGIN_DATA}/bridge.env` 动态读取，绝不写入日志或回显给模型/用户。
2. **敏感文件拦截护栏**：`_is_sensitive_path` 自动阻止 `file_paths` 与 `save_report_path` 读取或覆盖 `.env*`、`bridge.env`、`*.pem`、`*.key`、`id_rsa`、`auths/*` 等常见凭据路径。
3. **本机回环防代理泄露**：对 `127.0.0.1` / `localhost` / `::1` 的请求默认绕过系统 HTTP 代理（`trust_env=False`）。
4. **不触碰宿主私有凭据**：严格禁止提取、反代或绕过 Google Antigravity 宿主鉴权；默认关闭 Codex 探测（`ENABLE_CODEX=0`）。

---

## 如何报告安全漏洞 / Reporting a Vulnerability

如果你发现了敏感文件拦截绕过、命令注入、路径穿越、XSS（额度看板 UI）或密钥泄露隐患：

1. **请勿在公开 Issue 或 PR 中直接披露漏洞细节或贴出真实密钥 / PoC**。
2. 请优先通过 GitHub 仓库的 **Security → Advisories → Report a vulnerability**（Private Vulnerability Reporting）私下提交；若该入口暂未开启，可先开一条不含漏洞细节的 Issue 联系维护者（`@WANG123-A11Y`）约定私下沟通方式。
3. 报告中请尽量包含：受影响版本号、操作系统、复现步骤、潜在影响范围与建议修复思路。

我们会在确认问题后尽快定位、修复并发布安全更新，同时在致谢中标注报告者（如报告者同意）。
