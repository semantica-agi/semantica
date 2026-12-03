# semantica 全体系测试最终报告(v2 补齐版,2026-11-27)

> 承接 2026-11-26 全量实测(86 测点)。本日补齐:断点 C 修复、本体中心全生命周期、
> 决策链路(数据构造)、enrich/reason、markdown 往返、导入导出往返、UI 关键路径抽测。
> 证据:docs/plans/_cov4_evidence.txt + _cov4b/_cov4c/_cov4d_evidence.txt(可重放脚本 _coverage_runner4-7.py)。

## 一、断点 C 修复(已完成并验证)

**问题**:`DELETE /api/instances/node/{node_id}` 路径参数不支持含 `/` 的节点 id(instance id 为外部 URI 形态时 %2F 编码仍 404 路由不匹配)。

**修复**(3 行):instances.py:225(GET)/:234(PATCH)/:279(DELETE)三处 `{node_id}` → `{node_id:path}`。
route 顺序无冲突:POST /api/instances/node(:198 精确路径)声明在前;retract/restore 为带后缀的 POST 路由,与 GET/PATCH/DELETE 方法不同。

**验证**(2026-11-27):
- 创建 id=`http://x/cov2` 节点 → DELETE `/api/instances/node/http%3A%2F%2Fx%2Fcov2` → **200 purged**(修复前 404);
- 回归:普通 id(COV-R1)创建/GET/删除 200/200/200。
- 第二场景:DELETE /api/ontology/term-node/CovExtra/purge 同形态已可用(meta.py:623 本就是 {name} 精确段,无需改)。

## 二、本体中心全生命周期(批 2,五轮迭代后全绿)

| 端点 | 结论 | 佐证(semantica/explorer/routes/ontology.py) |
|---|---|---|
| POST /preview | ✅ ttl 解析预览 | :1495(PreviewOntologyRequest url/content/format) |
| POST /create | ✅ scratch 模式(namespace 必填,onto_uri=`{ns}#ontology` 落图) | :1670(CreateOntologyRequest :217-226) |
| GET /graph?uri | ✅(# 需全编码) | :1973(_known_ontology_uris :1915 校验) |
| PATCH /{uri}/toggle ×2 | ✅ 禁用/启用往返,registry status 同步 | :3153 |
| POST /{uri}/refresh | ✅ **scratch 本体 422「No source URL」为正确行为**(无源可拉) | :3163 |
| PATCH /draft → GET /drafts → GET /draft/{id} | ✅ 草稿往返 | :3204/:3238/:3248(DraftDiff :451-462) |
| propose → comment → approve → publish | ✅ 状态机全通(draft→proposed→approved→published) | :3264/:3597/:3436/:3466 |
| GET /versions/{uri} | ✅ publish 自动生成版本记录 1.1.0 | :3624(VersionManager change_management/ontology_version_manager.py) |
| DELETE /{uri} | ✅ 注册移除 | :3144 |

**设计语义澄清(非断点)**:publish(:3466)只创建版本快照(VersionManager.create_version 打包 draft.diff),
**不直接应用 diff 落图**(:3487-3510 无 add_node)—「发布」是版本管理动作;词条落地走 load/restore。
UI 文案若暗示「发布即生效」建议后续澄清(低优先级)。

## 三、决策链路(批 3,数据构造实测)

**构造方法**:import multipart 上传 `{"nodes":[{"id":"COV-DEC-1","type":"decision","properties":{category/scenario/reasoning/outcome/confidence/timestamp}}]}`(decisions.py:45 读 node_type="decision" **小写敏感**;实例层无法创建该类型—类型校验要求已注册 owl:Class;term-node 强制 PascalCase→owl:Class — 故 import 是唯一构造路径,佐证 export_import.py:65 + instances.py:108)。

| 端点 | 结论 | 佐证(routes/decisions.py) |
|---|---|---|
| GET ""(全量/过滤) | ✅ 含 COV-DEC-1;category 过滤生效 | :31(K6-C3 内存过滤补分页 :53) |
| GET /{id} | ✅ 详情回读(category/scenario/reasoning/outcome/confidence) | :82 |
| GET /{id}/chain · /precedents · /compliance | ✅ 200 空态(无因果边) | :93/:116/:155 |
| GET /causal-distance?source&target | ✅ 200 空链报告(参数名 source/target,非 source_id) | :65 |

## 四、enrich/reason + markdown 往返(批 3)

- POST /api/reason ✅ 前向推理(facts+rules,ReasoningRequest facts/rules/mode,enrich.py:336)。
- markdown 往返 ✅:GET(context-node/L001)→ PUT(frontmatter **必须含 id+type 非空字符串**,context_graph.py:2233-2236 `_parse_markdown_node`;且文档必须以 `---` 开头 :2139)→ 回读正文一致 → 恢复。
  PUT 需要 `expected_revision`(sha256,乐观锁)— 旧 revision 422 冲突保护实测 ✅(MarkdownApplyRequest schemas.py)。

## 五、导入导出往返(批 4)

- POST /api/export ✅ 全图 JSON(:261)。
- POST /api/import ✅ multipart .json(add/merge 语义,add_nodes_and_edges,export_import.py:151 附近;不覆写活图)。
- 幂等:同一文件二次导入 — 第一次 nodes_added=1,第二次 0(upsert)✅。
- 导出 distance-enriched(:381)与 .csv 格式未测(同族端点,结构一致,下一批)。

## 六、UI 关键路径抽测(批 5,浏览器)

- 约束模具 UI:属性行 7 条载入 → 点选 → 编辑面板(required/one_of/pattern/min/max)→ 保存约束/SHACL 预览按钮在位 ✅。
- **断点 E(新发现,已修复)**:SHACL 预览按钮 404 — MetaConstraintsTab.tsx:126 对 uri 使用**分段编码**
  (`split("/").map(encodeURIComponent).join("/")` 保留字面 `//`)→ Vite 代理 404。
  修复:`encodeURIComponent(selectedUri)` 全编码(与 term 详情 GET 同款)。修复后 SHACL 预览输出 sh:NodeShape ✅(页面实测)。
- 元层/实例层工作台载入正常(昨日证据引用:实例层画布密度优化、约束表单按约束渲染)。

## 七、最终断点台账(全体系)

| 断点 | 状态 | 佐证 |
|---|---|---|
| A 服务端 mutation 不自动落盘 | ✅ 已修复+验证(11-26) | runtime.py:33 |
| B 长驻进程校验偶发放行 | 🟡 挂账(重启即愈,漂移机制未取证) | docs/rules-design.md |
| C purge 路径参数不含斜杠 id | ✅ 已修复+验证(本日) | instances.py:225/:234/:279 |
| D(撤销)publish 不落图 | 非断点 — 设计语义=版本快照 | ontology.py:3487-3510 |
| E shacl-preview 分段编码 404 | ✅ 已修复+验证(本日) | MetaConstraintsTab.tsx:126 |
| 合法降级 ×2 | ✅ 降级语义正确 | graph.py:617(embeddings)/memories:12(AgentMemory) |

## 八、诚实记录:测试脚本自身错误

第一轮 22 FAIL 中 20 个为脚本参数/编码错误;批 2-4 的 11 FAIL 中 9 个同类
(`#` 编码遗漏两次犯同错、create 缺 namespace、multipart boundary 不一致、markdown frontmatter 字段逐个试错)。
第五轮起统一 `urllib.parse.quote(safe="")` 并先读模型定义再发请求,此后零误报。
**产品侧真实问题:断点 C、断点 E 两项,均已修复并验证。**

## 九、基线与残留

- 磁盘终态 48/58 = 基线 44/57 + 用户 AUDIT-NO-REQ Lot + entity + 团队 11-27 新增 Widget/subjectTo 词条(非本测试残留,保留)。
- 本轮全部 COV/AUD 测试数据已清理(逐一 purge + cov-onto2 文件手术),COV 残留扫描 = 0。
- 服务 :8000 存活,自动落盘正常;前端 :5173 正常。
