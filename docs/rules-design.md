# B5 设计小抄:规则仓库 + 动作注册表(P4)

> 状态:**已拍板(2026-11-25)**。三个决策点结果见文末;按「分析→推理旁」挂载,确认后动工,预计规模 L。

## 目标(v3 计划原文)

规则仓库(Rule 持久化 CRUD)+ 动作注册表(IF..THEN 解析 + Assert/Retract/EmitEvent)。
**边界铁律:阈值进数据,判定归 reasoning 引擎——仓库只负责存和触发评估入口,不重写推理。**

## 前置事实:改版前 semantica 如何处理规则(B5 的原生先例,2026-11-25 实证)

- **规则无持久化**:`Reasoner.rules` 是内存 list(reasoner.py:380),`/api/reason` 每次调用 `Reasoner()` 新建空推理器,规则由**请求体当场传入**(enrich.py:344-345),推理完即弃——无 save/load/表/文件。规则字符串由 `add_rule → _parse_rule_definition` 解析成 `Rule{rule_id,name,conditions,conclusion,type,confidence,priority,actions,metadata}`(reasoner.py:325)
- **动作只有一个**:`apply_to_graph` 开关——推理出的新事实经 `_apply_inferred_edges` 写回图(enrich.py:354-356),返回 added_edges/mutated。回写走图变更原语 → 自动触发 mutation 桥(WS/搜索同步)。**原生没有** retract / emit_event / 建节点语义(回写只加边)
- **UI 位置**:「分析」工作台 → 推理视图(ReasoningWorkspace → POST /api/reason),与 SPARQL 并排
- **勘证(2026-11-25 逐行核实)**:上条「原生没有 retract/emit_event/建节点语义」仅对**路由层**成立——引擎层四个动作类全部原生存在:AssertAction(reasoner.py:249)/ RetractAction(:269)/ CallAction(:289)/ EmitEventAction(:306),事件槽 `on_event`(:394),且 `forward_chain` 对每个 distinct activation 精确触发一次 actions(:591-597)。B5 动作注册表只需**接线**,无需自造语义。另:推理的 facts 也来自请求体手贴——推理链路目前完全不读图。
- **对决策的映射**:D1→项目对「内存态 admin 数据落盘」的既立惯例是 sidecar JSON(P0 本体、P3 域模板两次先例),SQLite 仅用于不可变快照/事件(provenance、versions)——规则是可编辑工作数据,sidecar 与惯例一致;D2→原生信息架构指向「分析→规则」视图;D3→assert 即原生 apply_to_graph 的规则化包装(首版限建边最贴原生),retract/emit_event 为全新

## 数据模型(首版)

```json
{
  "id": "rule_<uuid8>",
  "name": "Lot 超时告警",
  "kind": "rule",                       // 元层 kinds 的 key,复用种子分类
  "when": { "entity_type": "Lot", "field": "qtime_remaining", "op": "lt", "value": 30 },
  "then": [
    { "action": "assert",  "target": { "type": "Alert", "content": "{name} 剩余{field}仅{value}" } },
    { "action": "emit_event", "event": "qtime.breach", "payload": { "lot": "{entity_id}" } }
  ],
  "enabled": true,
  "created_at": "…", "updated_at": "…"
}
```

- 解析器只支持单条件 6 运算符:eq / ne / gt / lt / in / exists。
  多条件组合(and/or)是推理引擎的事,首版不做(ponytail: 单条件,组合需求出现再加)。
- 模板占位 `{entity_id} {name} {field} {value}` 简单 str.format,无表达式语言。

## 存储:sidecar JSON(推荐)

- `semantica-rules.json`,放图文件旁——与 ontology/domains sidecar 同一模式
- 原子写(tmp+rename+fsync)复用 persistence.py 的 `_atomic_write_json`(已有,导入即用)
- 启动加载 + 每次写盘,同 domains 模式;`.gitignore` 加一行
- **放弃 SQLite**:规则量级是「几十条」,SQLite 是给千条以上准备的,JSON 人工可读可改

## REST(新文件 `routes/rules.py`,零接触类型层)

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | /api/rules | 清单(可 ?enabled=true)|
| POST | /api/rules | 新建(校验 op 合法、action 在注册表内)|
| PATCH | /api/rules/{id} | 改 when/then/enabled |
| DELETE | /api/rules/{id} | 删(hard,规则不是图数据,不走 retract)|
| POST | /api/rules/{id}/evaluate | 对当前图跑一次,返回命中数与动作结果 |

## 动作注册表(3 个内置,dict 即注册表)

| action | 语义 | 实现 |
|---|---|---|
| assert | 回写 KG:建节点/边 | session.add_node/add_edges(自动溯源+WS 广播,复用 P1 链路)|
| retract | 撤边 | session.graph.retract_edge |
| emit_event | WS 事件透出 | ws_manager.broadcast("rule_event", …)|

新动作 = 在 dict 里加一个 handler,无框架。

## 前端(新文件,零接触类型层)

- **D2 修正(原生先例)**:改版前推理 UI 在**「分析」工作台的推理视图**(ReasoningWorkspace,POST /api/reason),规则是推理的输入——按原生信息架构,规则仓库应放**「分析」内推理旁新增「规则」视图**,而非独立入口。复用 demo-skin 令牌,不引新依赖
- 三块:规则清单(启用开关 + 删除)+ 新建/编辑弹窗(when 行 = 类型下拉+字段+op+值;then 行 = 动作下拉+模板)+ evaluate 按钮(显示命中/动作结果)

## 溯源与治理

- 规则 CRUD 每次写 `track_entity`(默认口径直写+溯源;**挂账:待 B2-2.2 拍板后对齐**)
- evaluate 产生的 assert 回写天然走 P1 溯源链路(已在 session 层)

## 验收(目标驱动)

1. `scripts/test_b5_rules.py`:CRUD 往返 → 重启还原(sidecar)→ evaluate 命中 → assert 回写图节点且 provenance 有记录 → 全过
2. 回归:现有 9 冒烟 + B1 回归不破
3. UI:建一条规则 → evaluate → 画布 WS 实时出现回写节点

## 不做(YAGNI 明细)

规则版本历史 / 规则间依赖 / 定时调度器 / 拖拽编排 UI / 表达式语言 / 多条件组合

## 三个决策点(2026-11-25 拍板结果)

1. **存储**:sidecar JSON ✅ — 与 P0 本体/P3 域模板 sidecar 惯例一致;规则量级几十条,SQLite 不做。
2. **前端挂载**:「分析」工作台·推理视图旁新增「规则」视图 ✅ — 按原生先例(ReasoningWorkspace 信息架构)与正文 D2 修正执行;决策点原文的「更多工具独立入口(推荐)」为旧稿残留,与正文矛盾,以正文为准。
3. **首版动作**:assert / retract / emit_event 三个 ✅ — 勘证后三者引擎层均有原生 Action 类,纯接线。

---

# v2 打通设计(2026-11-25 补充):规则业务闭环的衔接方案

> 背景:拍板后复盘发现 B5 初稿只设计了「仓库本身」,没有回答它与原 semantica 推理工作流、
> 实例层阈值数据、元层模板之间的衔接。老用户(原系统推理视图用户)的既有习惯若被断开,
> 上线即遭质疑。本节为衔接与闭环设计,实施前定稿。

## 存量资产盘点(全部实证,file:line)

| 资产 | 现状 | 位置 |
|---|---|---|
| Reasoner 推理引擎 | IF..THEN 字符串 → Rule(conditions=AND 拆分,谓词模式匹配 unification),forward_chain 前向链 | reasoner.py:748(_parse)/:772(_match)/:579(forward_chain) |
| 原生动作类 | Assert / Retract / Call / EmitEvent 四类 + 事件槽 on_event + 精确一次触发 | reasoner.py:249/269/289/306/394 |
| /api/reason 路由 | facts 与 rules **均来自请求体手贴**,apply_to_graph 只回写边(经 _apply_inferred_edges) | enrich.py:336-365 |
| 推理视图 UI | 两个 textarea(facts/rules)+ 回写开关;样例是生物领域 demo 数据 | ReasoningWorkspace.tsx:118/130 |
| 阈值规则数据 | QTimeRule 实例节点(工序/阈值min/产品码),SUBJECT_TO×11 挂 Lot/Operation——「阈值进数据」已落地 | mes_investigation_graph.json,QT-OP01-P23 等 3 条 |
| 元层 rule 种类 | 字段模板:作用域(下拉)/指标/运算符(>/</≥/≤/=)/阈值 | MetaLayerWorkspace,种子 _DEMO_KIND_SEEDS |

## 断点清单(老用户视角,不解决即投诉源)

- **BP1 规则不持久**:推理规则每次进页面手贴,关页即失——最大日常痛点,B5 仓库直接解。
- **BP2 推理不读图**:facts 也要手贴。迁移后图就是数据源(L001/QTimeRule/过站记录都在图里),
  老用户做一次调查推理却要把图数据手工抄成 facts 文本——比 BP1 更伤,必须由系统桥接。
- **BP3 双语言双引擎风险**:B5 初稿拟建 when{entity_type,field,op,value} 单条件 JSON 模型,
  与原生 IF..THEN 是两套语言。仓库只收新模型 → 老规则无处安放;仓库规则 → 引擎不认。
  双轨并存即用户投诉核心,必须单一语言。
- **BP4 命中无痕**:现路由回写只加边、无事件,推理结果查不到 provenance,推送不到画布。
- **BP5 阈值教义落空**:「阈值进数据,判定归引擎」——QTimeRule 数据已在图里,但没有任何
  引擎消费它;教义缺一座桥。

## 闭环设计:一条规则的生命周期

```
元层 定义 rule 种类+模板(已有)
  → 类型层 rule 词条(已有按钮,词条数 0 是合法态)
  → 实例层 阈值落数据(QTimeRule 节点,SUBJECT_TO 关联——已有)
  → [新增·规则仓库] IF..THEN 规则持久化(sidecar JSON,CRUD)
  → [新增·evaluate 入口] 图→facts 导出器 + 注入启用规则 → 原生 Reasoner 判定
  → [接线·动作注册表] assert→session 回写(P1 溯源+WS 广播)
                       retract→graph.retract_edge(时间 retract,与实例层同语义)
                       emit_event→WS rule_event
  → 回到实例层:画布实时出现回写节点/关系,详情面板可查,溯源(provenance)有记录
```

关键点:**引擎只有一个(Reasoner),语言只有一种(IF..THEN),仓库只是「持久化 + 触发入口」**——
这条边界就是 B5 初稿铁律的落实,也是 BP3 的根除方案。

## 设计决策

- **D1 仓库语言 = 原生 IF..THEN 字符串**(单一语言)。B5 初稿的 when/then 单条件 JSON 模型
  **不做**:它是与 Reasoner 平行的新语言,制造 BP3。若日后调查场景确需表单式录入,
  以「UI 语法糖」实现(表单 → 生成 IF..THEN 字符串再入库),仓库 schema 不变。
- **D2 新增 facts 导出器(图→谓词事实,纯函数)**——B5 初稿没有、而闭环必需的一块:
  节点 → `is_type(L001, Lot)`;边 → `went_through(L001, OP01)`、`subject_to(L001, QT-OP01-P23)`;
  属性 → `has_prop(QT-OP01-P23, 阈值min, 240)`。导出即把实例层(含阈值数据)接进推理世界,
  BP2 与 BP5 同时闭环:老用户可直接写
  `IF subject_to(?lot, ?rule) AND has_prop(?rule, 阈值min, ?t) THEN ...`。
  数值比较(<30 这类)首版不做——Reasoner 是谓词引擎,不做比较,不越界重写(挂账见下)。
- **D3 动作注册表 = 原生 Action 类接线,零自造**:assert→session.add_node/add_edges
  (自动溯源+WS,复用 P1 链路);retract→graph.retract_edge;emit_event→ws_manager
  broadcast("rule_event")。CallAction 首版不暴露(需函数注册表,无消费场景)。
- **D4 老工作流零破坏**:推理视图两个 textarea 原样保留(含生物 demo 样例),只加两个小入口:
  「载入仓库规则」(启用规则按行填入 rules textarea——格式同原生,零学习成本)、
  「把当前规则存入仓库」。老用户肌肉记忆 100% 保留,白得持久化。
- **D5 元层模板与仓库的关系(v1 明确解耦)**:rule 种类模板描述的是**阈值数据录入**
  (实例层 QTimeRule 用),仓库规则是**推理逻辑**,二者对象不同,不做 schema 合一。
  仓库新建规则 = 名称 + IF..THEN 文本 + 启用开关,不再发明第二套表单字段。
  (若日后要表单化,见 D1 语法糖路径,表单字段从元层模板读,保持元层为模板权威。)

## 验收(目标驱动,全部可验证)

1. 回归:推理视图原工作流不破——生物 demo facts+IF..THEN 手贴 → 推断/回写行为与现状一致。
2. 闭环一条:不手贴任何东西——仓库建规则 `IF subject_to(?lot, ?r) AND has_prop(?r, 阈值min, ?t)
   THEN ...` → evaluate → 命中 QTimeRule 数据 → assert 回写节点**实时出现**在实例层画布(WS)
   → provenance 查得到该条记录。
3. 持久化:重启后端 → 仓库规则还原(sidecar)→ evaluate 结果一致。
4. `scripts/test_b5_rules.py` 覆盖上述 + CRUD 往返 + 非法 IF..THEN 入库被拒
   (校验 = add_rule 后不落入 fallback 无条件分支)。

## v1 明确不做(挂账,防 scope 膨胀)

数值阈值比较评估器(需独立「阈值检查」入口,不混入谓词引擎)/ 元层模板驱动的规则表单语法糖 /
定时评估调度 / 规则版本历史 / CallAction 暴露 / 多条件嵌套(AND 已支持,OR/嵌套不做)。

---

# v2.1 前后端完整数据链路设计(2026-11-25 补充)

> 覆盖:UI 录入 → API → sidecar → 引擎 → 动作落图 → 溯源 → WS → 前端呈现,每个环节给出
> 载体、契约与错误路径。实施以本节为蓝本。

## 端到端时序(一条规则的完整生命周期,标注载体)

```
【录入】
 1. 规则视图新建弹窗(name + definition 文本)
      → POST /api/rules  {name, definition, actions?}      [HTTP/JSON]
 2. 校验:Reasoner().add_rule(definition) → conditions 非空?   [内存]
      否 → 422 {"detail":"IF..THEN 语法非法: <原始解析结果>"}   (不入库不落盘)
      是 → rule_<uuid8> 追加进仓库
 3. _atomic_write_json("semantica-rules.json", 仓库)          [磁盘,复用 persistence.py:49]
【评估】
 4. 「评估」按钮 → POST /api/rules/evaluate {ids?: [...]}      [HTTP/JSON;缺省=全部 enabled]
 5. facts 导出器 _graph_to_facts(session):内存图 → 谓词串列表   [内存,纯函数]
      节点: is_type(L001, Lot) / has_prop(QT-OP01-P23, 阈值min, 240)
      边:   subject_to(L001, QT-OP01-P23)(edge_type 小写)
 6. r = Reasoner(); r.add_fact(*facts); 规则注入:
      definition → add_rule;actions[] → CallAction 闭包(见动作注册表)  [内存]
 7. forward_chain:谓词 unification,每条 distinct activation 触发一次  [内存,reasoner.py:579]
 8. 动作闭包执行:落图走 session 原语(自动溯源+自动 graph_mutation 广播)
      + 事件写入 outbox                                        [内存图变更]
 9. outbox flush → ws.broadcast("rule_event", {...}) × n       [WS,ws.py:90]
      assert 落图同时触发既有 graph_mutation 广播(mutation 桥)   [WS]
【呈现】
10. 实例层画布:既有 WebSocket /ws/graph-updates 监听 graph_mutation
      → 重拉数据 → 回写节点实时出现(InstanceWorkspace.tsx:178-182) [WS→UI]
11. 规则视图触发日志区:同一 socket,按 event === "rule_event" 过滤   [WS→UI]
12. 详情面板/provenance:回写记录带 P1 溯源,可查来源规则与时间      [HTTP]
【持久化】
13. assert 改动 → 实例层 dirty → 8s 自动保存 → /api/graph/save → 图文件 [磁盘]
    仓库规则本身在步骤 3 已落盘;重启:后端启动时读 sidecar 还原仓库    [磁盘]
```

## 后端设计(新文件 `routes/rules.py`)

**存储 schema**(`semantica-rules.json`,与图文件同目录;损坏 → 启动 warning + 空仓库,与 domains sidecar 同模式):

```json
{"rules": [{
  "id": "rule_a1b2c3d4",
  "name": "QTime 阈值批次告警",
  "definition": "IF subject_to(?lot, ?r) AND has_prop(?r, 阈值min, ?t) THEN breach(?lot, ?r)",
  "actions": [{"type": "emit_event", "event": "qtime.breach"},
              {"type": "assert", "fact": "breach({lot}, {r})"}],
  "enabled": true,
  "created_at": "...", "updated_at": "...", "updated_by": "admin-ui"
}]}
```

`definition` 是唯一判定语言(D1);`actions` 是**执行策略**(非判定),可缺省 — 缺省时仅 conclusion
走原生回写路径。`?var` 占位符与 `{var}` 模板均用 Reasoner 原生 substitution。

**REST 契约**:

| 方法 | 路径 | 请求 | 响应/错误 |
|---|---|---|---|
| GET | /api/rules?enabled=true | — | `{"rules":[...]}` |
| POST | /api/rules | `{name, definition, actions?}` | 201 `{status:"created", rule}`;422 语法非法 |
| PATCH | /api/rules/{id} | `{name?, definition?, enabled?, actions?}` | 200;404 不存在;422 同上 |
| DELETE | /api/rules/{id} | — | 200 hard 删(规则非图数据,不走 retract) |
| POST | /api/rules/evaluate | `{ids?}` 缺省=全部 enabled | 200 `{matched, actions_fired, results:[{rule_id, conclusions, action_results}]}` |

**facts 导出器**(`_graph_to_facts`,纯函数,~40 行):
- 节点 → `is_type(<id>, <type>)`;properties 每项 → `has_prop(<id>, <k>, <v>)`;值经安全化(去括号/逗号/空白归一),`# ponytail: 值安全化会截断怪字符,谓词解析失败时跳过该条,升级点在解析器`
- 边 → `<EDGE_TYPE 小写>(<source>, <target>)`
- 中文键值(工序/阈值min/产品码)原样保留 — Reasoner 匹配是字符串比较,unicode 安全(验收 2 用真实数据验证)

**动作注册表(dict 即注册表,B5 原话;handler 落 session 原语)**:

| action spec | 落点 | 为什么 |
|---|---|---|
| assert `{fact}` | `session.add_nodes_and_edges(...)`(session.py:903) | 自动 P1 溯源 + 自动 graph_mutation WS(实例层创建同款链路);**不用**原生 `Action.write_back` — `_write_fact_to_graph` 直写图对象会绕过溯源桥 |
| retract `{fact}` | `session.graph.retract_edge/retract_node(..., reason="规则: <name>")`(instances.py:234 同款) | 与实例层同一时间 retract 语义,回收站一致 |
| emit_event `{event}` | outbox → `await ws.broadcast("rule_event", ...)`(ws.py:90) | 广播需 event loop,闭包内只 append,路由层统一 flush |

接线方式:每个 action spec 构造为 `CallAction(func=闭包)` 附到 `Rule.actions`(reasoner.py:289)—
forward_chain 原生的「精确一次触发」保证动作不重放;闭包同步执行,异步广播由路由层收口。

**溯源**:assert/retract 经 session 原语天然入 P1 溯源链;规则 CRUD 本身的 `_track` 沿用
instances.py:236 模式,口径对齐仍挂账 B2-2.2(不变)。

## 前端设计

**新文件 `workspaces/RulesWorkspace.tsx`**(分析工作台第三个 tab「规则」;App.tsx:1937 处
`analyzeView` 增加 `'rules'` 分支,lazy import 与既有两视图同款):

- 规则清单表:名称 / definition 摘要(等宽字体)/ 启用开关(PATCH)/ 编辑 / 删除(确认)/ 单条「评估」
- 新建/编辑弹窗:name 输入 + definition textarea(等宽,placeholder
  `IF subject_to(?lot, ?r) AND has_prop(?r, 阈值min, ?t) THEN breach(?lot, ?r)`)+
  「插入示例」按钮(MES 真实数据样例,与验收 2 同一条)+ actions 可选编辑(JSON textarea,高级折叠)
- 「全部评估」按钮:调 evaluate 缺省;结果区显示 matched / actions_fired / 每条结论
- 触发日志区:订阅 `/ws/graph-updates`,过滤 `rule_event`,倒序显示(规则名/动作/fact/时间)
- 风格:复用 demo-skin 令牌与 ws-textarea 等既有样式类,零新依赖

**ReasoningWorkspace 加两钮(零破坏改造)**:
- 「载入仓库规则」:GET /api/rules?enabled=true → 逐条 definition 以换行拼入 rules textarea
  (格式与手贴完全一致;清空重填,先 confirm)
- 「存入仓库」:按行逐条 POST(name 自动取 `Rule N` / 422 时逐行报错)
- 原 facts/rules textareas、生物 demo 样例、回写开关一律不动

**其他工作台改动量**:
- 实例层:**零改动** — assert 回写经既有 graph_mutation 链路自动重载(含 dirty→8s 自动保存)
- 元层/类型层:**零改动**

## 数据对象核对表(产生 → 存储 → 消费,无孤儿)

| 数据对象 | 产生 | 存储 | 消费 |
|---|---|---|---|
| 规则记录 | 规则视图 POST/PATCH | semantica-rules.json(sidecar) | evaluate 注入引擎;推理视图载入 |
| facts 谓词串 | _graph_to_facts | 仅内存(评估期) | Reasoner.add_fact |
| InferenceResult | forward_chain | 仅内存 | evaluate 响应 results |
| assert 回写节点/边 | 动作闭包 | 图文件(8s 自动保存) | 实例层画布/列表/详情 |
| provenance 记录 | session 原语 mutation 桥 | 图文件溯源段 | 详情面板溯源查询 |
| rule_event | outbox flush | 不落盘(事件) | 规则视图触发日志 |
| graph_mutation | session 桥 | 不落盘 | 实例层/图谱工作台既有监听 |

## 验收补充(在 v2 四条之上)

5. UI e2e:规则视图建规则(插入示例)→ 全部评估 → 不刷新页面,实例层画布出现回写节点、
   规则视图日志出现 rule_event、详情溯源可查 — 三处同屏一次录屏取证。

# v1 明确不做(v2.1 复核后不变,新增两条)

CallAction 对外暴露 / actions 规格的图形化编排(维护 JSON textarea,量大再上表单)。

---

# 实施记录(2026-11-25,v2.1 全部落地)

**交付物**:
- 后端 `routes/rules.py`(新,~380 行):sidecar 读写(`_rules_path` 沿用 `session.source_path` 同目录模式)/ CRUD+evaluate 五端点 / `_graph_to_facts` 导出器 / 动作注册表(assert→session 原语、retract→graph.retract_*、emit_event→outbox+WS)/ `CallAction` 闭包接线。app.py 注册 `rules_router`(auth 同款)。
- 前端 `workspaces/RulesWorkspace.tsx`(新):清单/启用开关/新建编辑弹窗(插入示例)/单条+全部评估/WS rule_event 触发日志。App.tsx:`AnalyzeView` 加 `'rules'`,分析工作台第三 tab。ReasoningWorkspace:新增「载入仓库规则/存入仓库」两钮,原工作流零改动。
- InstanceGraphD3.tsx 修复:补回丢失的 `const svgEl = svgRef.current`(悬空引用,edges 变化即崩,属既有 bug 被本次数据变化首次触发)。

**验收结果(全部实测)**:
1. ✅ 原工作流回归:推理演练场生物 demo 手贴 → 触发 1 / 新增 1 / 图谱已更新。
2. ✅ 闭环:仓库规则 `IF subject_to(?lot,?r) AND has_prop(?r,阈值min,?t) THEN breach(?lot,?r)` → 全部评估 → 命中 11 → BREACH 边实时出现在实例层画布(11 条标签)→ rule_event 日志 11 条 → `/api/provenance?node_id=L001` 谱系含 11 条 BREACH 记录,markdown 报告可见。
3. ✅ 持久化:重启后 sidecar 还原规则(多轮验证);非法 IF..THEN → 422 带解析提示。
4. ✅ UI 新建/删除全流程:弹窗填表+插入示例+动作 JSON → 保存 → 清单出现 → 删除消失。
5. ✅ 基线复原:测试规则清零、BREACH/candidate 边 retract、生物节点 purge、文件手术 → 磁盘+内存 44/57。

**实施中的预期外情况与处理(诚实记录)**:
1. **边类型大小写**:assert 以谓词原样落图(`breach` 小写)与全图大写惯例不一致 → 改 `predicate.upper()`,stats 归一化口径差异因此暴露(日志/统计过滤需统一大小写)。
2. **WS 冒号丢失**:RulesWorkspace 抄 WS 模板时把 `"ws:"` 写成 `"ws"`,浏览器按相对路径解析成双重 URL → 403,触发日志收不到。用 WebSocket 构造器 hook + 调用栈定位,一行修复。
3. **InstGraphD3 悬空引用 `svgEl`**:既有代码缺失定义,edges 变化(BREACH 落图)触发即崩(ErrorBoundary 兜住)。补 `const svgEl = svgRef.current` 修复 — 这不是 B5 引入的 bug,是被新边类型首次踩中。
4. **stats 口径**:stats 含 retract 墓碑(retract 后 68),不等于活边数;基线验证必须用「edges 端点 valid_until=None 过滤」或磁盘文件计数。
5. **无 API 级边硬删**:purge_edge 存在于图核心(context_graph.py:2999)但无路由暴露,产品边删除语义=retract(回收站),与既有设计一致,未改动。

**挂账**:`scripts/test_b5_rules.py` 脚本化回归未落地(本次全部手工实测,证据见对话与本文档);规则 CRUD 的 `_track` 溯源已接线但其记录的消费端展示未验证;`?var` 绑定与中文键值匹配已在真实数据上验证,但更复杂的多变量组合未穷举。

---

# 数据闭环审计(2026-11-26)

> 背景:用户质疑「数据没有闭环痕迹,像假数据写入」。用一条测试数据重放完整生命周期
> (元层建种类 → 发布词条 → 约束模具 → 实例创建 → SPARQL/搜索 → 溯源 → 落盘),
> 逐步留证。结论:链路设计为真打通(六环节全部实测通过),但存在两个真实断点。

## 已验证为真打通的链路(运行时证据)

1. 元层注册种类 → domains sidecar + 卡片墙数据源(persisted:true)。
2. 元层发布 → 类型层词条:ontology-from-domain 落 owl:Class + owl:ObjectProperty,搜索可查。
3. 类型层词条 → 约束模具:搜索命中,PATCH 约束生效并自动回填 domain。
4. 约束 → 实例层表单:/api/instances/form/{type} 返回属性+约束(注:该端点真身是 /api/instances/form/,/api/form/ 为误传路径)。
5. 实例创建 → 图 + 搜索 + 溯源接口(provenance)。
6. 保存 → 磁盘 → 重启还原(显式 save 路径)。

## 断点 A(严重,已修复):服务端 mutation 不自动落盘

持久化仅由「前端页面在线 → WS 监听 mutation → 8 秒自动保存」触发。curl/API 直调的
mutation 只存服务内存,磁盘无痕,重启即蒸发 — 即「假数据感」的技术真相。实测复现:
auditdemo 全家桶(注册/发布/约束/实例)在内存 API 全通,磁盘文件零痕迹。

**修复**:`runtime.py` 在 mutation bridge 上追加防抖自动落盘(5s,`SEMANTICA_AUTOSAVE_SECONDS`
可调/可关),复用 `session.graph.save_to_file` 原子写;保存期间的新变更自动补存;失败仅记日志。
实施与验证证据:docs/plans/2026-11-26-server-side-autosave.md(探针 mutation 后 7s 内磁盘含节点/移除均实测)。

## 断点 B(挂账):长驻进程约束校验偶发放行

新进程上「创建缺必填字段」被正确拦截(422);但在连续运行 20+ 小时、经历大量 mutation 的
老进程上,同一请求被放行(HTTP 200)。校验函数(`_validate_template_constraints`)与数据链路
均正确,定性为长驻进程 session 枚举状态漂移。重启即愈;具体漂移机制需在异常进程上取证,
当前进程已重启无法追溯 — 挂账:后续若复现,优先在 iter_nodes/get_node 的会话索引同步路径排查。

## 附带修正(审计过程澄清的误传)

- 「实例无 purge 端点」系误传:`DELETE /api/instances/node/{id}`(instances.py)即硬删。
- 「/api/form/{type} 404」系路径误传:真身为 `/api/instances/form/{type}`。
- 「显示推理产物」开关(实例层过滤卡)为 K5 自研功能(demo 无),配套 B5 规则回写产物可见性,保留。
