import { useCallback, useEffect, useMemo, useState } from "react";
import { X } from "lucide-react";

/**
 * P1-UI / P2-UI: 实例管理抽屉 —— demo 三段式(清单/详情/日志)的 semantica 落地。
 * - 清单:图上非 owl: 节点(软删带「已回收」标记),点选进详情
 * - 详情:属性编辑 / 回收 / 彻底删除 + 新建关系弹窗(本体关系优先排序 + 读作提示)
 * - 创建表单由 /api/instances/form/{type} 约束模板渲染(one_of 下拉/required/pattern)
 * 后端契约见 scripts/test_p1_instances.py、test_p1_form.py、test_p3_kinds.py。
 */

interface InstanceNode {
  id: string;
  type: string;
  content: string;
  properties: Record<string, unknown>;
  revision: string;
}

/** GET /api/instances/form/{type} — 元层约束模具渲染出的字段模板 */
interface FormField {
  uri: string;
  name: string;
  label: string;
  kind: "object" | "data";
  range?: string;
  constraints?: {
    required?: boolean;
    one_of?: string[];
    pattern?: string;
    min_count?: number;
    max_count?: number;
  };
}

interface InstanceRow {
  id: string;
  type: string;
  content: string;
  retracted: boolean;
}

interface RelOption {
  name: string;
  label: string;
}

interface LogEntry {
  time: string;
  text: string;
}

interface EdgeRow {
  id: string;
  type: string;
  source: string;
  target: string;
}

const field: React.CSSProperties = { width: "100%", padding: "6px 9px", border: "1px solid #cfe2ff", borderRadius: 4, fontSize: 12, boxSizing: "border-box", color: "#19375b", background: "#fff" };
const btn: React.CSSProperties = { padding: "7px 12px", borderRadius: 4, border: "1px solid #0672ff", background: "#0672ff", color: "#fff", fontSize: 12, fontWeight: 700, cursor: "pointer" };
const btnGhost: React.CSSProperties = { padding: "7px 12px", borderRadius: 4, border: "1px solid #cfe2ff", background: "#fff", color: "#163d75", fontSize: 12, fontWeight: 600, cursor: "pointer" };
const btnDanger: React.CSSProperties = { ...btnGhost, color: "#d92d3f", border: "1px solid #f3c2c8" };
const rowStyle: React.CSSProperties = { display: "flex", gap: 6, alignItems: "center" };
const tabBtn = (active: boolean): React.CSSProperties => ({
  padding: "4px 13px", borderRadius: 7, border: "1px solid " + (active ? "#0672ff" : "#cfe2ff"),
  background: active ? "#e9f3ff" : "#f4f8fd", color: active ? "#0672ff" : "#6780a5",
  fontSize: 11.5, fontWeight: 700, cursor: "pointer",
});

export function InstanceAdminDrawer({ nodeId, onMutated }: { nodeId: string | null; onMutated: () => void }) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"list" | "detail" | "log">("list");
  const [node, setNode] = useState<InstanceNode | null>(null);
  const [types, setTypes] = useState<string[]>([]);
  const [instances, setInstances] = useState<InstanceRow[]>([]);
  const [edges, setEdges] = useState<EdgeRow[]>([]);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [newType, setNewType] = useState("");
  const [newId, setNewId] = useState("");
  const [newContent, setNewContent] = useState("");
  const [template, setTemplate] = useState<FormField[]>([]);
  const [templateValues, setTemplateValues] = useState<Record<string, string>>({});
  const [props, setProps] = useState<Array<[string, string]>>([]);
  // 新建关系弹窗
  const [edgeOpen, setEdgeOpen] = useState(false);
  const [relRecommended, setRelRecommended] = useState<RelOption[]>([]);
  const [relOthers, setRelOthers] = useState<RelOption[]>([]);
  const [edgeTarget, setEdgeTarget] = useState("");
  const [edgeType, setEdgeType] = useState("");
  const [message, setMessage] = useState("");

  const log = useCallback((text: string) => {
    setLogs((ls) => [{ time: new Date().toLocaleTimeString("zh-CN", { hour12: false }), text }, ...ls]);
  }, []);

  const refresh = useCallback(async (id: string) => {
    try {
      const res = await fetch(`/api/instances/node/${encodeURIComponent(id)}`);
      if (!res.ok) { setNode(null); return; }
      const data = (await res.json()) as InstanceNode;
      setNode(data);
      const entries = Object.entries(data.properties ?? {}).filter(([k]) => k !== "content");
      setProps(entries.map(([k, v]) => [k, String(v ?? "")]));
    } catch { setNode(null); }
  }, []);

  useEffect(() => {
    if (nodeId) { refresh(nodeId); setTab("detail"); setShowCreate(false); }
    else setNode(null);
  }, [nodeId, refresh]);

  const loadTypes = useCallback(async () => {
    try {
      // 已有实例的类型(graph/stats)+ 已发布但尚无实例的类(owl:Class 节点)
      // —— 否则元层刚发布的类在创建表单里选不到,三步流程断在最后一步
      const [statsRes, clsRes] = await Promise.all([
        fetch("/api/graph/stats"),
        fetch("/api/graph/nodes?type=owl:Class&limit=500"),
      ]);
      const data = await statsRes.json();
      const set = new Set<string>(Object.keys(data.node_types ?? {}).filter((t: string) => !t.startsWith("owl:")));
      if (clsRes.ok) {
        const cls = await clsRes.json();
        for (const n of cls.nodes ?? []) {
          const name = String(n.content || n.id).split("/").pop()!.split("#").pop()!;
          if (name && !name.startsWith("owl:")) set.add(name);
        }
      }
      setTypes([...set].sort());
    } catch { /* noop */ }
  }, []);
  useEffect(() => { if (open && !node) loadTypes(); }, [open, node, loadTypes]);

  const loadInstances = useCallback(async () => {
    try {
      const res = await fetch("/api/graph/nodes?limit=500");
      if (!res.ok) return;
      const data = await res.json();
      const rows: InstanceRow[] = [];
      for (const n of data.nodes ?? []) {
        const t = String(n.type || "");
        if (t.startsWith("owl:")) continue;
        rows.push({ id: String(n.id), type: t, content: String(n.content || n.id), retracted: !!n.valid_until });
      }
      setInstances(rows);
    } catch { /* noop */ }
  }, []);
  useEffect(() => { if (open) loadInstances(); }, [open, loadInstances]);

  const loadEdges = useCallback(async () => {
    try {
      const res = await fetch("/api/graph/edges?limit=2000");
      if (!res.ok) return;
      const data = await res.json();
      const rows: EdgeRow[] = [];
      for (const e of data.edges ?? []) {
        if (e.valid_until) continue; // 回收的关系不显示
        rows.push({ id: String(e.id), type: String(e.type), source: String(e.source), target: String(e.target) });
      }
      setEdges(rows);
    } catch { /* noop */ }
  }, []);
  useEffect(() => { if (open) loadEdges(); }, [open, loadEdges]);

  // 选定类型 → 拉取该类的约束字段模板(404/无模板 → 空数组,退回自由属性)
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
    try { await fn(); onMutated(); }
    catch (error) { setMessage(String(error)); }
  }, [onMutated]);

  const create = useCallback(() => run(async () => {
    const missing = template.filter((f) => f.constraints?.required && !(templateValues[f.uri] ?? "").trim());
    if (missing.length) throw new Error(`必填字段未填: ${missing.map((f) => f.label).join("、")}`);
    for (const f of template) {
      const v = (templateValues[f.uri] ?? "").trim();
      if (v && f.constraints?.pattern) {
        let re: RegExp;
        try { re = new RegExp(f.constraints.pattern); }
        catch { throw new Error(`字段 ${f.label} 的 pattern 非法: ${f.constraints.pattern}`); }
        if (!re.test(v)) throw new Error(`字段 ${f.label} 不匹配格式 ${f.constraints.pattern}`);
      }
    }
    const properties: Record<string, string> = Object.fromEntries(props.filter(([k]) => k).map(([k, v]) => [k, v]));
    for (const f of template) {
      const v = (templateValues[f.uri] ?? "").trim();
      if (v) properties[f.name] = v; // 模板键用属性名(camelCase),自由行不覆盖模板
    }
    const res = await fetch("/api/instances/node", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ type: newType, id: newId || undefined, content: newContent || undefined, properties }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`创建 ${data.type}「${newContent || data.id}」(${data.id})`);
    setMessage(`已创建 ${data.id}`);
    setNewId(""); setNewContent(""); setProps([]); setTemplateValues({});
    setShowCreate(false);
    await refresh(data.id);
    setTab("detail");
    await loadInstances();
  }), [template, templateValues, newType, newId, newContent, props, run, refresh, log, loadInstances]);

  const update = useCallback(() => run(async () => {
    if (!node) return;
    const properties = Object.fromEntries(props.filter(([k]) => k).map(([k, v]) => [k, v]));
    const res = await fetch(`/api/instances/node/${encodeURIComponent(node.id)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ properties, expected_revision: node.revision }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`更新属性 ${node.id}(${Object.keys(properties).length} 个)`);
    setMessage("属性已保存");
    await refresh(node.id);
  }), [node, props, run, refresh, log]);

  // 关系弹窗:本体关系优先排序(该类 domain 匹配的在前),其余本体关系次之
  const openEdgeModal = useCallback(async () => {
    if (!node) return;
    setEdgeOpen(true); setEdgeTarget(""); setEdgeType("");
    setRelRecommended([]); setRelOthers([]);
    try {
      const [formRes, allRes] = await Promise.all([
        fetch(`/api/instances/form/${encodeURIComponent(node.type)}`),
        fetch("/api/graph/nodes?type=owl:ObjectProperty&limit=500"),
      ]);
      const rec: RelOption[] = [];
      if (formRes.ok) {
        const d = await formRes.json();
        for (const f of (d.fields ?? []) as FormField[]) rec.push({ name: f.name, label: f.label });
      }
      const others: RelOption[] = [];
      if (allRes.ok) {
        const d = await allRes.json();
        const names = new Set(rec.map((r) => r.name));
        for (const n of d.nodes ?? []) {
          const name = String(n.content || n.id).split("/").pop()!.split("#").pop()!;
          if (name && !names.has(name)) others.push({ name, label: String(n.properties?.["rdfs:label"] || name) });
        }
      }
      setRelRecommended(rec); setRelOthers(others);
      if (rec.length) setEdgeType(rec[0].name);
    } catch { /* noop */ }
  }, [node]);

  const connect = useCallback(() => run(async () => {
    if (!node) return;
    const res = await fetch("/api/instances/edge", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_id: node.id, target_id: edgeTarget, edge_type: edgeType || "related_to" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`建立关系 ${node.id} —${edgeType}→ ${edgeTarget}(${data.id})`);
    setMessage(`已连接 ${node.id} → ${edgeTarget} (${data.id})`);
    setEdgeOpen(false);
    setEdgeTarget("");
  }), [node, edgeTarget, edgeType, run, log]);

  const retract = useCallback(() => run(async () => {
    if (!node) return;
    if (!window.confirm(`回收(软删)${node.content || node.id}?恢复请用左栏「回收站」。`)) return;
    const res = await fetch(`/api/instances/node/${encodeURIComponent(node.id)}/retract`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "admin UI" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`回收(软删)${node.id}`);
    setMessage("已回收(软删,数据仍在图中但视图不再显示)");
    onMutated();
    await loadInstances();
  }), [node, run, onMutated, log, loadInstances]);

  const purge = useCallback(() => run(async () => {
    if (!node) return;
    if (!window.confirm(`彻底删除 ${node.content || node.id}?不可恢复。`)) return;
    const res = await fetch(`/api/instances/node/${encodeURIComponent(node.id)}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? res.status);
    log(`彻底删除 ${node.id}`);
    setMessage("已彻底删除");
    setNode(null); setProps([]); setTab("list");
    onMutated();
    await loadInstances();
  }), [node, run, onMutated, log, loadInstances]);

  // 读作提示:「张三 —hasDiagnosis→ 病历本」
  const targetContent = useMemo(
    () => instances.find((i) => i.id === edgeTarget)?.content ?? edgeTarget,
    [instances, edgeTarget]);

  // 详情:该对象的全部关系(出向/入向),点击删除(retract 软删,回收站)
  const nodeRelations = useMemo(() => {
    if (!node) return [];
    return edges.filter((e) => e.source === node.id || e.target === node.id);
  }, [edges, node]);

  const deleteRelation = useCallback((rel: EdgeRow) => {
    if (!window.confirm(`删除关系 ${rel.type}(${rel.id})?进入回收站(软删)。`)) return;
    void run(async () => {
      const res = await fetch(`/api/instances/edge/${encodeURIComponent(rel.id)}/retract`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "admin UI" }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`删除关系 ${rel.type}(${rel.id})→ 回收站`);
      setMessage("关系已删除(软删)");
      onMutated();
      await Promise.all([loadEdges(), loadInstances()]);
    });
  }, [run, log, onMutated, loadEdges, loadInstances]);
  const readAs = node ? `${node.content || node.id} —${edgeType || "…"}→ ${targetContent || "(目标ID)"}` : "";

  if (!open) {
    return (
      <button onClick={() => setOpen(true)} style={{ position: "absolute", right: 14, bottom: 14, zIndex: 30, padding: "6px 12px", borderRadius: 999, border: "1px solid #cfe2ff", background: "#fff", fontSize: 12, fontWeight: 700, cursor: "pointer", boxShadow: "0 2px 8px rgba(15,23,41,.12)" }}>
        实例管理
      </button>
    );
  }

  const renderRelOptions = (list: RelOption[]) => list.map((r) => (
    <option key={r.name} value={r.name}>{r.label === r.name ? r.name : `${r.name}(${r.label})`}</option>
  ));

  return (
    <div style={{ position: "absolute", right: 14, bottom: 14, zIndex: 30, width: 360, maxHeight: "76vh", overflow: "auto", background: "#fff", border: "1px solid #dcecff", borderRadius: 10, boxShadow: "0 6px 24px rgba(15,23,41,.18)", padding: 12, fontSize: 12 }}>
      <div style={rowStyle}>
        <b style={{ flex: 1, fontSize: 13 }}>实例管理{node && tab === "detail" ? ` · ${node.content || node.id}` : ""}</b>
        <button onClick={() => setOpen(false)} style={{ border: "none", background: "transparent", cursor: "pointer", display: "flex" }}><X size={14} /></button>
      </div>
      <div style={{ display: "flex", gap: 6, margin: "8px 0 10px", alignItems: "center" }}>
        <button style={tabBtn(tab === "list")} onClick={() => { setTab("list"); setShowCreate(false); }}>清单</button>
        <button style={tabBtn(tab === "detail")} onClick={() => setTab("detail")}>详情</button>
        <button style={tabBtn(tab === "log")} onClick={() => setTab("log")}>日志</button>
        <span style={{ flex: 1 }} />
        <button style={btn} onClick={() => { setShowCreate((v) => !v); setTab("list"); }}>+ 新建</button>
      </div>

      {/* 清单 */}
      {tab === "list" && !showCreate && (
        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          {instances.length === 0 && <div style={{ fontSize: 11.5, color: "#8296b8" }}>暂无业务对象;点「+ 新建」创建第一个。</div>}
          {instances.map((i) => (
            <div key={i.id}
              style={{ ...rowStyle, padding: "7px 9px", border: "1px solid " + (node?.id === i.id ? "#0672ff" : "#dcecff"), borderRadius: 8, cursor: "pointer", background: "#fff" }}
              onClick={() => { refresh(i.id); setTab("detail"); }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <b style={{ fontSize: 12 }}>{i.content}</b>
                {i.retracted && <span style={{ fontSize: 10, color: "#d92d3f", border: "1px solid #f3c2c8", borderRadius: 999, padding: "0 6px", marginLeft: 6 }}>已回收</span>}
                <div style={{ fontSize: 10.5, color: "#6780a5", marginTop: 2 }}>{i.type} · {i.id}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 新建(约束模板驱动) */}
      {showCreate && (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <select style={field} value={newType} onChange={(e) => setNewType(e.target.value)}>
            <option value="">选择类型(来自已发布本体)…</option>
            {types.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          <input style={field} placeholder="ID(留空自动生成)" value={newId} onChange={(e) => setNewId(e.target.value)} />
          <input style={field} placeholder="名称" value={newContent} onChange={(e) => setNewContent(e.target.value)} />
          {template.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "8px", border: "1px dashed #dcecff", borderRadius: 8 }}>
              {template.map((f) => (
                <label key={f.uri} style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                  <span style={{ fontSize: 11, color: "#6780a5" }}>
                    {f.label}{f.constraints?.required ? " *" : ""}
                  </span>
                  {f.constraints?.one_of ? (
                    <select style={field} value={templateValues[f.uri] ?? ""} onChange={(e) => setTemplateValues((tv) => ({ ...tv, [f.uri]: e.target.value }))}>
                      <option value="">选择…</option>
                      {f.constraints!.one_of!.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  ) : (
                    <input style={field}
                      placeholder={f.constraints?.pattern ? `格式: ${f.constraints.pattern}` : ""}
                      value={templateValues[f.uri] ?? ""}
                      onChange={(e) => setTemplateValues((tv) => ({ ...tv, [f.uri]: e.target.value }))} />
                  )}
                </label>
              ))}
              <span style={{ fontSize: 10.5, color: "#8296b8" }}>带 * 为必填;以上字段来自本体约束模具,其余属性自由填写</span>
            </div>
          )}
          {props.map(([k, v], i) => (
            <div key={i} style={rowStyle}>
              <input style={{ ...field, flex: 1 }} value={k} onChange={(e) => setProps((p) => p.map((pr, j) => j === i ? [e.target.value, pr[1]] : pr))} />
              <input style={{ ...field, flex: 1 }} value={v} onChange={(e) => setProps((p) => p.map((pr, j) => j === i ? [pr[0], e.target.value] : pr))} />
            </div>
          ))}
          <button onClick={() => setProps((p) => [...p, ["", ""]])} style={{ ...field, textAlign: "left", cursor: "pointer" }}>＋ 加属性字段</button>
          <button style={btn} disabled={!newType} onClick={create}>创建业务对象</button>
        </div>
      )}

      {/* 详情 */}
      {tab === "detail" && (!node ? (
        <div style={{ fontSize: 11.5, color: "#8296b8" }}>从清单选择一个对象,或在图上点选节点。</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ fontSize: 11, color: "#6780a5" }}>{node.type} · {node.id}{node.revision ? ` · rev ${node.revision.slice(7, 15)}` : ""}</div>
          <input style={field} placeholder="名称" value={props.find(([k]) => k === "名称")?.[1] ?? ""} onChange={(e) => {
            const v = e.target.value;
            setProps((p) => { const o = p.filter(([k]) => k !== "名称"); return o.some(([k]) => k === "名称") ? o : [["名称", v], ...o]; });
          }} />
          {props.filter(([k]) => k !== "名称").map(([k, v]) => (
            <div key={k} style={rowStyle}>
              <input style={{ ...field, flex: 1 }} value={k} onChange={(e) => setProps((p) => p.map((pr) => pr[0] === k ? [e.target.value, pr[1]] : pr))} />
              <input style={{ ...field, flex: 1 }} value={v} onChange={(e) => setProps((p) => p.map((pr) => pr[0] === k ? [pr[0], e.target.value] : pr))} />
              <button onClick={() => setProps((p) => p.filter(([pk]) => pk !== k))} style={{ border: "none", color: "#d92d3f", cursor: "pointer", background: "transparent" }}>×</button>
            </div>
          ))}
          <button onClick={() => setProps((p) => [...p, ["", ""]])} style={{ ...field, textAlign: "left", cursor: "pointer" }}>＋ 加属性</button>
          <button style={btn} onClick={update}>保存属性</button>

          <div style={{ borderTop: "1px solid #dcecff", paddingTop: 8, display: "flex", gap: 6 }}>
            <button style={{ ...btn, background: "#0672ff", border: "1px solid #0672ff" }} onClick={openEdgeModal}>+ 新建关系</button>
          </div>

          <div style={{ borderTop: "1px solid #dcecff", paddingTop: 8 }}>
            <div style={{ fontSize: 10.5, color: "#8296b8", fontWeight: 700, letterSpacing: 1 }}>关系 · {nodeRelations.length}(点击删除)</div>
            {nodeRelations.length === 0 && <div style={{ fontSize: 11.5, color: "#8296b8", marginTop: 4 }}>无。</div>}
            {nodeRelations.map((rel) => {
              const outgoing = rel.source === node.id;
              const otherId = outgoing ? rel.target : rel.source;
              const other = instances.find((i) => i.id === otherId);
              return (
                <div key={rel.id}
                  style={{ marginTop: 4, padding: "5px 8px", border: "1px solid #cfe2ff", borderRadius: 7, background: "#f7faff", cursor: "pointer", fontSize: 11, color: "#33507e" }}
                  onClick={() => deleteRelation(rel)}>
                  <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                    <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#0672ff", display: "inline-block" }} />
                    <b>{rel.type}</b>
                    <span>{outgoing ? "→" : "←"}</span>
                    <span>{other?.content ?? otherId}</span>
                  </div>
                  <div style={{ fontSize: 10, color: "#8296b8", marginTop: 2 }}>{outgoing ? "出向" : "入向"} · 点击删除(进回收站)</div>
                </div>
              );
            })}
          </div>

          <div style={{ borderTop: "1px solid #dcecff", paddingTop: 8, display: "flex", gap: 6 }}>
            <button style={btnDanger} onClick={retract}>回收(软删)</button>
            <button style={btnDanger} onClick={purge}>彻底删除</button>
          </div>
        </div>
      ))}

      {/* 日志 */}
      {tab === "log" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
          {logs.length === 0 && <div style={{ fontSize: 11.5, color: "#8296b8" }}>本会话暂无操作;创建/保存/连边/回收/删除动作会记录在此。</div>}
          {logs.map((l, i) => (
            <div key={i} style={{ fontSize: 11.5, color: "#33507e" }}>
              <span style={{ color: "#8296b8", marginRight: 6 }}>{l.time}</span>{l.text}
            </div>
          ))}
        </div>
      )}

      {message && <div style={{ marginTop: 8, fontSize: 11.5, color: message.startsWith("已") ? "#0e7c66" : "#d92d3f", wordBreak: "break-all" }}>{message}</div>}

      {/* 新建关系弹窗 */}
      {edgeOpen && node && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,23,41,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setEdgeOpen(false)}>
          <div style={{ width: 380, background: "#fff", borderRadius: 10, border: "1px solid #dcecff", boxShadow: "0 10px 32px rgba(15,23,41,.25)", padding: 14, display: "flex", flexDirection: "column", gap: 8 }}
            onClick={(e) => e.stopPropagation()}>
            <div style={rowStyle}>
              <b style={{ flex: 1, fontSize: 13 }}>新建关系</b>
              <button onClick={() => setEdgeOpen(false)} style={{ border: "none", background: "transparent", cursor: "pointer", display: "flex" }}><X size={14} /></button>
            </div>
            <div style={{ fontSize: 11.5, color: "#0e7c66", background: "#f7faff", border: "1px solid #cfe2ff", borderRadius: 6, padding: "6px 8px", wordBreak: "break-all" }}>
              读作:{readAs}
            </div>
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11, color: "#6780a5" }}>
              关系类型(本体关系优先)
              <select style={field} value={edgeType} onChange={(e) => setEdgeType(e.target.value)}>
                {relRecommended.length > 0 && (
                  <optgroup label={`推荐 · ${node.type} 的本体关系`}>
                    {renderRelOptions(relRecommended)}
                  </optgroup>
                )}
                {relOthers.length > 0 && (
                  <optgroup label="其他本体关系">
                    {renderRelOptions(relOthers)}
                  </optgroup>
                )}
                {!relRecommended.length && !relOthers.length && <option value="related_to">related_to</option>}
              </select>
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11, color: "#6780a5" }}>
              目标对象
              <input style={field} placeholder="目标对象 ID" list="edge-target-list" value={edgeTarget} onChange={(e) => setEdgeTarget(e.target.value)} />
              <datalist id="edge-target-list">
                {instances.filter((i) => i.id !== node.id).map((i) => (
                  <option key={i.id} value={i.id}>{i.content}({i.type})</option>
                ))}
              </datalist>
            </label>
            <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
              <button style={btnGhost} onClick={() => setEdgeOpen(false)}>取消</button>
              <button style={{ ...btn, background: "#0672ff", border: "1px solid #0672ff" }} disabled={!edgeTarget || !edgeType} onClick={connect}>创建关系</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
