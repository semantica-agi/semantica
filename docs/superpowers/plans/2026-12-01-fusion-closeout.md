# 融合收尾(F1-F4)实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 消除三层接入的"缝合感"——收敛双实例画布、打通跨层选区、导航再推导、chrome 去重,让"种类→词条→实例→调查"成为用户可见的连续动线。

**Architecture:** 纯前端 IA 改造(零新端点)。跨层上下文沿用 ontologyUrlState.ts 的 URL 参数单点模式(刷新安全、可分享、可测);导航分组与 chrome 清理是 App.tsx 局部结构改。依据:docs/migration-mapping-v4.html §八"v3 验收粒度是『端点』,未约定工作台入口唯一性"——本计划补上 IA 粒度验收。

**Tech Stack:** React 18 + vite + react-arborist;测试 `node --import tsx --test`(explorer/tests)+ `tsc -b`;UI 实测走调试 Chrome(9222)。

**Spec:** docs/migration-mapping-v4.html(v4.3 增补节"融合收尾方案")+ 本计划头部摘录的分析结论。

## Global Constraints

- **无 commit 政策**:每批次前快照(`git diff HEAD > worktree-changes.patch` + `git add -N .` + 拷贝至 D:\project\semantica-v2-backups\snap-f{n}-pre)替代提交;批次后快照 snap-f{n}-post。模板中的 Commit 步骤一律按此替换。
- 测试基线必须保持全绿:`tsc -b` 0 错误(本计划涉及文件)+ explorer/tests 162 前端测试 + 9 冒烟。
- UI 令牌沿用 v4.2 统一口径:主按钮 `#0672ff`、内容卡白卡+蓝边 `rgba(54,110,244,0.12)`+radius 16-22。
- 零后端改动:不改 routes/、context_graph、session;本计划只动 explorer/src。
- 每批独立可交付:批内失败可整批回滚(快照),不阻塞其他批。
- URL 参数命名唯一点:跨层参数只在 `ontologyUrlState.ts`(或其同级新模块 `crossLayerUrlState.ts`)定义,其他文件不得字面拼写参数名(沿用该文件头部"sole owner"约定)。

## Review Focus

1. **含特殊字符的 URI 进 URL 参数**:`http://...#ontology/Equipment` 必须整体 `encodeURIComponent`(分段编码会产生 `http%3A//` 双斜杠经 Vite 代理 404——OntologyWorkspace 曾踩);测试见 Task 2.1。
2. **空数据下的上下文参数**:目标层列表为空(如类型层无该 kind 词条)时,参数必须被静默消费并降级为无过滤视图,不得白屏/报错;测试见 Task 2.3。
3. **用户手改 URL 的容错**:`focusType=<不存在的类型>` 时实例层退化为全量视图,不出现空画布死态;测试见 Task 2.3。
4. **矮视口裁剪**:新增 UI 元素(分组标签/锚选择器)在 1366x768 与 150% 缩放下不得裁剪(v4.2 已修过 9 处 clamp,新元素沿用)。
5. **stale 上下文**:跨层跳转后用户在源层删除了被聚焦对象,目标层不得崩溃或永久卡在失效过滤;跳转后参数仅消费一次(进入即消费,再刷新不复活过滤——与 ontologyEntity 的 removeEntitySelection 同款生命周期)。

---

### Batch F1:双画布收敛(M9 敞口收窄)

现状:InstanceWorkspace(新,日常主入口)大图锚"恒取首节点且静默";换锚 UI 仅旧画布 GraphWorkspace:3253 有(useLoadGraph.ts switchAnchor:529)。拍板已定:新工作台=日常主入口,GraphWorkspace=深度分析专项。

### Task 1.1:锚状态显式化 + 换锚入口移植

**Files:**
- Modify: `explorer/src/workspaces/GraphWorkspace/InstanceWorkspace.tsx`(锚回退处,现 :126 附近 useLoadGraph 调用方)
- Modify: `explorer/src/hooks/useLoadGraph.ts:529`(switchAnchor 已存在,只复用不重写)
- Test: `explorer/tests/instanceAnchor.test.ts`(新建,仿 tests/smallGraphLayout.test.ts 的 node --test + tsx 风格)

**Interfaces:**
- Consumes: `useLoadGraph()` 返回的 `switchAnchor(nodeId: string): void`(已存在,签名不变)
- Produces: InstanceWorkspace 大图工具栏渲染 `<select>` 锚选择器,选项=当前画布节点列表(label 截断 24 字符),变更调用 switchAnchor;subgraph 触发回退取首节点时,通过既有 message/toast 通道提示"已以 {label} 为锚展开邻域,可切换锚点"

- [ ] **Step 1:快照**

```bash
cd /d/project/semantica-v2 && git diff HEAD > worktree-changes.patch && git add -N . && mkdir -p ../semantica-v2-backups/snap-f1-pre && cp worktree-changes.patch mes_investigation_graph.json semantica-ontology-model.json ../semantica-v2-backups/snap-f1-pre/
```

- [ ] **Step 2:写失败测试**——用现有 test 风格断言"锚选择器在 nodes.length>0 时渲染且选中值==当前锚 id"。若组件渲染测试基建不足,允许降级为:tsc 通过 + UI 实测脚本步骤(Step 5)替代单测,在计划执行时如实标注降级。

- [ ] **Step 3:实现**——InstanceWorkspace 图工具栏加锚下拉(数据=画布 nodes,值=nodeId);subgraph 门控回退路径加非静默提示。

- [ ] **Step 4:验证**

```bash
cd /d/project/semantica-v2/explorer && ./node_modules/.bin/tsc -b 2>&1 | grep -c InstanceWorkspace; node --import tsx --test tests/instanceAnchor.test.ts
```

- [ ] **Step 5:UI 实测**——调试 Chrome(9222)开 607 节点级大图,确认:锚下拉可选、切换后画布重锚、回退提示出现一次不刷屏。

- [ ] **Step 6:快照 + 更新映射文档**——snap-f1-post;映射文档 F1 状态置 ✅。

### Batch F2:跨层选区贯通(核心)

机制:扩展 URL 参数单点模式。新参数 `focusKind`(种类名,元层→类型层)与 `focusType`(类型 URI,类型层→实例层),生命周期=进入目标层即消费,消费后从 URL 移除(removeXxxSelection 同款)。

### Task 2.1:URL 状态模块扩展

**Files:**
- Modify: `explorer/src/workspaces/OntologyWorkspace/ontologyUrlState.ts`(头部约定声明跨层参数也归此文件所有)
- Test: `explorer/tests/ontologyUrlState.test.ts`(既有文件,追加用例)

**Interfaces:**
- Produces(签名,后续任务依赖):
  - `parseFocusState(search: string): { focusKind?: string; focusType?: string }`
  - `applyFocusKind(search: string, kind: string): string`(写 focusKind,清除 focusType——两参数互斥,后写优先)
  - `applyFocusType(search: string, typeUri: string): string`(写 focusType,清除 focusKind)
  - `consumeFocus(search: string, key: "focusKind" | "focusType"): string`(返回删除该参数后的 search)
- 不变式:`applyFocusKind` 内部对 kind 调 `encodeURIComponent` 整体编码;两函数互斥清除由模块单测钉死。

- [ ] **Step 1:快照**(同 Task 1.1 格式,snap-f2-pre)

- [ ] **Step 2:写失败测试**——追加 6 用例:parse 两个参数各自可读;applyFocusKind 后 focusType 被清;applyFocusType 反之;consumeFocus 删参保其余参数(ontologyTab 不丢);含 `#`/`/`/中文的 kind 值 round-trip 相等;空 search 时 apply 产出合法 `?` 串。

- [ ] **Step 3:运行确认失败** `node --import tsx --test tests/ontologyUrlState.test.ts` → 新用例 FAIL(函数未定义)。

- [ ] **Step 4:实现上述 4 函数**(纯函数,同文件既有风格)。

- [ ] **Step 5:测试通过** + `tsc -b` 0。

- [ ] **Step 6:快照**(模块独立,无 UI 变化,可与 Task 2.2 合并后一起 post 快照)。

### Task 2.2:元层→类型层(kind 卡片跳转)

**Files:**
- Modify: `explorer/src/workspaces/MetaLayerWorkspace.tsx`(种类卡片 onClick,:78 卡片墙附近)
- Modify: `explorer/src/workspaces/OntologyWorkspace/index.tsx`(readOntologyUrlState 处读 focusKind,传入 TermsTab)
- Modify: `explorer/src/workspaces/OntologyWorkspace/TermsTab.tsx`(接收 `initialKind?: string` prop,挂载时消费一次:设为 kind 过滤值 + 从 URL consume)

**Interfaces:**
- Consumes: Task 2.1 的 `applyFocusKind` / `consumeFocus`
- Produces: TermsTab props 新增可选 `initialKind?: string`(消费语义:仅挂载时生效一次)

- [ ] **Step 1-2:UI 实测驱动(本任务为接线,单测价值低;以 Step 5 实测脚本为验收)。快照已含于 2.1。**

- [ ] **Step 3:实现**——卡片 onClick:`switchWorkspace('ontology-hub')` 前写 `applyFocusKind`;OntologyWorkspace 挂载读 focusKind 传 TermsTab;TermsTab 消费后调 consumeFocus 清参。

- [ ] **Step 4:`tsc -b` 0 + 162 前端测试全绿。**

- [ ] **Step 5:UI 实测三连**:元层点某自定义种类卡片→落类型层且词条列表已按该种类过滤;刷新页面→过滤不复活(参数已消费);清空过滤一键可用。

### Task 2.3:类型层→实例层(词条跳转) + 容错

**Files:**
- Modify: `explorer/src/workspaces/OntologyWorkspace/TermsTab.tsx`(词条行加"看实例"动作:仅 owl:Class 类型词条显示)
- Modify: `explorer/src/App.tsx`(explore 工作区挂载处把 focusType 传入 InstanceWorkspace;`onJumpToGraphNode` 回调已有同款管道,仿其接线)
- Modify: `explorer/src/workspaces/GraphWorkspace/InstanceWorkspace.tsx`(props 新增 `focusType?: string`;消费语义:新建弹窗类型下拉预选 + 画布按类型过滤;**类型不存在时静默降级全量视图**)
- Test: `explorer/tests/ontologyUrlState.test.ts`(补 consume 后参数不复活用例,若缺)

**Interfaces:**
- Consumes: `applyFocusType` / `consumeFocus`;InstanceWorkspace 现有 type 过滤状态(:613 类型下拉)
- Produces: InstanceWorkspace props 新增可选 `focusType?: string`

- [ ] **Step 1:实现**(同 2.2 模式;容错:目标类型不在 stats.node_types → 丢弃参数,渲染全量)。

- [ ] **Step 2:验证** `tsc -b` 0 + 全量前端测试 + UI 实测:词条行"看实例"→实例层画布已按该类型过滤;手改 URL `focusType=不存在` → 全量视图无报错;删除该类型词条后跳转 → 降级不崩(Review Focus #5)。

- [ ] **Step 3:snap-f2-post 快照 + 映射文档 F2 置 ✅(K5-5 类型下拉分组若未做,随本任务一并补:下拉按 meta_domain 分组标注)。**

### Batch F3:导航再推导(分组)

**Files:**
- Modify: `explorer/src/App.tsx:2156-2191`(两段平铺渲染 → 两组带标签渲染)
- Modify: `explorer/src/App.tsx` 全局 CSS 区(分组标签样式,间距 token 沿用)

**Interfaces:**
- Produces: 侧栏两段——"主线"(元层/类型层/实例层/回收站,沿用 :2158-2178)与"工具"(分析/决策/数据增强/管理,即 :2180 的 navItems 过滤结果);分组标签 = 11px muted 大写字距行(craft-floor 无 eyebrow 禁令仅约束正文页标题,导航分组标签是控件语义,不受此限)

- [ ] **Step 1:snap-f3-pre。**
- [ ] **Step 2:实现两组渲染 + 分隔线;**不改路由、不改 WorkspaceId 语义(纯视觉分组,后续再分发不堵死)。
- [ ] **Step 3:验证** `tsc -b` 0;UI 实测:1366x768 与 1920x1080 下分组标签完整不裁、active 态高亮不串组、回收站徽标仍显示。
- [ ] **Step 4:snap-f3-post + 映射文档 F3 置 ✅。**

### Batch F4:chrome 去重

**Files:**
- Modify: `explorer/src/App.tsx`(6 处 "COWIN 知识图谱" 品牌文案:1648/1661/1669/1685/1773/2152)
- Modify: `explorer/src/workspaces/OntologyWorkspace/index.tsx:94`(类型层:StoryBar 已含管线指示,workspace 头部"本体中心"标题行与 StoryBar 信息重复——降级为仅保留模式 pill,标题文字删除;**保守起见仅动这一处**,其他层 hero 已由 v4.2 统一,不在本轮重开)

**Interfaces:**
- Consumes: 拍板项 D-1 的决定(见下)

- [ ] **Step 1:snap-f4-pre。**
- [ ] **Step 2:实现**(按 D-1 拍板结果统一 6 处文案;类型层标题行降级)。
- [ ] **Step 3:验证** `tsc -b` 0 + 162 测试;UI 实测 6 处截图对比;`grep -c "COWIN 知识图谱" explorer/src/App.tsx` 确认按拍板口径归零或保留。
- [ ] **Step 4:snap-f4-post + 映射文档 F4 置 ✅,Minor#11 关闭。**

## 拍板项(动工前需确认,均给默认)

- **D-1 品牌文案方向**:`/api/info` 已是 "Semantica Knowledge Explorer"(app.py:257),前端 6 处仍 "COWIN 知识图谱"。**默认:前端统一 "COWIN · Semantica 知识图谱",侧栏 logo 图标不动**(公司品牌保留,产品名对齐后端)。如需纯 Semantica 或纯 COWIN,替换默认即可。
- **D-2 M9 换锚交互形态**:默认下拉选择器(与画布工具栏既有控件同族);备选点击节点换锚(交互重,不建议本轮)。
- **D-3 分组标签命名**:默认"主线 / 工具";备选"三层 / 工具"。

## 建议执行顺序与依赖

F1(独立,S)→ F2(核心,M,依赖 2.1 先行)→ F3(独立,S)→ F4(独立,S,依赖 D-1)。F3/F4 可与 F2 并行(不同文件区)。总量:全部为前端改动,预计 4 个批次各半天内完成;风险最高点是 F2 的 App.tsx 接线,已用既有 onJumpToGraphNode 管道降险。
