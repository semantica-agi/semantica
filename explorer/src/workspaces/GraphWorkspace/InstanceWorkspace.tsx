import { useCallback, useEffect, useMemo, useState } from "react";
import { demo, btnBase, section, btnPrimary, btnDanger, btnGhost, rtab, mutedText, kvGrid, dot, logItem } from "../demoTheme";
import { InstGraphD3, instColor, INST_CN, type GraphInst, type GraphEdge } from "./InstGraphD3";
import { consumeFocusParam, parseFocusState } from "../OntologyWorkspace/ontologyUrlState";

/**
 * 实例层工作台 —— demo 实例层三栏形态(左过滤胶囊 + 中图谱 + 右 业务对象/详情/日志)。
 * 业务操作走 /api/instances/* 原生端点(逻辑自 InstanceAdminDrawer 迁移);
 * 数据 = lot_agent MES 实例(39 对象),图谱引擎与类型层同为 d3-force。
 */

interface InstanceNode {
  id: string;
  type: string;
  content: string;
  properties: Record<string, unknown>;
  revision: string;
}
interface EdgeRow { id: string; type: string; source: string; target: string }
// K6-M5: 统一「已闭窗才算已删」——未来 valid_until 是合法业务时间窗
const windowClosed = (v?: string | null): boolean => {
  if (!v) return false;
  const ts = new Date(v).getTime();
  return Number.isNaN(ts) ? true : ts <= Date.now();
};

interface Row { id: string; type: string; content: string; retracted: boolean; isInferred?: boolean }
interface LogEntry { time: string; text: string }
interface FormField {
  name: string; label: string;
  constraints?: { required?: boolean; one_of?: string[]; pattern?: string };
}

const input: React.CSSProperties = { width: "100%", padding: "6px 9px", border: `1px solid ${demo.borderStrong}`, borderRadius: 4, fontSize: 12, boxSizing: "border-box", color: demo.text, background: demo.surface };

export function InstanceWorkspace() {
  const [tab, setTab] = useState<"list" | "detail" | "log">("list");
  // F2: 类型层词条"看实例"跳转带入的 focusType(完整 URI)——挂载读一次消费一次
  const [focusType] = useState<string | undefined>(() => {
    try { return parseFocusState(window.location.search).focusType; } catch { return undefined; }
  });
  const [kindNames, setKindNames] = useState<Record<string, string>>({});
  const [domainByType, setDomainByType] = useState<Record<string, string>>({});
  const [node, setNode] = useState<InstanceNode | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [edges, setEdges] = useState<EdgeRow[]>([]);
  const [offTypes, setOffTypes] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [message, setMessage] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [types, setTypes] = useState<string[]>([]);
  const [newType, setNewType] = useState("");
  const [newId, setNewId] = useState("");
  const [newContent, setNewContent] = useState("");
  const [template, setTemplate] = useState<FormField[]>([]);
  const [templateValues, setTemplateValues] = useState<Record<string, string>>({});
  const [propsRows, setPropsRows] = useState<Array<[string, string]>>([]);
  const [edgeOpen, setEdgeOpen] = useState(false);
  const [relRecommended, setRelRecommended] = useState<Array<{ name: string; label: string }>>([]);
  const [relOthers, setRelOthers] = useState<Array<{ name: string; label: string }>>([]);
  const [edgeTarget, setEdgeTarget] = useState("");
  const [edgeType, setEdgeType] = useState("");
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [legendOpen, setLegendOpen] = useState(true);
  const [editOpen, setEditOpen] = useState(false);
  const [editRows, setEditRows] = useState<Array<[string, string]>>([]);
  const [edgePropsRows, setEdgePropsRows] = useState<Array<[string, string]>>([]);
  // 类型层词条元数据(关系下拉中文名 · 起点→终点)
  const [classLabels, setClassLabels] = useState<Map<string, string>>(new Map());
  const [relMeta, setRelMeta] = useState<Map<string, { label: string; domain: string; range: string }>>(new Map());
  // K5-断点2: 推理产物可见性开关(默认隐藏;开启后规则回写节点/边显示并带「推理」徽标)
  const [showInferred, setShowInferred] = useState(false);
  // K10-M9: 大图模式提示——静默降级为「锚点 1 跳邻域」不再无感
  const [largeGraphNote, setLargeGraphNote] = useState<string | null>(null);
  const [anchorId, setAnchorId] = useState<string | null>(null);
  // B1 移植:图写回入口 + 实时同步(此前新工作台无 WS、无保存,图改动只在内存)
  const [graphDirty, setGraphDirty] = useState(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");

  const log = useCallback((text: string) => {
    setLogs((ls) => [{ time: new Date().toLocaleTimeString("zh-CN", { hour12: false }), text }, ...ls]);
  }, []);

  const refresh = useCallback(async (id: string) => {
    try {
      const res = await fetch(`/api/instances/node/${encodeURIComponent(id)}`);
      if (!res.ok) { setNode(null); return; }
      const data = (await res.json()) as InstanceNode;
      setNode(data);
      setPropsRows(Object.entries(data.properties ?? {}).filter(([k]) => k !== "content").map(([k, v]) => [k, String(v ?? "")]));
    } catch { setNode(null); }
  }, []);

  // B4: 大图(>500 节点)走服务端子图(锚点=排序首节点,depth=1),小图保持全量
  const SUBGRAPH_THRESHOLD = 500;

  const loadData = useCallback(async (anchorOverride?: string) => {
    const apply = (nodesRaw: Array<Record<string, unknown>>, edgesRaw: Array<Record<string, unknown>>) => {
      const rr: Row[] = [];
      for (const n of nodesRaw) {
        const ty = String(n.type || "");
        if (ty.startsWith("owl:")) continue;
        // K5-断点2: 默认隐藏推理产物;开关开启时显示并在清单带「推理」标记
        if (!showInferred && (n.properties as Record<string, unknown> | undefined)?.inferred) continue;
        rr.push({ id: String(n.id), type: ty, content: String(n.content || n.id), retracted: false,
                  isInferred: !!(n.properties as Record<string, unknown> | undefined)?.inferred });
      }
      setRows(rr);
      setEdges(edgesRaw
        .filter((e) => !windowClosed(e.valid_until as string | undefined) && (showInferred || !((e.properties as Record<string, unknown> | undefined)?.inferred)))
        .map((e) => ({ id: String(e.id), type: String(e.type), source: String(e.source ?? e.source_id), target: String(e.target ?? e.target_id) })));
    };
    try {
      const statsRes = await fetch("/api/graph/stats");
      const stats = statsRes.ok ? await statsRes.json() : null;
      const total = Number(stats?.node_count ?? 0);
      if (total > SUBGRAPH_THRESHOLD) {
        // F1(M9 收尾): 支持换锚——有 override 用 override,否则回退排序首节点(不再静默)
        let anchor = (anchorOverride ?? "").trim();
        if (!anchor) {
          const seed = await fetch("/api/graph/nodes?limit=1");
          anchor = seed.ok ? (await seed.json())?.nodes?.[0]?.id : "";
        }
        if (!anchor) return;
        const res = await fetch(`/api/graph/subgraph?anchor=${encodeURIComponent(anchor)}&depth=1&max_nodes=400`);
        if (!res.ok) return;
        // F1(监察 F 项): setAnchorId 移到成功分支,避免 fetch 失败时"选择器值=新锚但画布仍旧子图"
        setAnchorId(anchor);
        const data = await res.json();
        // K10-M9: 诚实提示(F1: 锚点带本地名 + 提示可换锚)
        const anchorLocal = anchor.split("/").pop()!.split("#").pop()!;
        setLargeGraphNote(`大图模式 · 仅加载锚点「${anchorLocal}」的 1 跳邻域(≤400 节点)——清单与搜索仅覆盖该范围,可用下方锚点选择器换锚,完整图谱请用「深度分析」`);
        apply(data.nodes ?? [], data.edges ?? []);
        return;
      }
      const [nodesRes, edgesRes] = await Promise.all([
        // K8: 实例层回归纯活跃视图;已回收实例统一由左栏「回收站」管理
        fetch("/api/graph/nodes?limit=500"),
        // K6-M2: 默认 limit=100 会静默截断,对齐 KGOverview 的 2000 口径
        fetch("/api/graph/edges?limit=2000"),
      ]);
      if (!nodesRes.ok || !edgesRes.ok) return;
      setLargeGraphNote(null);
      apply((await nodesRes.json()).nodes ?? [], (await edgesRes.json()).edges ?? []);
    } catch { /* noop */ }
  }, [showInferred]);

  const loadTypes = useCallback(async () => {
    try {
      const [statsRes, clsRes, relRes] = await Promise.all([
        fetch("/api/graph/stats"),
        fetch("/api/graph/nodes?type=owl:Class&limit=500"),
        fetch("/api/graph/nodes?type=owl:ObjectProperty&limit=500"),
      ]);
      const data = await statsRes.json();
      const set = new Set<string>(Object.keys(data.node_types ?? {}).filter((t: string) => !t.startsWith("owl:")));
      const cLabels = new Map<string, string>();
      if (clsRes.ok) {
        const cls = await clsRes.json();
        const domains: Record<string, string> = {};
        for (const n of cls.nodes ?? []) {
          const local = String(n.id).split("/").pop()!.split("#").pop()!;
          const cn = String(n.content || local);
          const paren = /\(([^)]+)\)\s*$/.exec(cn);
          const name = paren ? paren[1] : local; // content 形如「批次(Lot)」→ 取括号内 localName
          if (name && !name.startsWith("owl:")) set.add(name);
          cLabels.set(local, cn.replace(/\s*\([^)]*\)\s*$/, "") || local);
          // K5-5: 采集类词条的 meta_domain,新建类型下拉按种类分组
          domains[local] = String((n.properties as Record<string, unknown> | undefined)?.meta_domain ?? "");
        }
        setDomainByType(domains);
      }
      const kindsRes = await fetch("/api/meta/kinds?scope=taxonomy");
      if (kindsRes.ok) {
        const kindList = (await kindsRes.json()) as Array<{ key: string; name: string }>;
        setKindNames(Object.fromEntries(kindList.map((k) => [k.key, k.name])));
      }
      const rMeta = new Map<string, { label: string; domain: string; range: string }>();
      if (relRes.ok) {
        const rels = await relRes.json();
        for (const n of rels.nodes ?? []) {
          const local = String(n.id).split("/").pop()!.split("#").pop()!;
          const p = n.properties ?? {};
          rMeta.set(local, {
            label: String(p["rdfs:label"] || local),
            domain: String(p.domain ?? "").split("/").pop()!.split("#").pop()!,
            range: String(p.range ?? "").split("/").pop()!.split("#").pop()!,
          });
        }
      }
      setTypes([...set].sort());
      setClassLabels(cLabels);
      setRelMeta(rMeta);
    } catch { /* noop */ }
  }, []);
  useEffect(() => { if (showCreate && !types.length) loadTypes(); }, [showCreate, types, loadTypes]);
  useEffect(() => { loadData(); loadTypes(); }, [loadData, loadTypes]);

  // F2: focusType 消费(容错:类型不存在则丢弃参数,保持全量视图;消费一次刷新不复活)
  useEffect(() => {
    if (!focusType || !types.length) return;
    const local = focusType.split("/").pop()!.split("#").pop()!;
    if (!types.includes(local)) { consumeFocusParam("focusType"); return; }
    setNewType((cur) => cur || local);
    setOffTypes(new Set(types.filter((t) => t !== local)));
    consumeFocusParam("focusType");
  }, [focusType, types]);

  useEffect(() => {
    if (!newType) { setTemplate([]); setTemplateValues({}); return; }
    let alive = true;
    fetch(`/api/instances/form/${encodeURIComponent(newType)}`)
      .then((r) => (r.ok ? r.json() : { fields: [] }))
      .then((d: { fields?: FormField[] }) => {
        if (alive) { setTemplate(d.fields ?? []); setTemplateValues({}); }
      })
      .catch(() => { if (alive) setTemplate([]); });
    return () => { alive = false; };
  }, [newType]);

  const run = useCallback(async (fn: () => Promise<void>) => {
    setMessage("");
    try { await fn(); loadData(); setGraphDirty(true); }
    catch (error) { setMessage(String(error)); }
  }, [loadData]);

  // B1 移植:graph_mutation 广播 → 重拉列表(服务端过滤墓碑,软删不复活)+ 置脏
  useEffect(() => {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${protocol}//${window.location.host}/ws/graph-updates`);
    socket.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);
        if (message.event !== "graph_mutation") return;
        setGraphDirty(true);
        void loadData();
      } catch { /* noop */ }
    };
    return () => socket.close();
  }, [loadData]);

  const handleSaveGraph = useCallback(async () => {
    setSaveState("saving");
    try {
      const res = await fetch("/api/graph/save", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
      });
      const data = await res.json();
      if (!res.ok) throw new Error(String(data.detail ?? res.status));
      setGraphDirty(false);
      setSaveState("saved");
      log(`图谱已保存:${data.path}(${data.node_count} 节点 / ${data.edge_count} 边)`);
      window.setTimeout(() => setSaveState((s) => (s === "saved" ? "idle" : s)), 3000);
    } catch (error) {
      setSaveState("error");
      log(`保存失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [log]);

  // R1: 自动落盘 —— 置脏后静默 8 秒自动写回;失败不自动重试,手动按钮即重试
  useEffect(() => {
    if (!graphDirty) return;
    const timer = window.setTimeout(() => { void handleSaveGraph(); }, 8000);
    return () => window.clearTimeout(timer);
  }, [graphDirty, handleSaveGraph]);

  const create = useCallback(() => run(async () => {
    const missing = template.filter((f) => f.constraints?.required && !(templateValues[f.name] ?? "").trim());
    if (missing.length) throw new Error(`必填字段未填: ${missing.map((f) => f.label).join("、")}`);
    for (const f of template) {
      const v = (templateValues[f.name] ?? "").trim();
      if (v && f.constraints?.pattern) {
        let re: RegExp;
        try { re = new RegExp(f.constraints.pattern); }
        catch { throw new Error(`字段 ${f.label} 的 pattern 非法: ${f.constraints.pattern}`); }
        if (!re.test(v)) throw new Error(`字段 ${f.label} 不匹配格式 ${f.constraints.pattern}`);
      }
    }
    const properties: Record<string, string> = Object.fromEntries(propsRows.filter(([k]) => k).map(([k, v]) => [k, v]));
    for (const f of template) {
      const v = (templateValues[f.name] ?? "").trim();
      if (v) properties[f.name] = v;
    }
    const res = await fetch("/api/instances/node", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: newType, id: newId || undefined, content: newContent || undefined, properties }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`创建 ${newType}「${newContent || data.id}」(${data.id})`);
    setMessage(`已创建 ${data.id}`);
    setNewId(""); setNewContent(""); setPropsRows([]); setTemplateValues({});
    setShowCreate(false);
    await refresh(data.id);
    setTab("detail");
  }), [template, templateValues, newType, newId, newContent, propsRows, run, refresh, log]);

  const update = useCallback(() => run(async () => {
    if (!node) return;
    const properties = Object.fromEntries(editRows.filter(([k]) => k).map(([k, v]) => [k, v]));
    const res = await fetch(`/api/instances/node/${encodeURIComponent(node.id)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ properties, expected_revision: node.revision }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`更新属性 ${node.id}(${Object.keys(properties).length} 个)`);
    setMessage("属性已保存");
    setEditOpen(false);
    await refresh(node.id);
  }), [node, editRows, run, refresh, log]);

  const openEdgeModal = useCallback(() => {
    if (!node) return;
    setEdgeOpen(true); setEdgeTarget(""); setEdgeType("");
    // 类型层词条(relMeta)直接构建:domain 命中本对象类型优先(demo 同款)
    const rec: Array<{ name: string; label: string }> = [];
    const others: Array<{ name: string; label: string }> = [];
    for (const [name, meta] of relMeta) {
      const opt = { name, label: meta.label };
      if (meta.domain === node.type) rec.push(opt); else others.push(opt);
    }
    setRelRecommended(rec); setRelOthers(others);
    if (rec.length) setEdgeType(rec[0].name);
    // eslint-disable-next-line no-console
  }, [node, relMeta]);

  const connect = useCallback(() => run(async () => {
    if (!node) return;
    const res = await fetch("/api/instances/edge", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_id: node.id, target_id: edgeTarget, edge_type: edgeType || "related_to",
        properties: Object.fromEntries(edgePropsRows.filter(([k]) => k).map(([k, v]) => [k, v])),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`建立关系 ${node.id} —${edgeType}→ ${edgeTarget}`);
    setMessage(`已连接 ${node.id} → ${edgeTarget}`);
    setEdgeOpen(false); setEdgeTarget("");
  }), [node, edgeTarget, edgeType, edgePropsRows, run, log]);

  const retract = useCallback(() => run(async () => {
    if (!node) return;
    if (!window.confirm(`回收(软删)${node.content || node.id}?`)) return;
    const res = await fetch(`/api/instances/node/${encodeURIComponent(node.id)}/retract`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "admin UI" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`回收(软删)${node.id}`);
    setMessage("已进回收站(软删)——左栏「回收站」可恢复");
    setNode(null); setTab("list");
  }), [node, run, log]);



  const deleteRelation = useCallback((rel: EdgeRow) => {
    if (!window.confirm(`删除关系 ${rel.type}?进入回收站(软删)。`)) return;
    void run(async () => {
      const res = await fetch(`/api/instances/edge/${encodeURIComponent(rel.id)}/retract`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "admin UI" }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`删除关系 ${rel.type} → 回收站`);
      setMessage("关系已删除(软删)");
    });
  }, [run, log]);

  const graphInsts: GraphInst[] = useMemo(() => rows
    .filter((r) => !offTypes.has(r.type))
    .map((r) => ({ id: r.id, type: r.type, content: r.content, retracted: r.retracted })), [rows, offTypes]);
  const graphEdges: GraphEdge[] = useMemo(() => {
    const ids = new Set(graphInsts.map((i) => i.id));
    return edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  }, [edges, graphInsts]);

  const typeCounts = useMemo(() => {
    const c = new Map<string, number>();
    for (const r of rows) c.set(r.type, (c.get(r.type) ?? 0) + 1);
    return [...c.entries()].sort((a, b) => b[1] - a[1]);
  }, [rows]);
  const visCount = useMemo(() => {
    const c = new Map<string, number>();
    for (const i of graphInsts) c.set(i.type, (c.get(i.type) ?? 0) + 1);
    return c;
  }, [graphInsts]);

  const toggleType = (t: string): void => {
    setOffTypes((s) => { const n = new Set(s); n.has(t) ? n.delete(t) : n.add(t); return n; });
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows
      .filter((r) => !q || r.id.toLowerCase().includes(q) || r.content.toLowerCase().includes(q) || r.type.toLowerCase().includes(q))
      .filter((r) => !offTypes.has(r.type) || r.retracted);
  }, [rows, search, offTypes]);

  const nodeRelations = useMemo(() => {
    if (!node) return [];
    return edges.filter((e) => e.source === node.id || e.target === node.id);
  }, [edges, node]);
  const selectedEdge = useMemo(() => (selectedEdgeId ? edges.find((e) => e.id === selectedEdgeId) ?? null : null), [edges, selectedEdgeId]);

  const selectNode = useCallback((id: string) => {
    setSelectedEdgeId(null);
    const row = rows.find((r) => r.id === id);
    if (!row) return;
    refresh(id);
    setTab("detail");
  }, [rows, refresh]);

  const selectedEdgeRow = useMemo(() => {
    if (!selectedEdge || !node) return null;
    return nodeRelations.find((r) => r.id === selectedEdge.id) ?? null;
  }, [selectedEdge, nodeRelations, node]);

  return (
    <div style={{ display: "flex", height: "100%", minHeight: 0, gap: 12, background: demo.pageBg, overflow: "hidden", padding: "12px 12px 12px 12px" }}>
      {/* 中:说明横幅 + 图谱(过滤/说明浮层置于画布上,不占空间) */}
      <div style={{ flex: 1, minHeight: 460, display: "flex", flexDirection: "column", gap: 11 }}>
        <div style={{ ...section, flexShrink: 0, display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ ...mutedText, color: "#33507e", flex: 1 }}>
            实例层全局视图 · 点节点展开它的关系 · 类型胶囊按类型收缩。调查就是这样顺着一条条关系查下去的:事件牵出批次,批次牵出窗口规则、过站留痕和机台,查完再拿这个案例去匹配历史上同类的问题。
          </div>
          <button
            onClick={() => void handleSaveGraph()}
            disabled={saveState === "saving"}
            title={graphDirty ? "有未保存改动,点击写回来源文件" : "把当前图谱原子写回来源文件"}
            style={{ ...btnBase, flexShrink: 0, color: saveState === "error" ? demo.red : demo.accent, borderColor: demo.accent, background: graphDirty ? demo.accentSoft : "transparent", whiteSpace: "nowrap" }}
          >
            {saveState === "saving" ? "保存中…" : saveState === "saved" ? "已保存 ✓" : saveState === "error" ? "保存失败,重试" : graphDirty ? "保存改动 ●" : "保存图谱"}
          </button>
        </div>
        <div style={{ flex: 1, minHeight: 0, position: "relative", overflow: "hidden", borderRadius: 10 }}>
          <InstGraphD3
            instances={graphInsts}
            edges={graphEdges}
            hiddenTypes={offTypes}
            selectedId={node?.id ?? null}
            selectedEdgeId={selectedEdgeId}
            onSelect={(id) => { setSelectedEdgeId(null); selectNode(id); }}
            onSelectEdge={(eid) => { setSelectedEdgeId(eid); setTab("detail"); }}
            onBlankClick={() => { setNode(null); setSelectedEdgeId(null); }}
          />
          <div style={{ position: "absolute", left: 14, top: 14, display: "flex", flexDirection: "column", gap: 10, maxWidth: 260 }}>
            {largeGraphNote && (
              <div style={{ ...section, padding: "8px 11px", borderColor: "#e8d5b5", background: "#fdf6e9" }}>
                <b style={{ fontSize: 11.5, color: "#b45309" }}>⚠ 大图模式</b>
                <div style={{ fontSize: 10.5, color: demo.muted, marginTop: 3 }}>{largeGraphNote}</div>
                {rows.length > 0 && (
                  <select
                    value={anchorId ?? ""}
                    onChange={(e) => loadData(e.target.value)}
                    aria-label="切换子图锚点"
                    style={{ width: "100%", marginTop: 6, padding: "3px 6px", borderRadius: 6, border: "1px solid #e8d5b5", background: "#fff", color: demo.title, fontSize: 11, cursor: "pointer" }}
                  >
                    {rows.map((r) => (
                      <option key={r.id} value={r.id}>{r.content.slice(0, 24)}</option>
                    ))}
                  </select>
                )}
              </div>
            )}
            <div style={{ ...section, padding: "9px 11px" }}>
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                <b style={{ fontSize: 12.5, color: demo.title }} title="点类型收起/展开">实例过滤</b>
                <span
                  style={{ border: `1px solid ${showInferred ? "#7a4fb3" : demo.borderStrong}`, background: showInferred ? "#f3ecfc" : demo.stripBg, color: showInferred ? "#7a4fb3" : demo.muted, borderRadius: 12, padding: "2px 9px", fontSize: 10.5, cursor: "pointer", whiteSpace: "nowrap", flexShrink: 0 }}
                  onClick={() => setShowInferred((v) => !v)}
                  title="规则评估回写的告警/推理产物(默认隐藏)">
                  {showInferred ? "◉" : "○"} 推理产物
                </span>
              </div>
              <div style={{ display: "flex", flexWrap: "wrap", gap: 5, marginTop: 7 }}>
                {typeCounts.map(([t, c]) => (
                  <span key={t}
                    style={{ border: `1px solid ${offTypes.has(t) ? demo.borderStrong : demo.accent}`, background: offTypes.has(t) ? demo.stripBg : demo.accentSoft, color: offTypes.has(t) ? demo.muted : demo.accent, borderRadius: 12, padding: "2px 9px", fontSize: 10.5, cursor: "pointer" }}
                    onClick={() => toggleType(t)}>
                    {t} {(visCount.get(t) ?? 0)}/{c}
                  </span>
                ))}
              </div>
            </div>
            <div style={{ ...section, padding: "9px 11px" }}>
              <b style={{ fontSize: 12.5, color: demo.title }}>操作说明</b>
              <div style={{ ...mutedText, marginTop: 4 }}>新建业务对象 → 连关系 → 改属性 → 删除(进回收站)。所有操作写入图谱文件(保存端点持久化)。</div>
            </div>
          </div>
          <div style={{ position: "absolute", left: 14, bottom: 12, background: "rgba(255,255,255,.94)", border: `1px solid ${demo.borderStrong}`, borderRadius: 8, padding: "7px 11px", fontSize: 11, color: demo.muted, maxWidth: 220, maxHeight: 180, overflow: "auto" }}>
            <div style={{ fontWeight: 700, cursor: "pointer", userSelect: "none" }} onClick={() => setLegendOpen((v) => !v)}>图例 {legendOpen ? "▾" : "▸"}</div>
            {legendOpen && typeCounts.slice(0, 8).map(([t]) => (
              <div key={t} style={{ display: "flex", alignItems: "center", gap: 6, padding: "1.5px 0" }}>
                <span style={dot(instColor(t))} />{INST_CN[t] ?? t} {t}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 右:三段(业务对象/详情/日志) */}
      <div style={{ width: "clamp(320px, 28vw, 400px)", flexShrink: 0, display: "flex", flexDirection: "column", minHeight: 0 }}>
        <div style={{ ...section, flex: 1, minHeight: 0, display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 9, flexShrink: 0 }}>
            <button style={rtab(tab === "list")} onClick={() => setTab("list")}>业务对象</button>
            <button style={rtab(tab === "detail")} onClick={() => setTab("detail")}>详情</button>
            <button style={rtab(tab === "log")} onClick={() => setTab("log")}>日志</button>
            <span style={{ flex: 1 }} />
            <button style={btnPrimary} onClick={() => { setNewType(types[0] ?? ""); setNewId(""); setNewContent(""); setPropsRows([["状态", "RUNNING"]]); setTemplateValues({}); setShowCreate(true); }}>+ 新建业务对象</button>
          </div>

          <input style={{ ...input, marginBottom: 6, flexShrink: 0 }} placeholder="搜索" value={search} onChange={(e) => setSearch(e.target.value)} />

          <div style={{ flex: 1, minHeight: 0, overflow: "auto", paddingRight: 6, scrollbarWidth: "thin", scrollbarColor: "#a9bee2 #eef3fb" }}>
            {tab === "list" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                {filtered.length === 0 && <div style={mutedText}>暂无业务对象。</div>}
                {filtered.map((i) => (
                  <div key={i.id}
                    style={{ display: "flex", gap: 6, padding: "7px 9px", border: `1px solid ${node?.id === i.id ? demo.accent : demo.border}`, borderRadius: 8, cursor: "pointer", background: demo.panelBg }}
                    onClick={() => { refresh(i.id); setTab("detail"); setSelectedEdgeId(null); }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <span style={dot(instColor(i.type))} />
                        <span style={{ fontSize: 11.5, color: demo.title }}>{i.content}</span>
                        {i.retracted && <span style={{ fontSize: 10, color: demo.red, border: "1px solid #f3c2c8", borderRadius: 999, padding: "0 6px" }}>已回收</span>}
                        {i.isInferred && <span style={{ fontSize: 10, color: "#7a4fb3", border: "1px solid #d9c2ee", borderRadius: 999, padding: "0 6px" }}>推理</span>}
                      </div>
                      <div style={{ fontSize: 10.5, color: demo.muted, marginTop: 2, paddingLeft: 15 }}>{i.type} · {i.id}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {tab === "detail" && (!node ? (
              <div style={mutedText}>点击图或列表开始。</div>
            ) : selectedEdgeRow ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <b style={{ fontSize: 13, color: demo.title }}>{selectedEdgeRow.type}</b>
                <div style={mutedText}>业务关系 · {selectedEdgeRow.id.slice(0, 16)}…</div>
                <div style={kvGrid}>
                  <b>方向</b>
                  <span style={{ color: demo.textStrong }}>
                    {rows.find((r) => r.id === selectedEdgeRow.source)?.content ?? selectedEdgeRow.source} → {rows.find((r) => r.id === selectedEdgeRow.target)?.content ?? selectedEdgeRow.target}
                  </span>
                </div>
                <div style={{ display: "flex", gap: 6 }}>
                  <button style={btnDanger} onClick={() => { deleteRelation(selectedEdgeRow); setSelectedEdgeId(null); }}>删除关系</button>
                </div>
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                  <span style={dot(instColor(node.type))} />
                  <b style={{ fontSize: 14, color: demo.title }}>{node.content || node.id}</b>
                </div>
                <div style={mutedText}>{node.type} · {node.id}</div>
                <div style={kvGrid}>
                  {Object.entries(node.properties ?? {}).filter(([k]) => k !== "content").map(([k, v]) => (
                    <span key={k} style={{ display: "contents" }}>
                      <b>{k}</b>
                      <span style={{ color: demo.textStrong }}>{String(v ?? "")}</span>
                    </span>
                  ))}
                </div>
                <div style={{ display: "flex", gap: 7, flexWrap: "wrap" }}>
                  <button style={btnBase} onClick={() => { setEditRows(Object.entries(node.properties ?? {}).filter(([k]) => k !== "content").map(([k, v]) => [k, String(v ?? "")])); setEditOpen(true); }}>编辑属性</button>
                  <button style={{ ...btnBase, color: "#0672ff", borderColor: "#9fd6c8" }} onClick={openEdgeModal}>连接关系 →</button>
                  <button style={btnDanger} onClick={retract}>删除对象</button>
                </div>
                <div style={{ borderTop: "1px solid #dcecff", paddingTop: 8 }}>
                  <div style={{ fontSize: 10.5, color: "#8296b8", fontWeight: 700, letterSpacing: 1 }}>关系 · {nodeRelations.length}(点击查看/删除)</div>
                  {nodeRelations.length === 0 && <div style={{ fontSize: 11.5, color: "#8296b8", marginTop: 4 }}>无。</div>}
                  {nodeRelations.map((rel) => {
                    const outgoing = rel.source === node.id;
                    const otherId = outgoing ? rel.target : rel.source;
                    const other = rows.find((i) => i.id === otherId);
                    return (
                      <div key={rel.id}
                        style={{ marginTop: 4, padding: "5px 8px", border: "1px solid #cfe2ff", borderRadius: 7, background: "#f7faff", cursor: "pointer", fontSize: 11, color: "#33507e" }}
                        onClick={() => setSelectedEdgeId(rel.id)}>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span style={dot(instColor(other?.type ?? ""))} />
                          <b>{rel.type}</b>
                          <span>{outgoing ? "→" : "←"}</span>
                          <span>{other?.content ?? otherId}</span>
                        </div>
                        <div style={{ fontSize: 10, color: "#8296b8", marginTop: 2 }}>点击查看/删除</div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}

            {tab === "log" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                {logs.length === 0 && <div style={mutedText}>本会话暂无操作。</div>}
                {logs.map((l, i) => (
                  <div key={i} style={logItem}>
                    <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                      <span style={dot(demo.accent)} />
                      <span style={{ fontSize: 10.5, color: "#8296b8" }}>{l.time}</span>
                    </div>
                    <div style={{ color: "#33507e", marginTop: 2 }}>{l.text}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {message && <div style={{ marginTop: 8, fontSize: 11.5, flexShrink: 0, color: message.startsWith("已") || message.startsWith("属性") || message.startsWith("关系") ? demo.green : demo.red, wordBreak: "break-all" }}>{message}</div>}
        </div>
      </div>

      {/* 新建业务对象弹窗(demo 同款) */}
      {showCreate && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setShowCreate(false)}>
          <div style={{ width: 620, background: "#fff", borderRadius: 10, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: "18px 22px", display: "flex", flexDirection: "column", gap: 10 }}
            onClick={(e) => e.stopPropagation()}>
            <b style={{ fontSize: 14, color: demo.title }}>新建业务对象(实例层)</b>
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11.5, color: demo.muted }}>
              业务对象类型(来自类型层)
              <select style={input} value={newType} onChange={(e) => setNewType(e.target.value)}>
                <option value="">— 选择 —</option>
                {(() => {
                  // K5-5: 类型下拉按 meta_domain 分组(种类名标注,无种类归「未分组」)
                  const groups = new Map<string, string[]>();
                  for (const t of types) {
                    const k = domainByType[t] ?? "";
                    const arr = groups.get(k) ?? [];
                    arr.push(t);
                    groups.set(k, arr);
                  }
                  return [...groups.entries()].map(([k, items]) => (
                    <optgroup key={k || "_none"} label={k ? (kindNames[k] ?? k) : "未分组"}>
                      {items.map((t) => <option key={t} value={t}>{t}</option>)}
                    </optgroup>
                  ));
                })()}
              </select>
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11.5, color: demo.muted }}>
              对象 ID(留空自动生成)
              <input style={input} placeholder="如 L200 / E901" value={newId} onChange={(e) => setNewId(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11.5, color: demo.muted }}>
              名称
              <input style={input} placeholder="如 演示批次" value={newContent} onChange={(e) => setNewContent(e.target.value)} />
            </label>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <div style={{ fontSize: 12, color: demo.muted }}>业务属性</div>
              {propsRows.map(([k, v], i) => (
                <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <input style={{ ...input, flex: 1 }} value={k} placeholder="属性名"
                    onChange={(e) => setPropsRows((rows) => rows.map((rr, j) => (j === i ? [e.target.value, rr[1]] : rr)))} />
                  <input style={{ ...input, flex: 1 }} value={v} placeholder="值"
                    onChange={(e) => setPropsRows((rows) => rows.map((rr, j) => (j === i ? [rr[0], e.target.value] : rr)))} />
                  <button onClick={() => setPropsRows((rows) => rows.filter((_, j) => j !== i))}
                    style={{ border: "none", color: demo.red, background: "transparent", cursor: "pointer" }}>×</button>
                </div>
              ))}
              <div><button style={btnGhost} onClick={() => setPropsRows((p) => [...p, ["", ""]])}>＋ 加字段</button></div>
            </div>
            {template.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: 8, border: `1px dashed ${demo.borderStrong}`, borderRadius: 8 }}>
                {template.map((f) => (
                  <label key={f.name} style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                    <span style={{ fontSize: 11, color: demo.muted }}>{f.label}{f.constraints?.required ? " *" : ""}</span>
                    {f.constraints?.one_of ? (
                      <select style={input} value={templateValues[f.name] ?? ""} onChange={(e) => setTemplateValues((tv) => ({ ...tv, [f.name]: e.target.value }))}>
                        <option value="">选择…</option>
                        {f.constraints!.one_of!.map((o) => <option key={o} value={o}>{o}</option>)}
                      </select>
                    ) : (
                      <input style={input}
                        placeholder={f.constraints?.pattern ? `格式: ${f.constraints.pattern}` : ""}
                        value={templateValues[f.name] ?? ""}
                        onChange={(e) => setTemplateValues((tv) => ({ ...tv, [f.name]: e.target.value }))} />
                    )}
                  </label>
                ))}
                <span style={{ fontSize: 10.5, color: "#8296b8" }}>带 * 为必填;以上字段来自本体约束模具,其余属性自由填写</span>
              </div>
            )}
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
              <button style={btnGhost} onClick={() => setShowCreate(false)}>取消</button>
              <button style={btnPrimary} disabled={!newType} onClick={create}>创建</button>
            </div>
          </div>
        </div>
      )}

      {/* 编辑属性弹窗(demo 同款) */}
      {editOpen && node && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setEditOpen(false)}>
          <div style={{ width: 620, background: "#fff", borderRadius: 10, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: "18px 22px", display: "flex", flexDirection: "column", gap: 10 }}
            onClick={(e) => e.stopPropagation()}>
            <b style={{ fontSize: 14, color: demo.title }}>编辑属性 · {node.id}</b>
            {editRows.map(([k, v], i) => (
              <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <input style={{ ...input, flex: 1 }} value={k} placeholder="属性名"
                  onChange={(e) => setEditRows((rows) => rows.map((rr, j) => (j === i ? [e.target.value, rr[1]] : rr)))} />
                <input style={{ ...input, flex: 1 }} value={v} placeholder="值"
                  onChange={(e) => setEditRows((rows) => rows.map((rr, j) => (j === i ? [rr[0], e.target.value] : rr)))} />
                <button onClick={() => setEditRows((rows) => rows.filter((_, j) => j !== i))}
                  style={{ border: "none", color: demo.red, background: "transparent", cursor: "pointer" }}>×</button>
              </div>
            ))}
            <div><button style={btnGhost} onClick={() => setEditRows((rows) => [...rows, ["", ""]])}>＋ 加字段</button></div>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
              <button style={btnGhost} onClick={() => setEditOpen(false)}>取消</button>
              <button style={btnPrimary} onClick={update}>保存</button>
            </div>
          </div>
        </div>
      )}

      {/* 新建关系弹窗 */}
      {edgeOpen && node && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setEdgeOpen(false)}>
          <div style={{ width: 380, background: "#fff", borderRadius: 10, border: `1px solid ${demo.borderStrong}`, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: 14, display: "flex", flexDirection: "column", gap: 8 }}
            onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <b style={{ flex: 1, fontSize: 13 }}>新建关系(起点:{node.content || node.id})</b>
              <button onClick={() => setEdgeOpen(false)} style={{ border: "none", background: "transparent", cursor: "pointer", display: "flex" }}>×</button>
            </div>
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11, color: demo.muted }}>
              关系类型(类型层词条,按本对象类型优先)
              <select style={input} value={edgeType} onChange={(e) => setEdgeType(e.target.value)}>
                {relRecommended.length > 0 && (
                  <optgroup label={`推荐 · ${node.type} 的本体关系`}>
                    {relRecommended.map((r) => {
                      const meta = relMeta.get(r.name);
                      return <option key={r.name} value={r.name}>{r.label} · {meta?.domain ?? "?"}→{meta?.range ?? "?"}</option>;
                    })}
                  </optgroup>
                )}
                {relOthers.length > 0 && (
                  <optgroup label="其他本体关系">
                    {relOthers.map((r) => {
                      const meta = relMeta.get(r.name);
                      return <option key={r.name} value={r.name}>{meta ? `${meta.label} · ${meta.domain}→${meta.range}` : r.name}</option>;
                    })}
                  </optgroup>
                )}
                {!relRecommended.length && !relOthers.length && <option value="related_to">related_to</option>}
              </select>
            </label>
            {(() => {
              const meta = relMeta.get(edgeType);
              const dLabel = meta ? (classLabels.get(meta.domain) || meta.domain) : "";
              const rLabel = meta ? (classLabels.get(meta.range) || meta.range) : "";
              const relLabel = relRecommended.concat(relOthers).find((r) => r.name === edgeType)?.label ?? edgeType;
              return (
                <div style={{ fontSize: 11.5, color: "#0672ff", background: "#f7faff", border: "1px solid #cfe2ff", borderRadius: 6, padding: "6px 8px" }}>
                  读作:{dLabel} — {relLabel} → {rLabel}
                </div>
              );
            })()}
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11, color: demo.muted }}>
              目标对象(输入 ID / 名称搜索,从提示中选中)
              <input style={input} placeholder="如 DEMO-A-20261123 / EQ-QCK01" list="igd-target-list" value={edgeTarget} onChange={(e) => setEdgeTarget(e.target.value)} />
              <datalist id="igd-target-list">
                {rows.filter((i) => i.id !== node.id).map((i) => <option key={i.id} value={i.id}>{i.content}({i.type})</option>)}
              </datalist>
            </label>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <div style={{ fontSize: 12, color: demo.muted }}>边属性(可选)</div>
              {edgePropsRows.map(([k, v], i) => (
                <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <input style={{ ...input, flex: 1 }} value={k} placeholder="属性名"
                    onChange={(e) => setEdgePropsRows((rows) => rows.map((rr, j) => (j === i ? [e.target.value, rr[1]] : rr)))} />
                  <input style={{ ...input, flex: 1 }} value={v} placeholder="值"
                    onChange={(e) => setEdgePropsRows((rows) => rows.map((rr, j) => (j === i ? [rr[0], e.target.value] : rr)))} />
                  <button onClick={() => setEdgePropsRows((rows) => rows.filter((_, j) => j !== i))}
                    style={{ border: "none", color: demo.red, background: "transparent", cursor: "pointer" }}>×</button>
                </div>
              ))}
              <div><button style={btnGhost} onClick={() => setEdgePropsRows((rows) => [...rows, ["", ""]])}>＋ 加字段</button></div>
            </div>
            <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
              <button style={btnGhost} onClick={() => { setEdgeOpen(false); setEdgePropsRows([]); }}>取消</button>
              <button style={{ ...btnPrimary, background: "#0672ff", borderColor: "#0672ff" }} disabled={!edgeTarget || !edgeType} onClick={connect}>创建</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
