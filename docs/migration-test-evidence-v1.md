# 三层迁移全量实测清单 v1(2026-11-25 本轮)

> 范围:元层/类型层/实例层全部迁移链路。方法:每项给出**操作步骤 + 可复现证据**(curl 输出/浏览器快照 uid/消息文本)。标注口径:✅本轮实测 / ◑此前轮实测(证据在会话记录)/ ⚠️发现的问题。
> 基线:44 节点 / 57 边(mes_investigation_graph.json)。测试后已复原基线(内存+磁盘双验证)。

## 一、约束链端到端(类型层 → 实例层,本轮完整闭环)

| # | 步骤 | 证据 |
|---|---|---|
| T10a | 创建约束词条 customerCode:POST term-node + PATCH `/api/ontology/term/customerCode` 顶层 body `{"one_of":["C1001","C1002","C1003"]}` | 返回 `{"status":"updated","constraints":{"required":"true","one_of":[C1001..C1003],"pattern":"^C[0-9]{4}$"},"domain":"Lot"}` |
| T10b | GET 词条验证 | `constraints: {'required','one_of':[...],'pattern'}` |
| T10c | GET `/api/form/Lot` | fields 含 customerCode,constraints 三项齐 |
| I6 | UI 必填拒绝:弹窗选 Lot,客户编号留空,点创建 | 消息 `Error: 必填字段未填: 客户编号`(浏览器快照 uid=37_303) |
| I7 | UI pattern 拒绝:填 ABC,点创建 | 消息 `Error: 字段 客户编号 不匹配格式 ^C[0-9]{4}$`(uid=38_0),弹窗未关、输入保留 |
| I8 | UI 正路径:填 C1234,点创建 | 消息 `已创建 L-ZZ-TEST`(uid=39_122);画布新节点「测试批次 Lot」(uid=39_61);详情面板 `客户编号 C1234 / 状态 RUNNING`(uid=39_111~114);Lot 胶囊 5/6→6/6;保存按钮亮「保存改动 ●」 |
| I8b | 后端验证:POST `/api/graph/search` "L-ZZ-TEST" | `properties: {"状态":"RUNNING","客户编号":"C1234"}`,stats 46/57 (Lot:6) |
| P3 | one_of select 渲染:重开弹窗选 Lot | `客户编号 *` 为 combobox,选项 选择…/C1001/C1002/C1003(uid=41_2~41_6) |
| 清理 | DELETE `/api/instances/node/L-ZZ-TEST` + DELETE term-node purge + POST save | save 返回 `node_count:44, edge_count:57`;磁盘复验 44/57、残留空 |

⚠️ 实测发现(3):
1. **one_of 曾丢失**:上一轮 PATCH 成功且验证过,本轮开始时词条只剩 required+pattern。复因未定(疑:前端 8s 自动保存与 PATCH 的覆盖竞态)。已重新 PATCH 并验证;挂账排查。
2. **one_of+pattern 同存时**:模板渲染为下拉(one_of 分支优先,InstanceWorkspace.tsx:583),pattern 无输入框但提交校验仍执行。下拉值必属 one_of,pattern 冗余兜底 — 行为可接受,如实记录。
3. **API 勘误**:此前结论「实例无 purge 端点」**不实**。`DELETE /api/instances/node/{id}`(instances.py:240)存在且返回 `{"status":"purged"}`。此前 404 是 URL 漏了 `/node` 段。词条硬删用 `DELETE /api/ontology/term-node/{name}/purge`(meta.py:613)。

## 二、元层(MetaLayerWorkspace)

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| M1 | 卡片墙加载 6 种类+字段模板展示 | ✅本轮 | 快照:业务对象(类)/业务关系/Rule(4字段)/Action(2)/Evidence(6)/Playbook(4),右侧清单同列 |
| M2/M3/M4 | 种类 注册/编辑/删除 | ✅本轮(经 API+UI 双端) | POST domains zztestkind→persisted;UI 卡墙第7卡「测试种类ZZ」(uid=42_161);DELETE→`{"status":"deleted"}`;卡墙恢复 6。编辑(PATCH display)此前轮实测;删除按钮 UI 流此前轮实测 |
| M5 | 发布为本体词条 | ◑此前轮 | POST `/api/meta/ontology-from-domain` 成功、自动保存触发;差异:发布词条 domain/range 为空(文档 [修正02] 声称不符,对 rule/action/evidence/playbook 无实际影响);本轮未重复造污 |
| R2 | _track 溯源埋点(10 调用点) | ◑此前轮 | meta.py `_track` :33 + 10 处 |

## 三、类型层(OntologyWorkspace TermsTab)

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| T1 | 词条列表加载(7 类+6 关系) | ✅本轮 | 元层卡显示「类型层已有词条 7/6」;类型层词条页列表渲染(对话记录) |
| T2/T3/T4/T5 | 新建/编辑/删除(回收站)/恢复 | ◑此前轮 | create/update 成功 markDirty、DELETE 走 valid_until 回收站、restore 恢复 — 均此前轮实测;本轮验证了词条 GET/约束 PATCH/DELETE-purge 三条 API 现役 |
| T6/T7 | 保存按钮 + 8s 自动保存(R1) | ◑本轮部分 | 本轮创建后按钮亮「保存改动 ●」(uid=37_11);手动 save 端点本轮多次实测(返回 node_count);8s 定时器此前轮实测,本轮未等(避免污染) |
| T8/T9 | SHACL/健康度 tab | ◑此前轮 | tab 渲染+shacl/generate、validate 端点在路由表(ontology.py:2921/2957) |
| X2 | 种类下拉 = 六类+自建(方案A后) | ✅本轮 | 新建词条弹窗下拉 opts=`[class,rel,rule,action,evidence,playbook,zztestkind]`;约束模具页模板清单/从模板创建本体下拉同含 zztestkind(uid=43_24/43_41) |

## 四、实例层(InstanceWorkspace)

| # | 项 | 结果 | 证据 |
|---|---|---|---|
| I1 | 画布渲染 44 节点/57 边 | ✅本轮 | 快照全部节点 uid(37_57~37_116)+ 边标签(37_12~37_56);无溢出(前轮 height-chain 修复后) |
| I2 | 类型下拉去重(8 类) | ✅本轮 | combobox opts=Equipment/HoldEvent/Lot/Operation/QTimeRule/QualityResult/TrackRecord + 空,无重复 |
| I3 | 过滤胶囊计数 | ✅本轮 | Quality 7/7、Hold 5/5、Lot 5/5→创建后 6/6,其余 4/4、3/3、3/3(uid=37_118~152) |
| I4 | 点节点→详情面板 | ✅本轮 | L-ZZ-TEST 创建后自动选中,详情显示属性/关系·0/编辑属性/连接关系/删除对象按钮(uid=39_107~121) |
| I5 | 无模板创建(happy path) | ◑此前轮 | 前轮:Equipment 无模板直接创建成功;本轮 I8 为带模板正路径 |
| I6/I7/I8 | 约束三连 | ✅本轮 | 见表一 |
| I9 | 删除对象(retract) | ◑此前轮 | 前轮实测「删除(进回收站)」;本轮实证 retract 残留问题(见 ⚠️4) |
| I10/I11 | 保存+WS 同步+子图门控 | ◑此前轮 | WS graph_mutation→dirty→重载、8s 自动保存、子图聚焦均为前轮实测 |
| P1/P2 | 模板必填标记/格式提示 | ✅本轮 | 「客户编号 *」(uid=41_0/41_1)、pattern placeholder `格式: ^C[0-9]{4}$`(前轮+本轮诊断)、脚注「带 * 为必填;以上字段来自本体约束模具」(uid=41_17) |

⚠️ 4. **retract 残留**:早期 retract 测试的 `ZZ-RETRACT-TEST` 在磁盘存活(valid_until=None),导致本轮开局 46 节点≠基线。已硬删复原。教训:retract 是软删,tombstone 留盘;需要真删时走 DELETE /node。实例回收站 UI(重置/清除)仍挂账。

## 五、拍板落地

### 拍板1-A:口径统一方案A ✅ 已实施+全链实测
- 改动:meta.py:231 一行 — `scope=taxonomy` 从「仅六类」改为「六类 ∪ 自建动态种类」(领域模板 builtin 仍排除):
  `if scope == "taxonomy" and key not in _TAXONOMY_KINDS and key in _BUILTIN_DOMAINS: continue`
- 实测链:注册 zztestkind(persisted)→ taxonomy 口径返回 7 项(curl)→ 元层卡墙第 7 卡(浏览器)→ 类型层新建词条下拉含它(浏览器)→ 约束模具页模板清单含它 → 删除 → 恢复六类 → 图谱 44/57。
- 消费者:MetaLayerWorkspace.tsx:77 + TermsTab.tsx:97,两处口径合一。

### 拍板2:R4 规则引擎 — 决策点(未实施,按约定只列)
文档 docs/rules-design.md(89 行)自带 3 个决策点,但发现**文档内部矛盾**:正文 D2 修正推荐「分析工作台·推理视图旁新增规则视图」(原生先例 ReasoningWorkspace),文末决策点 2 却写「更多工具独立入口(推荐)」。需拍板:
1. **存储**:sidecar JSON(文档推荐,与 P0 本体/P3 域模板惯例一致,量级几十条)vs SQLite。→ 推荐 JSON。
2. **前端挂载(矛盾待解)**:「分析→推理旁规则视图」(贴原生信息架构,推荐)vs「更多工具独立入口」(决策点原文推荐,但与正文矛盾)。
3. **首版动作**:assert/retract/emit_event 三个(推荐够用;assert 首版限建边最贴原生 apply_to_graph)。notify 后续按需。
4. 文档内挂账 2 处:track_entity 口径待 B2-2.2;规则 kind 复用元层种子分类。

## 六、诚实声明(未实测/未覆盖)
- 8s 自动保存定时器、WS 多浏览器实例同步、子图门控交互、I9 删除按钮 UI、T2-T5 词条 CRUD UI 全流程:此前轮实测,本轮未重复(证据见会话记录),关键路径(保存端点、约束校验、CRUD API)本轮已复验现役。
- 无障碍:本轮观察 Escape 关弹窗 ✓、焦点可见(focusable/focused 标记)✓;读屏/对比度/200% 缩放/键盘全流程未审计(可另开 accessibility-audit)。
- 窗口级鼠标拖拽 d3 节点(合成指针事件不驱动 d3-drag):挂账。
- vue-testing-best-practices 技能不适用(本项目 React 19,非 Vue)。
