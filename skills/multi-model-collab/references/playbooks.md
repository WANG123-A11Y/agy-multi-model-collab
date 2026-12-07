# Multi-Model Review Playbooks (Load On Demand)

Read only the matching playbook below and paste/adapt its **Context Checklist** + **Review Criteria** into `run_team(..., extra_context=...)`. Never load all playbooks at once when reviewing a single domain.

---

## 1. Math Modeling & Formula Verification (`team="paper"` or `"auto"`)

**Minimum Context to Pack (`extra_context`):**
- 2–3 sentences stating the exact research/competition question and physical/domain assumptions.
- Symbol & unit glossary for variables appearing in the sliced section.
- Target bar (e.g., ShuWei Cup / MCM / journal standards).

**Review Criteria (`extra_context` snippet):**
```text
审查目标：数模与公式推导硬核校验。请重点核查：
1. 符号定义前后是否一致、有无未定义符号或同名异义；
2. 方程量纲（单位）是否齐次、正负号与系数推导是否正确；
3. 边界条件与极端退化情形（如参数趋于 0 或无穷）是否物理/数学自洽；
4. 约束条件是否完备、优化目标与约束是否存在无解/平凡解漏洞；
5. 正文数字、公式结果与表格/图注数值是否一一对应。
```

---

## 2. Pre-Merge / Production Code Audit (`team="code"`, `git_diff=True`)

**Minimum Context to Pack (`extra_context`):**
- Entry-point/caller function signatures if not inside the diff.
- Latest test output, traceback, or runtime environment constraints (e.g., Windows PowerShell / Python 3.12 / asyncio).

**Review Criteria (`extra_context` snippet):**
```text
审查目标：代码上线前缺陷与安全审计。请重点核查：
1. 边界条件、空值/类型异常、静默吞错与错误恢复路径；
2. 并发竞态、异步事件循环阻塞、超时/信号量/资源句柄泄漏；
3. 跨平台坑（Windows 路径/编码/行尾/子进程参数转义）；
4. 安全边界（密钥外泄、路径穿越、注入、权限绕过）；
5. 回归风险：是否破坏既有接口、默认值或调用方契约。
```

---

## 3. Pre-Submission Mock Peer Review — Reviewer #2 Mode (`team="paper"` or `"redteam"`)

**Minimum Context to Pack (`extra_context`):**
- Manuscript title, core claim (1–2 sentences), and target venue/track.
- Slice only one logical section at a time (`paper.tex:start-end`) to keep attention sharp.

**Review Criteria (`extra_context` snippet):**
```text
审查目标：模拟严格审稿人（Reviewer #2）拒稿风险排查。请重点找出：
1. 最可能被拒稿的硬伤（方法论缺陷、证据链断裂、循环论证）；
2. 基线对比是否公平充分、是否缺少关键消融/敏感性/误差分析；
3. 是否存在夸大结论（Overclaiming）或未坦诚讨论的局限性；
4. 学术表达问题：术语不统一、AI 套话、逻辑跳跃、图表叙事脱节。
请只输出可定位、可执行的批评与补救路径。
```

---

## 4. Architecture & Design Decision Debate (`team="core"` or `"redteam"`)

**Minimum Context to Pack (`extra_context`):**
- Concrete options being compared (Option A vs Option B), hard constraints (latency, budget, team size, platform), and what happens if the choice fails.

**Review Criteria (`extra_context` snippet):**
```text
审查目标：技术方案选型正反辩论。请重点分析：
1. 每个方案最隐蔽的失效模式（Failure Modes）与长期维护债；
2. 当前前提假设里哪条最可能被现实推翻；
3. 是否存在复杂度更低、但覆盖 80% 价值的极简替代方案；
4. 给出明确的推荐结论及触发切换备选方案的量化条件。
```

---

## 5. Round-2 Regression Check (`team="fast"`, `git_diff=True`)

Use **only** after fixing P0/P1 findings on core logic/formulas, and stop after Round 2. In your Chairman summary, classify every prior P0/P1 item strictly from current files/test runs as `RESOLVED`, `PARTIAL`, `OPEN`, or `REGRESSED`:

```text
审查目标：仅做改后回归复检（第 2 轮封顶）。
上次修复的 P0/P1 摘要：<在此填入 2-4 条已修复点>
请严格只检查：
1. 上述 P0/P1 问题是否已彻底修复（逐条给出 RESOLVED / PARTIAL / OPEN / REGRESSED 证据）；
2. 本次 diff 是否引入新的 Bug、边界崩溃或接口回归。
禁止发散提出新的风格或锦上添花建议。
```

---

## 6. High-Disagreement Anonymous Cross-Examination (`peer_review=True` or 2-model `multi_model_review`)

Prefer passing `peer_review=True` directly to `run_team` for high-stakes architecture decisions or pre-submission reviews (Stage 2 automatically anonymizes Stage-1 outputs as `Expert A / B / C` and hides provider/model names). If running a manual Round-2 tie-breaker via `multi_model_review`, anonymize both sides first:

```text
两位匿名专家就以下 P0 核心问题产生直接分歧：
- 专家 A 观点：<简述主张与依据>
- 专家 B 观点：<简述反驳与依据>
请结合所附原始代码/文稿片段独立裁决：哪一方成立、具体反例或推导步骤是什么？若双方均有偏差，请给出最小可验证结论。
```
