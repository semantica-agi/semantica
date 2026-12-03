# semantica 全体系测试计划 v2(2026-11-27,切合实际版)

**Goal:** 补齐上轮未测项(本体中心生命周期/决策/导入导出往返/enrich-reason/markdown),修复断点 C,并给出每项「测试数据 + 证据 + 结论」。

**Architecture:** 五批推进;每批证据追加 docs/plans/_cov4_evidence.txt;测试数据 COV 前缀,测后清理并核对基线 46/58。

**Spec:** 后端路由代码契约(已逐文件核对:decisions.py:31 读 node_type="decision";export_import.py:65 add/merge 语义 + .json/.csv;markdown.py:82/{kind}/{id};meta.py:484 term-node 名须 PascalCase)。

## Global Constraints

- 不 commit 不 push(本地演示仓库)。
- 写端点全部 COV 前缀;import 只允许构造小文件(add 语义,可清理)。
- 决策数据:type 恰为小写 "decision" 的节点(decisions.py:45 node_type="decision",大小写敏感)→ 经 import 构造(实例层无法创建:类型校验要求 owl:Class,term-node 强制 PascalCase→owl:Class)。

## 批次

### 批 1:断点 C 修复 + 验证
- 修法:instances.py :225/:234/:279 三处 `{node_id}` → `{node_id:path}`(GET/PATCH/DELETE;POST retract/restore 带后缀路由不受影响 — 方法不同;:198 POST node 精确路由声明在前)。
- 验证:POST instance id=`http://x/cov2`(type=Lot,id 自定义不受限)→ DELETE `/api/instances/node/http%3A%2F%2Fx%2Fcov2` → 200 → 磁盘无痕;回归:普通 id CRUD 全通。
- 佐证:instances.py:279(改后)+ 证据文件。

### 批 2:本体中心全生命周期(14 端点)
| 端点 | 数据构造 | 预期 |
|---|---|---|
| POST /preview | 最小 ttl(2 类 1 关系) | 返回解析预览 |
| POST /create | 同 ttl + uri=http://x/cov-onto | 注册 + 落图 |
| GET /graph?uri=…cov-onto | — | 200 含 2 类 |
| PATCH /{uri}/toggle → 再 toggle | cov-onto | 禁用/启用往返 |
| POST /{uri}/refresh | cov-onto | 200 重扫描 |
| PATCH /draft | cov-onto 草稿 | 200 |
| GET /drafts/{uri} → GET /draft/{id} | — | 草稿往返 |
| POST /propose → GET /proposals → comment → approve → publish | 提案改 cov-onto | 生命周期逐态 |
| POST /versions/compare | cov-onto 两版本(有则测) | 差异或 4xx 记录 |
| DELETE /{uri} | cov-onto | 注册移除 |
| 清理 | — | 图回 46/58 |

### 批 3:决策 + enrich/reason + markdown
- 构造 COV 决策节点:导出当前图 → python 注入 1 个 `{"id":"COV-DEC-1","type":"decision","properties":{category/scenario/reasoning/outcome/confidence}}` → import 回导(add 语义)→ decisions 5 端点逐个测 → 清理 COV-DEC-1。
- POST /api/enrich/reason(现图)。
- markdown:GET /api/markdown/{kind}/{id}(先列 MarkdownResourceRegistry 的 kinds,grep markdown.py/registry 定义)→ PUT 改 → GET 回读 → PUT 恢复原文。

### 批 4:导入导出往返
- POST /api/export(path=临时文件)→ 校验产物结构 → import 该文件(add 幂等,计数不变)→ 证据。

### 批 5:UI 关键路径抽测 + 汇总结论
- 浏览器:约束模具 UI 保存 → SHACL 预览联动;规则 UI 面板;词汇 UI(引用历史证据 + 补拍)。
- 汇总:docs/coverage-verification-report-2026-11-26.md 追加「批 1-5 结果」章节,每条带文件:行号。

## Review Focus

1. import add 语义下重复导入幂等(计数不翻倍)。
2. toggle 禁用后 registry/health 状态一致性。
3. proposal publish 对图的实际写入范围(只动提案目标词条)。
4. 断点 C 修复后普通 id 路由无回归。
5. 全程不动用户数据(AUDIT-NO-REQ 等)。
