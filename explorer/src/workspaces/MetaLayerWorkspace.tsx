import { useCallback, useEffect, useMemo, useState } from "react";
import { StoryBar, demo, section, btnBase, btnPrimary, btnDanger, rtab, mutedText, kvGrid, defBox, dot, logItem } from "./demoTheme";

/**
 * 元层工作区 —— demo「种类卡片墙 + 种类清单/详情/日志三段」的 semantica 落地,
 * 版式按 demo 设计令牌(页面底 #e0edff / 卡片 #dcecff 圆角10 / 主色 #0672ff)。
 * 种类 = 领域模板(DomainOntologies 注册表,sidecar 持久化),display 键存
 * 名称/说明/颜色;字段模板 = 模板 properties 行。「从种类建词条」走
 * /api/meta/ontology-from-domain(load_into_graph)发布 owl:Class 与
 * owl:ObjectProperty 节点(属性挂 domain),类型层/实例层立即可用。
 */

interface Kind {
  key: string;
  name: string;
  description: string;
  color: string;
  classes_count: number;
  properties_count: number;
  class_names: string[];
  property_names: string[];
  fields?: Array<{ k: string; t: string; opts?: string[] }>;
  builtin: boolean;
}

interface LogEntry {
  time: string;
  text: string;
}

const input: React.CSSProperties = { width: "100%", padding: "6px 9px", border: `1px solid ${demo.borderStrong}`, borderRadius: 4, fontSize: 12, boxSizing: "border-box", color: demo.text, background: demo.surface };
const chip = (on: boolean): React.CSSProperties => ({
  border: `1px solid ${on ? demo.accent : demo.borderStrong}`,
  background: on ? demo.accentSoft : demo.stripBg,
  color: on ? demo.accent : demo.muted,
  borderRadius: 12,
  padding: "2px 9px",
  fontSize: 10.5,
});
const localName = (ref: string) => String(ref).split("/").pop()!.split("#").pop()!;
const typeLabel = (f: { t: string; opts?: string[] }): string =>
  f.t === "select" ? `下拉:${(f.opts ?? []).join("/")}` : f.t === "area" ? "多行文本" : "文本";

/** demo 同款预设色(颜色下拉) */
const COLOR_PRESETS = ["#8ec5ff", "#64748b", "#f59e0b", "#a855f7", "#16a34a", "#ef4444", "#0ea5e9", "#14b8a6"];

export function MetaLayerWorkspace({ onViewTerms }: { onViewTerms?: (kindKey: string) => void } = {}) {
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [termNodes, setTermNodes] = useState<Array<{ label: string; metaDomain: string }>>([]);
  const [tab, setTab] = useState<"list" | "detail" | "log">("list");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [message, setMessage] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  // 新建种类表单(demo 弹窗形态)
  const [nkKey, setNkKey] = useState("");
  const [nkName, setNkName] = useState("");
  const [nkDesc, setNkDesc] = useState("");
  const [nkColor, setNkColor] = useState("#8ec5ff");
  const [nkFields, setNkFields] = useState<string[]>([]);
  const [nkClasses, setNkClasses] = useState("");
  // 详情编辑(字段模板行 = properties 名称行)
  const [editName, setEditName] = useState("");
  const [editDesc, setEditDesc] = useState("");
  const [editColor, setEditColor] = useState("#5b8def");
  const [editRows, setEditRows] = useState<string[]>([]);

  const log = useCallback((text: string) => {
    setLogs((ls) => [{ time: new Date().toLocaleTimeString("zh-CN", { hour12: false }), text }, ...ls]);
  }, []);

  const load = useCallback(async () => {
    try {
      const [kindRes, clsRes, relRes] = await Promise.all([
        fetch("/api/meta/kinds?scope=taxonomy"),
        fetch("/api/graph/nodes?type=owl:Class&limit=500"),
        fetch("/api/graph/nodes?type=owl:ObjectProperty&limit=500"),
      ]);
      const kindList: Kind[] = kindRes.ok ? await kindRes.json() : [];
      const nodes: Array<{ label: string; metaDomain: string }> = [];
      for (const res of [clsRes, relRes]) {
        if (!res.ok) continue;
        const data = await res.json();
        for (const n of data.nodes ?? []) {
          nodes.push({ label: String(n.content || n.id), metaDomain: String(n.properties?.meta_domain ?? "") });
        }
      }
      setKinds(kindList);
      setTermNodes(nodes);
      setSelectedKey((prev) => (prev && kindList.some((k) => k.key === prev) ? prev : null));
    } catch (error) {
      setMessage(`加载失败:${String(error)}`);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  const selected = useMemo(() => kinds.find((k) => k.key === selectedKey) ?? null, [kinds, selectedKey]);
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return kinds;
    return kinds.filter((k) => k.name.toLowerCase().includes(q) || k.key.includes(q) || k.description.toLowerCase().includes(q));
  }, [kinds, search]);

  const termCount = useCallback((k: Kind) => {
    let count = 0;
    const names = new Set<string>();
    for (const c of k.class_names) { names.add(c); names.add(localName(c)); }
    for (const t of termNodes) {
      if (t.metaDomain === k.key) count += 1; // 精确:发布时打的 meta_domain 戳
      else if (!t.metaDomain && (names.has(t.label) || names.has(localName(t.label)))) count += 1; // 旧数据回退名称匹配
    }
    return count;
  }, [termNodes]);

  const openDetail = useCallback((k: Kind) => {
    setSelectedKey(k.key); setTab("detail");
  }, []);

  /** demo 形态:编辑走弹窗 */
  const openKindEditor = useCallback((k: Kind) => {
    setSelectedKey(k.key);
    setEditName(k.name); setEditDesc(k.description); setEditColor(k.color);
    setEditRows([...k.property_names]);
    setEditOpen(true);
  }, []);

  const createKind = useCallback(async () => {
    const key = nkKey.trim().toLowerCase();
    if (!key) { setMessage("代号必填(小写,如 rule)"); return; }
    setMessage("");
    // 类名清单优先;未填则退回单类(种类名/代号)
    const classList = nkClasses.split(/[,，、\n]/).map((s) => s.trim()).filter(Boolean)
      .map((name) => ({ name, comment: "" }));
    try {
      const res = await fetch("/api/meta/domains", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          domain: key,
          classes: classList.length ? classList : [{ name: nkName.trim() || key, comment: nkDesc.trim() }],
          properties: nkFields.map((f) => ({ name: f.trim() })).filter((f) => f.name),
          display: { name: nkName.trim() || key, description: nkDesc.trim(), color: nkColor },
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`新建种类「${nkName.trim() || key}」(${key},类 ${classList.length || 1} 个,字段模板 ${nkFields.filter((f) => f.trim()).length} 行)`);
      setMessage(`已创建种类 ${key}`);
      setNkKey(""); setNkName(""); setNkDesc(""); setNkFields([]); setNkClasses("");
      setShowCreate(false);
      await load();
      setTab("list");
    } catch (error) {
      setMessage(`创建失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [nkKey, nkName, nkDesc, nkColor, nkFields, log, load]);

  const saveKind = useCallback(async () => {
    if (!selected) return;
    setMessage("");
    try {
      const rows = editRows.map((r) => r.trim()).filter(Boolean);
      const res = await fetch(`/api/meta/domains/${encodeURIComponent(selected.key)}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: editName, description: editDesc, color: editColor, properties: rows.map((r) => ({ name: r })) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`更新种类「${selected.key}」(名称/说明/颜色/字段模板 ${rows.length} 行)`);
      setMessage("种类已保存");
      await load();
    } catch (error) {
      setMessage(`保存失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [selected, editName, editDesc, editColor, editRows, log, load]);

  const deleteKind = useCallback(async (k: Kind) => {
    if (!window.confirm(`删除种类「${k.name}」?已发布的词条不受影响。`)) return;
    setMessage("");
    try {
      const res = await fetch(`/api/meta/domains/${encodeURIComponent(k.key)}`, { method: "DELETE" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`删除种类「${k.name}」(${k.key})`);
      if (selectedKey === k.key) setSelectedKey(null);
      await load();
    } catch (error) {
      setMessage(`删除失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [selectedKey, log, load]);

  const publishTerms = useCallback(async (k: Kind) => {
    setMessage("");
    try {
      const res = await fetch("/api/meta/ontology-from-domain", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ domain: k.key, load_into_graph: true }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`从种类「${k.name}」发布词条:类 ${data.nodes_added} 个,字段模板 ${data.properties_added} 个${data.properties_skipped?.length ? `,跳过占用名 ${data.properties_skipped.length} 个` : ""}`);
      setMessage(`已发布 ${data.nodes_added} 个类 + ${data.properties_added} 个关系词条(属性节点带 domain,实例表单即可渲染)`);
      // 落地即持久化:发布产物写入来源文件(semantica 服务端存储特有)
      try { await fetch("/api/graph/save", { method: "POST" }); log("图谱已自动保存"); } catch { /* 保存失败不阻断发布 */ }
      await load();
    } catch (error) {
      setMessage(`发布失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [log, load]);

  const builtinBadge = (
    <span style={chip(true)}>内置</span>
  );

  const renderKindCard = (k: Kind) => (
    <div key={k.key} style={{ ...section, borderColor: selectedKey === k.key ? demo.accent : demo.border, boxShadow: "none", height: 268, display: "flex", flexDirection: "column" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
        <span style={dot(k.color)} />
        <b style={{ fontSize: 14, color: demo.title }}>{k.name}</b>
        {k.builtin && builtinBadge}
        <span style={{ flex: 1 }} />
        <button style={btnBase} onClick={() => openKindEditor(k)}>编辑</button>
        <button style={btnDanger} onClick={() => deleteKind(k)}>删除</button>
      </div>
      <div style={{ flexShrink: 0 }}>
        <div style={{ ...mutedText, margin: "5px 0 3px" }}>代号 = {k.key}</div>
        {k.description && (
          <div style={{ ...defBox, marginTop: 6 }}><b>说明</b> · {k.description}</div>
        )}
      </div>
      {k.property_names.length > 0 && (
        <>
          <div style={{ flexShrink: 0, margin: "8px 0 2px", fontSize: 10.5, color: demo.dim, fontWeight: 700, letterSpacing: 1 }}>字段模板 · {k.property_names.length}</div>
          <div style={{ flex: 1, minHeight: 0, overflowY: "auto", marginBottom: 2 }}>
            {(k.fields ?? k.property_names.map((n) => ({ k: n, t: "text" }))).map((f) => (
              <div key={f.k} style={{ fontSize: 11.5, color: "#33507e", padding: "2px 0" }}>
                · {f.k}({typeLabel(f)})
              </div>
            ))}
          </div>
        </>
      )}
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, color: demo.muted, borderTop: `1px solid ${demo.border}`, paddingTop: 6, flexShrink: 0 }}>
        <span>类型层已有词条 <b style={{ color: demo.textStrong }}>{termCount(k)}</b></span>
      </div>
    </div>
  );

  return (
    <div className="ws-page demo-skin" style={{ background: demo.pageBg }}>
      <StoryBar current="meta" />
      <div style={{ display: "flex", flex: 1, minHeight: 0, padding: 12, gap: 12 }}>
        {/* 左:种类卡片墙 */}
        <div style={{ flex: 1, overflow: "auto", padding: 4 }}>
          {kinds.length === 0 ? (
            <div style={mutedText}>暂无种类;点击右侧「+ 新建种类」创建第一个模具。</div>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))", gap: 11, alignItems: "start" }}>
              {kinds.map(renderKindCard)}
            </div>
          )}
        </div>
        {/* 右:三段(清单/详情/日志)+ 新建种类 */}
        <div style={{ width: "clamp(300px, 24vw, 372px)", flexShrink: 0, display: "flex", flexDirection: "column", minHeight: 0, minWidth: 0 }}>
          <div style={{ ...section, flex: 1, minHeight: 0, display: "flex", flexDirection: "column", overflow: "hidden" }}>
            <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 9, flexShrink: 0 }}>
              <button style={rtab(tab === "list")} onClick={() => setTab("list")}>种类清单</button>
              <button style={rtab(tab === "detail")} onClick={() => setTab("detail")}>详情</button>
              <button style={rtab(tab === "log")} onClick={() => setTab("log")}>日志</button>
              <span style={{ flex: 1 }} />
              <button style={btnPrimary} onClick={() => { setShowCreate((v) => !v); setTab("list"); }}>+ 新建种类</button>
            </div>


            <input style={{ ...input, marginBottom: 6, flexShrink: 0 }} placeholder="搜索" value={search} onChange={(e) => setSearch(e.target.value)} />
            <div style={{ flex: 1, minHeight: 0, overflow: "auto", paddingRight: 3 }}>
              {tab === "list" && (
                <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                  {filtered.length === 0 && <div style={mutedText}>无匹配种类。</div>}
                  {filtered.map((k) => (
                    <div key={k.key} style={{ ...section, padding: "7px 9px", cursor: "pointer", borderColor: selectedKey === k.key ? demo.accent : demo.border, background: demo.panelBg, marginBottom: 0 }}
                      onClick={() => openDetail(k)}>
                      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                        <span style={dot(k.color)} />
                        <b style={{ fontSize: 12.5, color: demo.title }}>{k.name}</b>
                      </div>
                      <div style={{ fontSize: 10.5, color: demo.muted, marginTop: 3 }}>type={k.key} · {termCount(k)} 个词条</div>
                    </div>
                  ))}
                </div>
              )}

              {tab === "detail" && (!selected ? (
                <div style={mutedText}>从清单选择一个种类,或点击「+ 新建种类」。</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                    <span style={dot(selected.color)} />
                    <b style={{ fontSize: 15, color: demo.title }}>{selected.name}</b>
                    {selected.builtin && builtinBadge}
                  </div>
                  <div style={mutedText}>种类 · 代号 = {selected.key} · {selected.builtin ? "内置" : "自定义"} · {termCount(selected)} 个词条</div>
                  <div style={kvGrid}>
                    <b>说明</b>
                    <span style={{ color: demo.textStrong }}>{selected.description || "—"}</span>
                    <b>类型层词条</b>
                    <span style={{ color: demo.textStrong }}>{termCount(selected)} 个</span>
                    <b>字段模板</b>
                    <span style={{ color: demo.textStrong }}>{selected.property_names.length} 行</span>
                  </div>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button style={btnBase} onClick={() => openKindEditor(selected)}>编辑</button>
                    <button style={btnDanger} onClick={() => deleteKind(selected)}>删除</button>
                  </div>
                  <div style={{ borderTop: `1px solid ${demo.border}`, paddingTop: 8, display: "flex", flexDirection: "column", gap: 6 }}>
                    <div style={{ fontSize: 10.5, color: demo.dim, fontWeight: 700, letterSpacing: 1 }}>从种类建词条</div>
                    <div style={{ ...defBox, marginTop: 0 }}>
                      把模板中的 <b>{selected.classes_count}</b> 个类 + <b>{selected.property_names.length}</b> 行字段模板落成图词条(属性节点挂 domain);实例层创建表单将按这些字段渲染,约束可在「本体中心 → 约束模具」继续细化。
                    </div>
                    <button style={{ ...btnPrimary, background: demo.accent, borderColor: demo.accent }} onClick={() => publishTerms(selected)}>发布为本体词条</button>
                    {onViewTerms && (
                      <button style={btnBase} onClick={() => onViewTerms(selected.key)} title="跳到类型层,词条列表按该种类过滤">查看类型层词条 →</button>
                    )}
                  </div>
                </div>
              ))}

              {tab === "log" && (
                <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                  {logs.length === 0 && <div style={mutedText}>本会话暂无操作;新建/编辑/删除/发布动作会记录在此。</div>}
                  {logs.map((l, i) => (
                    <div key={i} style={logItem}>
                      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                        <span style={dot(demo.accent)} />
                        <span style={{ fontSize: 10.5, color: demo.dim }}>{l.time}</span>
                      </div>
                      <div style={{ color: "#33507e", marginTop: 2 }}>{l.text}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {message && <div style={{ marginTop: 8, fontSize: 11.5, flexShrink: 0, color: message.startsWith("已") || message.startsWith("种类已") ? demo.green : demo.red, wordBreak: "break-all" }}>{message}</div>}
          </div>
        </div>
      </div>
      {/* 新建种类弹窗(demo 形态) */}
      {showCreate && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setShowCreate(false)}>
          <div style={{ width: 560, background: "#fff", borderRadius: 12, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: 20, display: "flex", flexDirection: "column", gap: 10 }}
            onClick={(e) => e.stopPropagation()}>
            <b style={{ fontSize: 14, color: demo.title }}>新建种类(元层)</b>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              种类代号(字母/下划线)
              <input style={input} placeholder="如 evidence / tool" value={nkKey} onChange={(e) => setNkKey(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              中文名
              <input style={input} placeholder="如 证据 Evidence" value={nkName} onChange={(e) => setNkName(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              颜色
              <select style={input} value={nkColor} onChange={(e) => setNkColor(e.target.value)}>
                {COLOR_PRESETS.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              说明
              <input style={input} placeholder="这个种类是什么的" value={nkDesc} onChange={(e) => setNkDesc(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              类名清单(可选,逗号或换行分隔 — 该种类包含的类型,发布词条/创建骨架时使用)
              <textarea style={{ ...input, resize: "vertical", minHeight: 46 }} placeholder="如: 批次(Lot), 设备(Equipment)" value={nkClasses} onChange={(e) => setNkClasses(e.target.value)} />
            </label>
            <div style={{ fontSize: 12, color: demo.muted }}>字段模板(类型层新建该种类词条时的表单,行尾 × 可删除字段)</div>
            {nkFields.map((f, i) => (
              <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <input style={{ ...input, flex: 1 }} value={f} placeholder="字段名"
                  onChange={(e) => setNkFields((rows) => rows.map((rr, j) => (j === i ? e.target.value : rr)))} />
                <button style={{ border: "none", color: demo.red, background: "transparent", cursor: "pointer" }}
                  onClick={() => setNkFields((rows) => rows.filter((_, j) => j !== i))}>×</button>
              </div>
            ))}
            <div>
              <button style={btnBase} onClick={() => setNkFields((rows) => [...rows, ""])}>＋ 加字段</button>
            </div>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
              <button style={btnBase} onClick={() => setShowCreate(false)}>取消</button>
              <button style={btnPrimary} onClick={createKind}>创建</button>
            </div>
          </div>
        </div>
      )}

      {/* 编辑种类弹窗(demo 形态) */}
      {editOpen && selected && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setEditOpen(false)}>
          <div style={{ width: 560, background: "#fff", borderRadius: 12, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: 20, display: "flex", flexDirection: "column", gap: 10 }}
            onClick={(e) => e.stopPropagation()}>
            <b style={{ fontSize: 14, color: demo.title }}>编辑种类 · {selected.name}</b>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              中文名
              <input style={input} value={editName} onChange={(e) => setEditName(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              颜色
              <select style={input} value={editColor} onChange={(e) => setEditColor(e.target.value)}>
                {COLOR_PRESETS.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              说明
              <input style={input} value={editDesc} onChange={(e) => setEditDesc(e.target.value)} />
            </label>
            <div style={{ fontSize: 12, color: demo.muted }}>字段模板(行尾 × 可删除字段)</div>
            {editRows.map((r, i) => (
              <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <input style={{ ...input, flex: 1 }} value={r} placeholder="字段名"
                  onChange={(e) => setEditRows((rows) => rows.map((rr, j) => (j === i ? e.target.value : rr)))} />
                <button style={{ border: "none", color: demo.red, background: "transparent", cursor: "pointer" }}
                  onClick={() => setEditRows((rows) => rows.filter((_, j) => j !== i))}>×</button>
              </div>
            ))}
            <div>
              <button style={btnBase} onClick={() => setEditRows((rows) => [...rows, ""])}>＋ 加字段</button>
            </div>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
              <button style={btnBase} onClick={() => setEditOpen(false)}>取消</button>
              <button style={btnPrimary} onClick={async () => { await saveKind(); setEditOpen(false); }}>保存</button>
            </div>
            <div style={mutedText}>内置种类:可加字段模板,类型层表单随之变化。</div>
          </div>
        </div>
      )}
    </div>
  );
}
