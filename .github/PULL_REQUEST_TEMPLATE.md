## 改动摘要 / Summary

<!-- 请简明说明本次 PR 解决了什么问题或新增了什么能力。关联 Issue 请写 Closes #123 -->

## 改动类型 / Type of Change

- [ ] Bug 修复 (`fix`)
- [ ] 新功能 / 新模型后端 (`feat`)
- [ ] Skill 协议或 `references/playbooks.md` 剧本优化 (`docs` / `feat`)
- [ ] 额度看板前端 UI (`ui/app.ts` + 重新构建 `scripts/quota_app.html`)
- [ ] 测试、文档或 CI 维护 (`test` / `docs` / `chore`)

## 验证方式 / Verification

<!-- 描述你如何验证了本次改动（单元测试、MCP 握手、真实接口回归等） -->

- [ ] `python -m py_compile scripts/server.py tests/test_server.py` 通过
- [ ] `python -m unittest discover -s tests -v` 全部通过（如新增逻辑已补充离线 Mock 单元测试）
- [ ] 所有 JSON 清单（`plugin.json` / `mcp_config.json` / `ui/package.json` / `scripts/teams.example.json`）校验合法
- [ ] 如修改了 `ui/`，已重新运行 `npm run build` 更新 `scripts/quota_app.html`（未提交 `node_modules`）

## 安全与合规自检 / Security & Compliance Checklist

- [ ] 确认本次提交**不包含**任何真实 API Key、Token、Cookie、`bridge.env`、`usage_log.jsonl` 或本机隐私路径
- [ ] 未削弱 `_is_sensitive_path` 敏感文件拦截护栏，未触碰或反代 Antigravity 宿主私有凭据
- [ ] 未内嵌或重新分发 `dsh-our-free-model` / `workbuddy2api-panel` 等上游项目源码或二进制文件
- [ ] 已阅读并遵守 [CONTRIBUTING.md](../CONTRIBUTING.md) 与 [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md)
