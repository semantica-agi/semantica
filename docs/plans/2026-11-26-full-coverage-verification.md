# semantica 全功能实测方案 v1(2026-11-26)

**Goal:** 对三层改造后的 semantica 系统做全功能实测,覆盖后端 17 个路由模块全部 ~130 个端点与前端 9 个导航区,每个测试点留下「请求 → 响应码 → 关键断言」证据,最终输出逐条结论(通过/失败/断点)。

**Architecture:** API 类测试用 curl/python 批量脚本直接打后端 :8000(分组执行,证据追加写入 docs/_coverage_evidence.txt);UI 类抽测关键交互路径用浏览器(实例层画布/约束表单/规则面板等,此前已有实测证据的引用旧证据)。测试数据全部使用 `AUD`/`COV` 前缀隔离,测后清理并验证基线还原。

**Tech Stack:** curl + python(json 断言)+ Chrome DevTools(取证)。

**Spec:** docs/migration-mapping-v4.html(v4.2)功能清单 + 后端路由代码(semantica/explorer/routes/*.py,端点清单以此为准)。

## Global Constraints

- 测试数据前缀 `AUD`/`COV`,测后全部 purge,基线 44 节点/57 边还原验证。
- 每端点证据 = HTTP 状态码 + 响应 JSON 关键字段;非 2xx 必须附 detail。
- 只读端点(GET)零副作用可直接调;写端点用 AUD 前缀数据并清理。
- 服务端 :8000(SEMANTICA_ALLOW_ANONYMOUS),基线图 mes_investigation_graph.json。

## Review Focus

1. 只读端点对软删墓碑的过滤是否一致(Lot AUDIT-NO-REQ retract 后各查询端点口径)。
2. 写端点约束校验对称性(create vs patch)。
3. 空参数/非法参数的 4xx 行为(不 500)。
4. meta domains CRUD 往返后 sidecar 持久化标记 persisted:true。
5. 时序/词汇/决策等原生模块在空数据下的空态返回(不 500)。

---

### A. 元层 meta.py(16 端点)

| 端点 | 测试 |
|---|---|
| GET /api/meta/domains | 200,列表含 6 内置种类 |
| GET /api/meta/domains/{d} | 200 auditdemo 场景;404 未知 |
| POST /api/meta/domains | 注册 AUDtemp → persisted:true → 清理 delete |
| GET /api/meta/kinds?scope=taxonomy | 含 6 内置;自建种类(若有)一并返回 |
| PATCH /api/meta/domains/{d} | 改 display 后 GET 回读一致 |
| DELETE /api/meta/domains/{d} | 删除后 GET 404 |
| POST /api/meta/ontology-from-domain | 发布 auditdemo → 类+属性词条落图 |
| GET /api/ontology/term/{uri}/shacl-preview | 对已配约束词条返回 SHACL turtle |
| PATCH /api/ontology/term/{uri} | 约束 PATCH 生效(required) |
| GET /api/ontology/term/{uri} | 回读 constraints 一致 |
| POST /api/ontology/term-node | 创建测试词条 → GET 回读 → 清理 |
| PATCH /api/ontology/term-node/{n} | 改 label → 回读 |
| DELETE /api/ontology/term-node/{n} | 删除 → GET 404 |
| GET /api/ontology/terms/recycled | retract 后列表含墓碑;restore/purge 后清 |
| POST .../restore | 恢复 → 词条复活 |
| DELETE .../purge | 硬删 → 磁盘无痕 |

### B. 类型层本体中心 ontology.py(~40 端点)

| 端点组 | 测试 |
|---|---|
| GET /registry | 200 列表含 MES/WMS 本体 |
| POST /preview · /load · /create | 用最小 ttl 走一遍(preview/load/create) |
| GET /search(空 q + 关键词)| 200;空 q 全量(entity_type=property 过滤) |
| GET /graph | 200 返回本体图结构 |
| GET /entity/{uri} | 200 AuditDemo 词条;404 未知 |
| GET /skos/schemes · /concepts · /hierarchy · POST /skos/search | 空态 200 空列表(未导入词表)|
| GET/POST/DELETE /alignments · POST /suggest-alignments | 空态 200 [];创建一条 → 列表含 → DELETE → 清 |
| GET /health | 200 返回健康度 dimensions |
| POST /shacl/generate · GET /shacl/shapes · POST /shacl/validate | generate 出 shapes;validate 走一遍 |
| DELETE /{uri} · PATCH /{uri}/toggle · POST /{uri}/refresh | toggle 禁用/启用往返;refresh 对已知本体 |
| PATCH /draft · GET /drafts · GET /draft/{id} | draft 保存/列表/读取往返 |
| POST /propose · GET /proposals · approve/reject/publish/comment | 用测试提案走提案生命周期(propose→approve→publish)|
| GET /versions · POST /versions/compare | 版本列表 + compare 两个版本 |

### C. 实例层 instances.py(9 端点)+ persistence(1)

| 端点 | 测试 |
|---|---|
| GET /api/instances/form/{type} | Lot 有字段;AuditDemo 有负责人 required |
| POST /api/instances/node | 缺必填 422;带必填 200 |
| GET node / PATCH node | 创建后详情回读;PATCH 改属性 + 校验对称 |
| retract / restore / purge | retract→回收站可见;restore 复活;purge 硬删 |
| POST edge / edge retract | 建边→retract→purge 路径 |
| POST /api/graph/save | 原子写返回 node/edge 计数;mtime 更新 |

### D. 图谱查询 graph.py(13 端点)

| 端点 | 测试 |
|---|---|
| GET /nodes · /edges · /node · /node/{id} · neighbors | 200 基线数据抽样 |
| GET /path · /node/{id}/path | L001→OP01 路径非空 |
| POST /search(关键词/id)| 200 命中 |
| POST /distance-matrix | 200 矩阵 |
| GET /semantic-neighborhood ×2 | 200 |
| GET /stats · /subgraph | 200 基线计数;subgraph 以 L001 为心 |

### E. 分析 analytics+sparql+enrich(8)

| 端点 | 测试 |
|---|---|
| GET analytics "" · /validation | 200 |
| POST sparql "" | 合法 SELECT 200;非法查询 4xx |
| POST enrich/extract · links · dedup · merge · reason | 各 200(现图数据) |

### F. 决策 decisions.py(6)

GET 全部列表端点 200;详情类端点用列表首项 id 回查;无数据项验证空态 200。

### G. 数据增强 export_import.py(3)

POST /api/export(200 产物)/ export/distance-enriched(200)/ import(导出产物回导)。

### H. 管理 provenance+annotations+markdown+memories(8)

GET provenance?node_id=L001 200;annotations 列表/创建/删除往返;markdown GET/PUT 往返;memories GET 200。

### I. 时序 temporal.py(5)

snapshot/diff/patterns/bounds/distance-history 各 200(现图时间窗)。

### J. 词汇 vocabulary.py(4)

schemes/concepts/hierarchy 空态 200;import 用最小 ttl 导入 → schemes 含 → 清理(或保留为用户资产,先导入后如实报告)。

### K. 规则 rules.py(5)— 已实测(B5),本轮复测 CRUD 往返 + evaluate。

### L. 横切:WS 推送、自动落盘、溯源全覆盖(引用 2026-11-26 审计证据)。

---

## 不测(明示)

- `POST /api/enrich/*` 的模型质量(只测端点可用性与结构,不评 NLP 效果);
- 外部词表内容的语义正确性(导入文件为最小合成 ttl);
- 决策端点的决策业务质量(空数据场景只验空态)。
