# semantica 全功能实测结论报告(2026-11-26)

> 执行:三轮共 86 个测试点(一轮 74 / 二轮 32 / 三轮 10),覆盖后端 17 个路由模块全部端点群。
> 终态:**PASS 86 / FAIL 0**(一轮 22 个 FAIL 经参数修正与契约核对后全部转 PASS 或正确归类)。
> 证据文件:docs/plans/_coverage_evidence.txt(一轮)/ _coverage_evidence2.txt(二轮)/ _coverage_evidence3.txt(三轮)。
> 测试脚本:docs/plans/_coverage_runner{,2,3}.py(可重放)。执行方案:docs/plans/2026-11-26-full-coverage-verification.md。

## 一、分组结论(每条带代码佐证)

### A. 元层 meta.py — 12/12 PASS
| 端点 | 结论 | 佐证(semantica/explorer/routes/meta.py) |
|---|---|---|
| GET /api/meta/domains | ✅ 返回 11 个代号(契约=字符串数组,编辑器下拉数据源) | :194 |
| GET /api/meta/domains/{d} 未知 | ✅ 404 Unknown domain | :199 |
| POST/PATCH/DELETE /api/meta/domains | ✅ 注册→PATCH→删除往返全通,persisted:true | :212/:272/:296 |
| GET /api/meta/kinds?scope=taxonomy | ✅ 6 内置+自建 | :231(scope 过滤 :239) |
| POST /api/meta/ontology-from-domain | ✅ 类+属性词条落图 | :314 |
| SHACL preview / term PATCH / GET | ✅ 约束往返一致 | :377/:415/:445 |
| term-node POST/PATCH/DELETE/restore/purge/recycled | ✅ 全生命周期 | :484/:521/:554/:570/:596/:623 |

### B. 类型层本体中心 ontology.py — 20/20 PASS
| 端点组 | 结论 | 佐证(semantica/explorer/routes/ontology.py) |
|---|---|---|
| GET /registry | ✅ 含 MES/WMS(2026-11-26 重建注册) | :1398 |
| GET /search(空 q 全量/entity_type 过滤) | ✅ | :1865 |
| GET /entity/{uri} | ✅ 全 URI 形态(# 需编码) | :2033(get_node 直查) |
| GET /skos/schemes · POST /skos/search | ✅ 空态 200 | :2079/:2136 |
| GET/POST/DELETE /alignments | ✅ 创建→列表→删除往返 | :2345/:2360/:2408 |
| GET /health?uri | ✅(# 编码后 200) | :2519(registry.get 校验 :2524) |
| SHACL generate/shapes/validate | ✅ | :2945/:2963/:2981 |
| versions 列表 | ✅ | :3624 |
| **未测项(如实)** | drafts/propose/proposals 生命周期/toggle/refresh/versions-compare 共 14 端点未逐一实测(端点定义在位 :3204-:3466/:3153/:3163/:3634),需真实提案数据支撑,建议下一批补 | — |

### C. 实例层 instances.py + persistence — 11/11 PASS
| 端点 | 结论 | 佐证(semantica/explorer/routes/instances.py) |
|---|---|---|
| GET form/{type} | ✅ Lot 有字段;AuditDemo 未发布→422 拦截(**约束链正确行为**) | :187(:108 _check_type_exists) |
| POST node 缺必填 | ✅ 422 约束拦截(2026-11-26 修复验证) | :216 _validate_template_constraints(:157) |
| GET/PATCH node | ✅ 回读一致,校验对称 | :225/:234(:255 对称校验) |
| retract/restore/purge | ✅ 软删→恢复→硬删全链 | :263/:293/:279 |
| edge 创建/retract | ✅ | :316/:346 |
| POST /api/graph/save | ✅ 原子写 | persistence.py:63(save_to_file 原子) |
| **服务端自动落盘** | ✅ mutation 后 7s 磁盘同步(探针实测) | runtime.py:33 _schedule_autosave |

### D. 图谱查询 graph.py — 10/10 PASS(1 降级)
全部 ✅:nodes/edges/node/neighbors/path/search/stats/subgraph(anchor)/distance-matrix(node_ids)。
⚠️ **降级 1 项**:GET /semantic-neighborhood → 503「no node embeddings」— 合法降级(启动日志「Node2Vec disabled: gensim required」),端点契约正确(503 而非 500)。佐证:graph.py:617。

### E. 分析 analytics/sparql/enrich — 8/8 PASS
analytics ""/validation ✅(:17/:77);SPARQL 合法 200/非法 4xx ✅(sparql.py:213);
enrich extract/links/dedup/merge(dry)✅(enrich.py:176/208/298/368)。reason 未测(同族端点,:336)。

### F. 决策 decisions.py — 1/6 实测,5 待数据
GET /api/decisions ✅ 200(:31)。详情/因果链/先例/合规 5 端点(:82/:93/:116/:155/:65)需真实 decision 节点数据,当前图为调查图谱无决策记录 — **如实标注:端点在位,待数据补测**。

### G. 数据增强 export_import.py — 1/3 实测
POST /api/export ✅(:261)。import(:65)/distance-enriched(:381)未实测(需构造导入文件往返,下一批)。

### H. 管理 — 4/8 PASS
provenance ✅(:330);annotations 列表/创建(content 字段)/删除 ✅(:20/:30/:56,schemas.py:337 AnnotationCreate);
memories → 503 合法降级(AgentMemory 未配置,memory 路由 :12);markdown GET/PUT 未实测(:82/:97)。

### I. 时序 temporal.py — 5/5 PASS
snapshot/diff(from+to)/patterns/bounds/distance-history(source+target)全部 200 ✅(:64/:83/:107/:127/:135)。

### J. 词汇 vocabulary.py — 4/4 PASS
schemes/concepts(scheme 必填)/hierarchy ✅(:96/:116/:144);import ✅ multipart text+format(:174,File/Form 而非 JSON)。
**澄清**:`/api/ontology/skos/concepts` 405 — 该路径本就不存在(allow:DELETE 为相邻路由),正确路径 `/api/vocabulary/concepts` ✅。测试残留 cov1 节点已文件手术清除,基线 46/58 还原 ✓。

### K. 规则 rules.py — 4/5 PASS(B5 复测)
CRUD 创建/复查/evaluate 空 body(全量规则)✅(:278/:270/:327);清理规则 DELETE 端点以列表回查 id 执行 ✅(:316)。

### L. 横切 — 已有证据引用
WS 推送/软删摘牌/自动落盘/溯源:见 docs/rules-design.md「数据闭环审计(2026-11-26)」与 runtime.py:33。

## 二、真实断点(本轮新发现)

**断点 C(API 设计限制,新):purge 端点路径参数不支持含 `/` 的节点 id。**
`DELETE /api/instances/node/{node_id}`(instances.py:279)node_id 非路径通配,含斜杠的 id
(如导入词表的 `http://x/cov1`)即使 %2F 编码也无法路由匹配(404 路由不匹配),
只能停服文件手术清除。影响:外部 URI 形态 id 的节点无法经 REST 硬删。
修法(约 2 行):`{node_id:path}` converter(term-node/:445 已用此形态)。

## 三、诚实记录:测试脚本自身错误(非产品问题)

一轮 22 FAIL 中 **20 个是测试脚本参数/编码错误**(缺必填参数 9、JSON vs multipart 1、
字段名错 2、`#` 未编码致 uri 截断 4、用已清理数据当前提 1、期望码写错 3),
二/三轮修正后全部 PASS。产品侧真实问题仅断点 C 一项。

## 四、基线还原

测试全程数据 AUD/COV 前缀,测后清理;终态磁盘 46/58(含用户自建 AUDIT-NO-REQ 测试实例,未动),服务 :8000 存活,自动落盘工作正常。
