import re

html = open('migration-mapping-v4.html', encoding='utf-8').read()

# 1. 定位:保留点 = 数据闭环表结束;替换点 = 三、深度分析 h2
anchor_row = html.find('落盘 → 重启还原')
keep_end = html.find('</table>', anchor_row) + len('</table>')
repl_start = html.find('<h2>三、深度分析')
assert anchor_row != -1 and keep_end > anchor_row and repl_start != -1, 'anchors missing'

section = '''<h2>二、映射:Demo(三层设计)→ Semantica(原系统)→ Semantica(现状)</h2>
<div class="card">
  <p><b>四列语义</b>:左列 = Demo 设计稿(<code>semantica_admin_ux(1).html</code>)的设计意图;中列 = <b>Semantica 原系统</b>(git HEAD <code>c12058e</code>,2026-11-12,经 <code>git show HEAD:&lt;file&gt;</code> 逐行取证);右列 = 当前工作树现状(F1–F4 后),按<b>新增接口 / 修改接口复用 / 页面调整 / 功能字段增强</b>逐条直白列出。空格即语义:中列"—"= 原系统无对应物(缝合新建点),左列"—"= 原系统自有资产(Demo 未覆盖)。</p>
  <p><b>变化性质图例</b> <span class="tag ok">增强</span> <span class="tag part">语义收紧</span> <span class="tag rev">新建</span> <span class="tag drift">替代丢弃</span> <span class="tag debt">保留</span>。三列事实分别由三路独立监察(Demo 侧 / 原状侧 / 现状侧)核对。</p>
</div>

<div class="band meta">
  <div class="head">元 层(HEAD 无元层概念 —— 全部为缝合新建)</div>
  <div class="body">
    <table>
      <tr><th>Demo(三层设计)</th><th>Semantica 原系统(HEAD)</th><th>Semantica 现状(工作树)</th><th class="c">性质</th></tr>
      <tr><td>字段模板 fields[] 动态表单,词条表单按模板生成(demo 实例表单为自由属性行,不按模板)</td><td class="kv">—(无元层 / 无表单模板概念)</td><td>1. 新增接口 /api/instances/form/{类型}:按类型返回字段模板与约束<br>2. 新增接口 约束 PATCH(保存约束)与 shacl-preview(约束预览)</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>种类清单 + 模板编辑(删字段静默清洗词条)</td><td class="kv">—(无)</td><td>1. 新增接口 /api/meta/kinds(种类清单)与 /api/meta/domains(种类增删改查)<br>2. 内置种类受保护:删除返回 409<br>3. 模板字段整表替换写入</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>调查四种类(rule / action / evidence / playbook)</td><td class="kv">—(无)</td><td>1. 新增内置种类种子(共六类,幂等:重复执行不重复建)<br>2. 新增 sidecar 文件持久化(损坏拒覆写)</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>种类颜色 / 说明元数据展示</td><td class="kv">—(无)</td><td>1. 种类新增 display 元数据(名称 / 说明 / 颜色)<br>2. 新增 PATCH 接口热更新<br>3. 元层页面新增种类卡片墙</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>种类与词条 / 实例动态联动("来自元层")</td><td class="kv">—(无)</td><td>1. 修改接口 /api/meta/kinds:自建种类可见(此前不可见)</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>种类模板编辑 + 导出模型 JSON 供调查 agent 使用(demo 无「发布为本体」概念)</td><td class="kv">—(无)</td><td>1. 页面调整:领域模板编辑迁入元层(与新建种类同源接口)<br>2. 新增「发布为本体词条」:类 + 属性落图为词条</td><td class="c"><span class="tag rev">新建</span></td></tr>
    </table>
  </div>
</div>

<div class="band type">
  <div class="head">类 型 层</div>
  <div class="body">
    <table>
      <tr><th>Demo(三层设计)</th><th>Semantica 原系统(HEAD)</th><th>Semantica 现状(工作树)</th><th class="c">性质</th></tr>
      <tr><td>词条 CRUD:创建有校验 / <b>编辑零校验(反面教材)</b></td><td>OntologyEditor 草稿编辑 + 提案端点存在但<b>允许多提案并存</b>(open_proposal_exists 0 命中)</td><td>1. 新增接口 /api/ontology/term-node:词条增删改查<br>2. 新增保留字清单与命名硬校验(类 PascalCase / 关系 camelCase)<br>3. 修改提案规则:一本体同时只允许一个未决提案(冲突返回 409)<br>4. 页面标注:管理员直改模式(直写不进版本档案)</td><td class="c"><span class="tag ok">增强</span></td></tr>
      <tr><td>删除列悬空引用 + localStorage 回收站(<b>反面:恢复失效</b>)</td><td class="kv">无软删概念(graph.py /nodes 分页返回、前端循环拉满,无软删过滤;context_graph._retractions 仅内部审计记录,不对外)</td><td>1. 新增软删除(墓碑):删除可恢复,跨重启一致<br>2. 新增接口 /recycled 回收站列表 + restore(恢复)+ purge(彻底删)<br>3. 页面调整:查看与恢复统一收进左栏回收站工作台</td><td class="c"><span class="tag drift">替代丢弃</span></td></tr>
      <tr><td>编辑保存(仅草稿)</td><td>编辑保存仅草稿本地</td><td>1. 页面调整:保存即自动创建提案(不再仅存草稿)<br>2. 新增 8 秒自动落盘(置脏静默写回)</td><td class="c"><span class="tag ok">增强</span></td></tr>
      <tr><td>业务对象添加:画布内创建并定位(demo 用词为业务对象)</td><td><code>ind_${Date.now()}</code> 画布内本地添加,<b>保存即丢</b>(HEAD OntologyEditor:368)</td><td>1. 页面调整:删除原画布内添加(保存即丢),改跳实例层创建<br>2. 新增无选中引导(M1)</td><td class="c"><span class="tag drift">替代丢弃</span></td></tr>
      <tr><td>—(Demo 未覆盖;Demo 反面 = 编辑零校验,创建 / 编辑对称校验系 v3 补课要求)</td><td class="kv">无对称校验</td><td>1. 新增接口 SHACL 预览<br>2. 新增服务端校验:创建与编辑对称执行(必填 / 选项 / 正则不符合 → 422)</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>字段值按模板渲染 → 约束细化</td><td class="kv">—(无)</td><td>1. 新增页面 约束模具(左列表右详情,默认载入首条)<br>2. 新增接口 约束 GET / PATCH 与 shacl-preview</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>跨层联动:"来自元层" / 词条即类型</td><td class="kv">菜单各自为政,无跨层联动</td><td>1. 新增 URL 参数 focusKind / focusType(跳转后自动过滤,消费一次)<br>2. 页面调整:元层种类卡片新增「查看类型层词条」跳转<br>3. 页面调整:类型层词条新增「看实例」跳转</td><td class="c"><span class="tag rev">新建</span></td></tr>
    </table>
  </div>
</div>

<div class="band inst">
  <div class="head">实 例 层</div>
  <div class="body">
    <table>
      <tr><th>Demo(三层设计)</th><th>Semantica 原系统(HEAD)</th><th>Semantica 现状(工作树)</th><th class="c">性质</th></tr>
      <tr><td>实例 CRUD + 边 domain/range 校验 + 同向查重</td><td>GraphWorkspace <b>只读分析画布</b>(graph.py 全量加载,无独立实例路由——instances.py HEAD 不存在;画布无写操作,实例写入在 enrich / import / ontology 侧)</td><td>1. 新增接口 /api/instances/*:增删改查独立路由(含软删 / 恢复 / 彻底删)<br>2. 新增校验:类型查图、端点预检防孤儿、乐观锁、模板约束(不符合返回 422)</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>一跳邻域 + 90 节点扩图上限</td><td>GraphWorkspace 全量加载(无门控)</td><td>1. 新增接口 /api/graph/subgraph:大图门控加载<br>2. 页面调整:实例画布新增换锚下拉;深度分析侧搜索换锚保留</td><td class="c"><span class="tag ok">增强</span></td></tr>
      <tr><td>回收站整体打包恢复(hiddenEdges 恢复失效——反面)</td><td class="kv">无回收站语义(硬删不可逆)</td><td>1. 新增软删除墓碑与跨重启一致<br>2. 页面调整:WS 实时同步(删除 / 恢复多端可见)</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td>右侧面板编辑 + saveLocal 自动保存</td><td><b>HEAD 无 save 端点</b>,前端无保存按钮 / 无自动保存(画布编辑仅本地态,零落盘通道)</td><td>1. 修改接口 属性 PATCH 带乐观锁<br>2. 新增自动落盘:前端 8 秒 + 服务端 5 秒防抖</td><td class="c"><span class="tag rev">新建</span></td></tr>
      <tr><td class="kv">—(Demo 未覆盖)</td><td>enrich merge:无锁 / 无广播 / 无溯源</td><td>1. 修改合并接口:加锁 + WS 广播 + 溯源</td><td class="c"><span class="tag ok">增强</span></td></tr>
      <tr><td>rule / action / playbook 调查体系</td><td class="kv">—(无规则引擎入口)</td><td>1. 新增接口 规则仓库 CRUD 与 evaluate(断言 / 撤销 / 发事件)<br>2. 新增页面 规则仓库(独立入口)<br>3. 页面调整:画布新增推理产物开关与徽标</td><td class="c"><span class="tag rev">新建</span></td></tr>
    </table>
  </div>
</div>

<div class="card">
  <h3>工具组(全局;Demo 未覆盖的原生资产为主)</h3>
  <table>
    <tr><th>Demo(三层设计)</th><th>Semantica 原系统(HEAD)</th><th>Semantica 现状(工作树)</th><th class="c">性质</th></tr>
    <tr><td>回收站:词条 / 业务对象 / 关系 / 种类 四类</td><td class="kv">—(无全局回收站)</td><td>1. 新增页面 全局回收站(四类统一管理)<br>2. 新增接口 回收站汇总 / 单条恢复 / 批量恢复 / 彻底删除<br>3. 页面调整:侧栏新增徽标计数</td><td class="c"><span class="tag rev">新建</span></td></tr>
    <tr><td class="kv">—(Demo 未覆盖)</td><td>SPARQL 全量口径(HEAD)</td><td>1. 新增页面 推理工作台<br>2. 修改 SPARQL:口径明确为全量历史(含已回收记录,与画布互补)</td><td class="c"><span class="tag ok">增强</span></td></tr>
    <tr><td class="kv">—(Demo 未覆盖)</td><td>决策链:三处 999_999 全量后过滤 / 切片(决策节点 ×2 + 违规边 ×1)</td><td>1. 修改接口 决策列表:分页下推(不再全量加载后切片)</td><td class="c"><span class="tag ok">增强</span></td></tr>
    <tr><td class="kv">—(Demo 未覆盖)</td><td>数据增强:导入 / 导出 / 合并(enrich merge 无锁)</td><td>1. 修改合并接口:加锁 + WS 广播 + 溯源</td><td class="c"><span class="tag ok">增强</span></td></tr>
    <tr><td class="kv">—(Demo 未覆盖;demo 有简版操作日志)</td><td>溯源仅读侧衍生(provenance.py 从 audit store 构建 lineage / report),<b>API 写路径零 track</b>(写侧溯源契约在 HEAD 整体不存在)</td><td>1. 新增溯源:全写路径记录(instances 与 meta 共 20 个写入点)<br>2. 新增页面 管理工作台:查看溯源记录</td><td class="c"><span class="tag ok">增强</span></td></tr>
    <tr><td class="kv">—(Demo 未覆盖)</td><td>WS 消费仅 ADD_NODE / UPDATE_NODE / ADD_EDGE(前端无 REMOVE / 墓碑消费)</td><td>1. 修改 WS 事件消费:新增墓碑摘牌 / REMOVE(删除与恢复多端实时同步)</td><td class="c"><span class="tag ok">增强</span></td></tr>
  </table>
</div>

'''

html = html[:keep_end] + '\n\n' + section + html[repl_start:]

# 2. 清理:旧残片中的三色带/卡片残骸(keep_end 与 repl_start 之间已整段替换,无需清理)
open('migration-mapping-v4.html', 'w', encoding='utf-8').write(html)
print('rebuilt ok, bytes:', len(html))
