import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { demo, section, btnBase, btnPrimary, btnDanger, rtab, mutedText, kvGrid, defBox, edgeLine, dot, logItem } from "../demoTheme";
import { TermsGraphD3, graphTermColor, type GraphTerm } from "./TermsGraphD3";

/**
 * 类型层 · 本体词条视图(demo 形态):中间词条关系图 + 右栏三段
 * (本体词条/详情/日志)+ 新建/编辑词条弹窗 + 删除进回收站(retract 软删)。
 * 词条 = 图上 owl:Class / owl:ObjectProperty 节点(meta_domain 戳挂种类);
 * 后端契约见 scripts/test_terms_admin.py。
 */

interface Kind {
  key: string;
  name: string;
  description: string;
  color: string;
  properties_count: number;
  property_names: string[];
  fields?: Array<{ k: string; t: string; opts?: string[] }>;
  builtin: boolean;
}

interface TermNode {
  id: string;
  type: string;
  content: string;
  properties: Record<string, unknown>;
  valid_until?: string | null;
}

interface LogEntry {
  time: string;
  text: string;
}

const RESERVED_KEYS = new Set(["rdfs:label", "rdfs:comment", "meta_domain", "domain", "range", "content", "id", "type", "valid_from", "valid_until", "required", "one_of", "pattern", "min_count", "max_count"]);
const localName = (ref: string) => String(ref).split("/").pop()!.split("#").pop()!;
const input: React.CSSProperties = { width: "100%", padding: "6px 9px", border: `1px solid ${demo.borderStrong}`, borderRadius: 4, fontSize: 12, boxSizing: "border-box", color: demo.text, background: demo.surface };

export function TermsTab({ initialKind, onJumpToInstances }: { initialKind?: string; onJumpToInstances?: (typeUri: string) => void }) {
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [terms, setTerms] = useState<TermNode[]>([]);
  const [tab, setTab] = useState<"list" | "detail" | "log">("list");
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  // F2: 元层"查看类型层词条"跳转带入的种类过滤(meta_domain key),仅挂载消费一次
  const [kindFilter, setKindFilter] = useState<string | null>(initialKind ?? null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [message, setMessage] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  // 引用稳定:内联箭头会让 TermsGraphD3 的画布 effect 依赖变化而整图重建(抖动)
  const kindColorOf = useCallback((k: string) => kinds.find((x) => x.key === k)?.color ?? "#8ea7d9", [kinds]);
  const [editOpen, setEditOpen] = useState(false);
  const [legendOpen, setLegendOpen] = useState(true);
  // 新建表单
  const [nkKind, setNkKind] = useState("");
  const [nkName, setNkName] = useState("");
  const [nkLabel, setNkLabel] = useState("");
  const [nkComment, setNkComment] = useState("");
  const [nkDomain, setNkDomain] = useState("");
  const [nkRange, setNkRange] = useState("");
  const [nkFieldVals, setNkFieldVals] = useState<Record<string, string>>({});
  // 编辑表单
  const [editLabel, setEditLabel] = useState("");
  const [editComment, setEditComment] = useState("");
  const [editFields, setEditFields] = useState<Array<[string, string]>>([]);

  const createTermRef = useRef<(() => Promise<void>) | null>(null);
  const saveTermRef = useRef<(() => Promise<void>) | null>(null);
  const log = useCallback((text: string) => {
    setLogs((ls) => [{ time: new Date().toLocaleTimeString("zh-CN", { hour12: false }), text }, ...ls]);
  }, []);

  // 持久化(semantica 特有:服务端文件存储需要显式写回;demo localStorage 自动保存无此概念)
  const [graphDirty, setGraphDirty] = useState(false);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const handleSaveGraph = useCallback(async () => {
    setSaveState("saving");
    try {
      const res = await fetch("/api/graph/save", { method: "POST" });
      if (!res.ok) throw new Error(String(res.status));
      setSaveState("saved"); setGraphDirty(false);
      log("图谱已保存(原子写回来源文件)");
    } catch { setSaveState("error"); }
  }, [log]);
  const markDirty = useCallback(() => setGraphDirty(true), []);
  // R1:置脏后 8 秒静默自动写回(与实例层同款;手动按钮仍在)
  useEffect(() => {
    if (!graphDirty) return;
    const timer = window.setTimeout(() => { void handleSaveGraph(); }, 8000);
    return () => window.clearTimeout(timer);
  }, [graphDirty, handleSaveGraph]);

  const load = useCallback(async () => {
    try {
      const [kindRes, clsRes, relRes] = await Promise.all([
        fetch("/api/meta/kinds?scope=taxonomy"),
        fetch("/api/graph/nodes?type=owl:Class&limit=500"),
        fetch("/api/graph/nodes?type=owl:ObjectProperty&limit=500"),
      ]);
      const kindList: Kind[] = kindRes.ok ? await kindRes.json() : [];
      const rows: TermNode[] = [];
      for (const [res] of [[clsRes], [relRes]] as const) {
        if (!res.ok) continue;
        const data = await res.json();
        for (const n of data.nodes ?? []) {
  
        // fallthrough below
          rows.push({
            id: String(n.id), type: String(n.type),
            content: String(n.content || n.id),
            properties: n.properties ?? {}, valid_until: n.valid_until ?? null,
          });
        }
      }
      // K8: 局部回收站移除——闭窗词条由服务端 /nodes 默认过滤(K6-C1),
      // 查看与恢复统一在左栏「回收站」工作台
      setKinds(kindList);
      setTerms(rows);
      setSelectedName((prev) => (prev && rows.some((r) => r.id === prev) ? prev : null));
      // F2(监察 Minor-1): focusKind 指向不存在的种类时静默降级为无过滤(Review Focus #2)
      setKindFilter((cur) => (cur && kindList.some((k) => k.key === cur) ? cur : null));
    } catch (error) {
      setMessage(`加载失败:${String(error)}`);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  // demo 同款键盘:Esc 关闭弹窗,Enter 提交(非输入焦点时)
  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      const modalOpen = showCreate || editOpen;
      if (e.key === "Escape" && modalOpen) {
        setShowCreate(false); setEditOpen(false);
        return;
      }
      if (e.key === "Enter" && modalOpen && !e.isComposing
          && !["TEXTAREA", "BUTTON"].includes((document.activeElement as HTMLElement | null)?.tagName ?? "")) {
        if (editOpen) void saveTermRef.current?.();
        else if (showCreate) void createTermRef.current?.();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showCreate, editOpen]);

  const kindByKey = useMemo(() => new Map(kinds.map((k) => [k.key, k])), [kinds]);
  const kindOf = useCallback((n: TermNode) => {
    const key = String(n.properties?.meta_domain ?? "");
    const k = kindByKey.get(key);
    return { key, name: (k?.name ?? key) || "未分组", color: k?.color ?? "#5b8def" };
  }, [kindByKey]);

  const isRel = useCallback((n: TermNode) => n.type === "owl:ObjectProperty", []);
  const displayName = useCallback((n: TermNode) => String(n.properties?.["rdfs:label"] || n.content || n.id), []);


  const nodeById = useMemo(() => new Map(terms.map((n) => [n.id, n])), [terms]);
  const selected = useMemo(() => (selectedName ? nodeById.get(selectedName) ?? null : null), [nodeById, selectedName]);
  const kindName = useCallback((key: string) => (kindByKey.get(key)?.name ?? key) || "未分组", [kindByKey]);

  // demo termColor 同源:class 查 CLS_COLOR,rel/其他用种类色(与画布节点一致)
  const termColor = useCallback((n: TermNode) => graphTermColor(
    localName(n.id),
    String(n.properties?.meta_domain ?? "class"),
    kinds.find((k) => k.key === String(n.properties?.meta_domain ?? ""))?.color ?? "#8ea7d9",
  ), [kinds]);

  const grouped = useMemo(() => {
    const q = search.trim().toLowerCase();
    const rows = terms.filter((n) =>
      (!kindFilter || String(n.properties?.meta_domain ?? "") === kindFilter) &&
      (!q || displayName(n).toLowerCase().includes(q) || n.id.toLowerCase().includes(q)));
    const groups = new Map<string, TermNode[]>();
    for (const n of rows) {
      const k = String(n.properties?.meta_domain ?? "");
      const arr = groups.get(k) ?? [];
      arr.push(n);
      groups.set(k, arr);
    }
    return [...groups.entries()].map(([key, items]) => ({ key, items }));
  }, [terms, search, kindFilter, displayName]);

  // 挂接的业务关系:domain 指向该词条的关系节点
  const attachedRels = useMemo(() => {
    if (!selected) return [];
    const names = new Set([selected.id, selected.content, String(selected.properties?.["rdfs:label"] || "")]);
    return terms.filter(isRel).filter((r) => names.has(String(r.properties?.domain ?? "")));
  }, [selected, terms, isRel]);

  const fieldEntries = useMemo(() => {
    if (!selected) return [];
    return Object.entries(selected.properties).filter(([k]) => !RESERVED_KEYS.has(k) && !k.startsWith("rdfs:"));
  }, [selected]);

  const openDetail = useCallback((n: TermNode) => {
    setSelectedName(n.id); setTab("detail");
  }, []);

  const openCreate = useCallback(() => {
    setNkKind(kinds[0]?.key ?? ""); setNkName(""); setNkLabel(""); setNkComment(""); setNkDomain(""); setNkRange("");
    setNkFieldVals({});
    setShowCreate(true);
  }, [kinds]);

  const createTerm = useCallback(async () => {
    const name = nkName.trim();
    if (!name || !nkKind) { setMessage("种类与词条名必填"); return; }
    setMessage("");
    try {
      const res = await fetch("/api/ontology/term-node", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind: nkKind, name,
          label: nkLabel.trim() || undefined,
          comment: nkComment.trim() || undefined,
          domain: nkDomain.trim() || undefined,
          range: nkRange.trim() || undefined,
          fields: Object.fromEntries(Object.entries(nkFieldVals).filter(([, v]) => v.trim()).map(([k2, v]) => [k2, v.trim()])),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`新建词条「${nkLabel.trim() || name}」(${name},${kindName(nkKind)})`);
      setMessage(`已创建词条 ${name}`);
      setShowCreate(false);
      markDirty();
      await load();
      setSelectedName(name); setTab("detail");
    } catch (error) {
      setMessage(`创建失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [nkKind, nkName, nkLabel, nkComment, nkDomain, nkRange, nkFieldVals, log, kindName, load]);
  createTermRef.current = createTerm;

  const openEditor = useCallback((n: TermNode) => {
    setSelectedName(n.id);
    setEditLabel(String(n.properties?.["rdfs:label"] || ""));
    setEditComment(String(n.properties?.["rdfs:comment"] || ""));
    setEditFields(Object.entries(n.properties)
      .filter(([k]) => !RESERVED_KEYS.has(k) && !k.startsWith("rdfs:"))
      .map(([k, v]) => [k, String(v ?? "")]));
    setEditOpen(true);
  }, []);

  const saveTerm = useCallback(async () => {
    if (!selected) return;
    setMessage("");
    try {
      const fields: Record<string, string | null> = {};
      for (const [k, v] of editFields) if (k.trim()) fields[k.trim()] = v;
      const res = await fetch(`/api/ontology/term-node/${encodeURIComponent(selected.id)}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: editLabel, comment: editComment, fields }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`编辑词条「${editLabel || selected.id}」(${selected.id})`);
      setMessage("词条已保存");
      setEditOpen(false);
      markDirty();
      await load();
    } catch (error) {
      setMessage(`保存失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [selected, editLabel, editComment, editFields, log, load]);

  const deleteTerm = useCallback(async (n: TermNode) => {
    const refs = terms.filter((r) => isRel(r) && [String(r.properties?.domain ?? ""), String(r.properties?.range ?? "")].includes(n.id));
    const warn = refs.length
      ? `\n\n警告:${refs.length} 个关系词条引用了它(${refs.map((r) => displayName(r)).join("、")}),删除后引用将悬空。`
      : "";
    if (!window.confirm(`删除词条「${displayName(n)}」?进入回收站(软删,可在左栏「回收站」恢复)。${warn}`)) return;
    setMessage("");
    try {
      const res = await fetch(`/api/ontology/term-node/${encodeURIComponent(n.id)}`, { method: "DELETE" });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? res.status);
      log(`删除词条「${displayName(n)}」(${n.id})→ 回收站`);
      setMessage("已进回收站(软删)——可在左栏「回收站」恢复");
      markDirty();
      if (selectedName === n.id) { setSelectedName(null); setTab("list"); }
      await load();
    } catch (error) {
      setMessage(`删除失败:${error instanceof Error ? error.message : String(error)}`);
    }
  }, [selectedName, displayName, terms, isRel, log, load]);


  // demo terms 形态转换(画布数据源;name=localName,rel 带起点/终点)
  const d3Terms = useMemo<GraphTerm[]>(() => terms.map((n) => {
    const rel = n.type === "owl:ObjectProperty";
    return {
      name: localName(n.id),
      kind: rel ? "rel" : String(n.properties?.meta_domain ?? "class"),
      label: displayName(n),
      comment: String(n.properties?.["rdfs:comment"] ?? ""),
      domain: rel ? localName(String(n.properties?.domain ?? "")) : undefined,
      range: rel ? localName(String(n.properties?.range ?? "")) : undefined,
    };
  }), [terms, displayName]);

  const selectedKind = selected ? kindOf(selected) : null;
  const nkKindDesc = kinds.find((k) => k.key === nkKind)?.description;

  return (
    <div style={{ display: "flex", flex: 1, minHeight: 0, padding: 12, gap: 12, background: demo.pageBg, overflow: "auto" }}>
      {/* 左:说明横幅 + 词条关系图 */}
      <div style={{ flex: 1, minHeight: 460, display: "flex", flexDirection: "column", gap: 11 }}>
        <div style={{ ...section, flexShrink: 0 }}>
          <div style={{ ...mutedText, color: "#33507e" }}>
            类型层 = 本体词条,规定实例层能有什么。类词条逐个着色(与右侧清单圆点一致);关系词条在图上连成「起点 —关系→ 终点」。
            词条支持新建/编辑/删除,删除进回收站(retract 软删,可审计)。 <b>管理员直改模式</b>:变更即时生效并落溯源(操作有审计),不进提案/版本档案——需版本治理请走「编辑器→提交提案」。
          </div>
          <button
            onClick={() => void handleSaveGraph()}
            disabled={saveState === "saving"}
            style={{ flexShrink: 0, padding: "6px 12px", cursor: "pointer", borderRadius: 6, border: `1px solid ${demo.accent}`, color: saveState === "error" ? demo.red : demo.accent, background: graphDirty ? demo.accentSoft : "transparent", whiteSpace: "nowrap", fontSize: 12, fontWeight: 600 }}
          >
            {saveState === "saving" ? "保存中…" : saveState === "saved" ? "已保存 ✓" : saveState === "error" ? "保存失败,重试" : graphDirty ? "保存改动 ●" : "保存图谱"}
          </button>
        </div>
        <div style={{ flex: 1, minHeight: 0, position: "relative", overflow: "hidden", borderRadius: 10 }}>
<TermsGraphD3
              terms={d3Terms}
              kindColorOf={kindColorOf}
              selectedId={selectedName ? localName(selectedName) : null}
              onSelect={(name) => {
                const t = terms.find((x) => localName(x.id) === name);
                if (t) { setSelectedName(t.id); setTab("detail"); }
              }}
              onBlankClick={() => setSelectedName(null)}
            />
          <div style={{ position: "absolute", left: 14, bottom: 12, background: "rgba(255,255,255,.94)", border: `1px solid ${demo.borderStrong}`, borderRadius: 8, padding: "7px 11px", fontSize: 11, color: demo.muted, maxWidth: 220, maxHeight: 180, overflow: "auto" }}>
            <div style={{ fontWeight: 700, cursor: "pointer", userSelect: "none" }}
              onClick={() => setLegendOpen((v) => !v)}>图例 {legendOpen ? "▾" : "▸"}</div>
            {legendOpen && (
              <>
                <div style={{ display: "flex", alignItems: "center", gap: 6, padding: "1.5px 0" }}>
                  <span style={dot("#8ec5ff")} />业务对象(类)
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 6, padding: "1.5px 0" }}>
                  <span style={dot("#8fa3c4")} />业务关系
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* 右:三段(本体词条/详情/日志) */}
      <div style={{ width: "clamp(320px, 30vw, 400px)", flexShrink: 0, display: "flex", flexDirection: "column", minHeight: 0 }}>
        <div style={{ ...section, flex: 1, minHeight: 0, display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <div style={{ display: "flex", gap: 6, alignItems: "center", marginBottom: 9, flexShrink: 0 }}>
            <button style={rtab(tab === "list")} onClick={() => setTab("list")}>本体词条</button>
            <button style={rtab(tab === "detail")} onClick={() => setTab("detail")}>详情</button>
            <button style={rtab(tab === "log")} onClick={() => setTab("log")}>日志</button>
            <span style={{ flex: 1 }} />
            <button style={btnPrimary} onClick={openCreate}>+ 新建词条</button>
          </div>

          {kindFilter && (
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6, padding: "5px 9px", marginBottom: 6, borderRadius: 8, border: "1px solid rgba(54, 110, 244, 0.26)", background: "var(--ws-accent-soft, #eef3fb)", flexShrink: 0 }}>
              <span style={{ fontSize: 11.5, color: "rgba(0,0,0,0.85)" }}>只看:{kindName(kindFilter)}</span>
              <span style={{ cursor: "pointer", fontSize: 12, color: demo.muted, padding: "0 3px" }} onClick={() => setKindFilter(null)} title="清除种类过滤">×</span>
            </div>
          )}
          <input style={{ ...input, marginBottom: 6, flexShrink: 0 }} placeholder="搜索" value={search} onChange={(e) => setSearch(e.target.value)} />
          <div style={{ flex: 1, minHeight: 0, overflow: "auto", paddingRight: 6, scrollbarWidth: "thin", scrollbarColor: "#a9bee2 #eef3fb" as never }}>
            {tab === "list" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                {grouped.length === 0 && <div style={mutedText}>暂无词条;点「+ 新建词条」创建。</div>}
                {grouped.map(({ key, items }) => (
                  <div key={key}>
                    <div style={{ fontSize: 11.5, fontWeight: 700, color: demo.muted, margin: "6px 0 4px" }}>{kindName(key)} · {items.length}</div>
                    {items.map((n) => (
                      <div key={n.id} style={{ ...section, position: "relative", padding: "7px 9px", cursor: "pointer", marginBottom: 4, borderColor: selectedName === n.id ? demo.accent : demo.border, background: demo.panelBg }}
                        onClick={() => openDetail(n)}>
                        <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                          <span style={dot(termColor(n))} />
                          <b style={{ fontSize: 12.5, color: demo.title }}>{displayName(n)}</b>
                        </div>
                        <div style={{ fontSize: 10.5, color: demo.muted, marginTop: 2 }}>
                          {isRel(n)
                            ? `${localName(String(n.properties?.domain ?? "…"))} → ${localName(String(n.properties?.range ?? "…"))}`
                            : `类 · ${localName(n.id)}`}
                        </div>
                        {!isRel(n) && onJumpToInstances && (
                          <span
                            style={{ position: "absolute", right: 8, top: 8, fontSize: 10.5, color: demo.accent, cursor: "pointer", padding: "1px 6px", borderRadius: 6, border: "1px solid rgba(54, 110, 244, 0.2)", background: "var(--ws-accent-soft, #eef3fb)" }}
                            title="跳到实例层,画布只看该类型的业务对象"
                            onClick={(e) => { e.stopPropagation(); onJumpToInstances(n.id); }}
                          >看实例 →</span>
                        )}
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}

            {tab === "detail" && (!selected ? (
              <div style={mutedText}>从清单或图上选择一个词条。</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                  <span style={dot(selectedKind?.color ?? "#5b8def")} />
                  <b style={{ fontSize: 15, color: demo.title }}>{displayName(selected)}</b>
                </div>
                <div style={mutedText}>{kindName(String(selected.properties?.meta_domain ?? ""))} · {localName(selected.id)}{isRel(selected) ? " · 关系" : ""}</div>
                {String(selected.properties?.["rdfs:comment"] || "")
                  ? <div style={defBox}><b>定义</b> · {String(selected.properties["rdfs:comment"])}</div>
                  : null}
                {isRel(selected) && (() => {
                  const dKey = String(selected.properties?.domain ?? "");
                  const rKey = String(selected.properties?.range ?? "");
                  const dTerm = terms.find((n) => !isRel(n) && [n.id, n.content, localName(n.id)].includes(dKey));
                  const rTerm = terms.find((n) => !isRel(n) && [n.id, n.content, localName(n.id)].includes(rKey));
                  const dLabel = dTerm ? displayName(dTerm) : dKey || "—";
                  const rLabel = rTerm ? displayName(rTerm) : rKey || "—";
                  return (
                    <>
                      <div style={kvGrid}>
                        <b>起点</b><span style={{ color: demo.textStrong }}>{dLabel}{dTerm ? `(${localName(dTerm.id)})` : ""}</span>
                        <b>终点</b><span style={{ color: demo.textStrong }}>{rLabel}{rTerm ? `(${localName(rTerm.id)})` : ""}</span>
                      </div>
                      <div style={{ ...defBox, marginTop: 0 }}>
                        <b>读作</b> · {dLabel} —{displayName(selected)}→ {rLabel}
                      </div>
                    </>
                  );
                })()}
                <div style={{ fontSize: 10.5, color: demo.dim, fontWeight: 700, letterSpacing: 1 }}>字段值</div>
                {fieldEntries.length === 0 ? (
                  <div style={mutedText}>该词条无字段值。</div>
                ) : (
                  <div style={kvGrid}>
                    {fieldEntries.map(([k, v]) => (
                      <span key={k} style={{ display: "contents" }}>
                        <b>{k}</b>
                        <span style={{ color: demo.textStrong }}>{String(v ?? "")}</span>
                      </span>
                    ))}
                  </div>
                )}
                <div style={{ display: "flex", gap: 6 }}>
                  <button style={btnBase} onClick={() => openEditor(selected)}>编辑</button>
                  <button style={btnDanger} onClick={() => deleteTerm(selected)}>删除词条</button>
                </div>
                <div style={{ fontSize: 10.5, color: demo.dim, fontWeight: 700, letterSpacing: 1, marginTop: 4 }}>挂接的业务关系</div>
                {attachedRels.length === 0 && <div style={mutedText}>无。</div>}
                {attachedRels.map((r) => (
                  <div key={r.id} style={edgeLine} onClick={() => openDetail(r)}>
                    <span style={dot("#8fa3c4")} />
                    <span>{displayName(selected)} —{displayName(r)}→ {localName(String(r.properties?.range ?? "…"))}</span>
                  </div>
                ))}
              </div>
            ))}

            {tab === "log" && (
              <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                {logs.length === 0 && <div style={mutedText}>本会话暂无操作;新建/编辑/删除词条动作会记录在此。</div>}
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

          {message && <div style={{ marginTop: 8, fontSize: 11.5, flexShrink: 0, color: message.startsWith("已") || message.startsWith("词条已") ? demo.green : demo.red, wordBreak: "break-all" }}>{message}</div>}
        </div>
      </div>

      {/* 新建词条弹窗 */}
      {showCreate && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setShowCreate(false)}>
          <div style={{ width: 620, background: "#fff", borderRadius: 12, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: 20, display: "flex", flexDirection: "column", gap: 10 }}
            onClick={(e) => e.stopPropagation()}>
            <b style={{ fontSize: 14, color: demo.title }}>新建词条(类型层)</b>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              种类(来自元层,可在「元层」页新建)
              <select style={input} value={nkKind} onChange={(e) => setNkKind(e.target.value)}>
                {kinds.map((k) => <option key={k.key} value={k.key}>{k.name}</option>)}
              </select>
            </label>
            {nkKindDesc && <div style={{ ...mutedText, marginTop: -6 }}>{nkKindDesc}</div>}
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              词条名({nkKind === "rel" ? "camelCase" : "字母/下划线"})
              <input style={input} placeholder={nkKind === "rel" ? "如 followFlow / hasEvent" : "如 RuleEquipDown / ActionCheckPM"} value={nkName} onChange={(e) => setNkName(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              中文名
              <input style={input} placeholder="如 设备停机触发调查" value={nkLabel} onChange={(e) => setNkLabel(e.target.value)} />
            </label>
            {nkKind === "rel" && (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
                  起点类(domain)
                  <input style={input} value={nkDomain} onChange={(e) => setNkDomain(e.target.value)} />
                </label>
                <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
                  终点类(range)
                  <input style={input} value={nkRange} onChange={(e) => setNkRange(e.target.value)} />
                </label>
              </div>
            )}
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              定义 / 说明
              <textarea style={{ ...input, minHeight: 64, resize: "vertical" }} value={nkComment} onChange={(e) => setNkComment(e.target.value)} />
            </label>
            {(kinds.find((k) => k.key === nkKind)?.fields ?? []).length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <div style={{ fontSize: 12, color: demo.muted }}>字段模板(类型层新建该种类词条时的表单)</div>
                {(kinds.find((k) => k.key === nkKind)?.fields ?? []).map((f) => (
                  <label key={f.k} style={{ display: "flex", flexDirection: "column", gap: 3, fontSize: 11.5, color: demo.muted }}>
                    {f.k}({f.t === "select" ? `下拉:${(f.opts ?? []).join("/")}` : f.t === "area" ? "多行文本" : "文本"})
                    {f.t === "select" ? (
                      <select style={input} value={nkFieldVals[f.k] ?? ""}
                        onChange={(e) => setNkFieldVals((fv) => ({ ...fv, [f.k]: e.target.value }))}>
                        <option value="">— 选择 —</option>
                        {(f.opts ?? []).map((o) => <option key={o} value={o}>{o}</option>)}
                      </select>
                    ) : f.t === "area" ? (
                      <textarea style={{ ...input, minHeight: 52, resize: "vertical" }} value={nkFieldVals[f.k] ?? ""}
                        onChange={(e) => setNkFieldVals((fv) => ({ ...fv, [f.k]: e.target.value }))} />
                    ) : (
                      <input style={input} value={nkFieldVals[f.k] ?? ""}
                        onChange={(e) => setNkFieldVals((fv) => ({ ...fv, [f.k]: e.target.value }))} />
                    )}
                  </label>
                ))}
              </div>
            )}
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
              <button style={btnBase} onClick={() => setShowCreate(false)}>取消</button>
              <button style={btnPrimary} onClick={createTerm}>创建</button>
            </div>
          </div>
        </div>
      )}

      {/* K8: 局部回收站已移除——恢复/彻底删除统一走左栏「回收站」工作台 */}

      {/* 编辑词条弹窗 */}
      {editOpen && selected && (
        <div style={{ position: "fixed", inset: 0, zIndex: 90, background: "rgba(15,35,65,.35)", display: "flex", alignItems: "center", justifyContent: "center" }}
          onClick={() => setEditOpen(false)}>
          <div style={{ width: 560, background: "#fff", borderRadius: 12, boxShadow: "0 10px 32px rgba(15,35,65,.25)", padding: 20, display: "flex", flexDirection: "column", gap: 10 }}
            onClick={(e) => e.stopPropagation()}>
            <b style={{ fontSize: 14, color: demo.title }}>编辑词条 · {displayName(selected)}</b>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              中文名
              <input style={input} value={editLabel} onChange={(e) => setEditLabel(e.target.value)} />
            </label>
            <label style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: 12, color: demo.muted }}>
              定义 / 说明
              <textarea style={{ ...input, minHeight: 64, resize: "vertical" }} value={editComment} onChange={(e) => setEditComment(e.target.value)} />
            </label>
            <div style={{ fontSize: 12, color: demo.muted }}>字段值(行尾 × 可删除)</div>
            {editFields.map(([k, v], i) => (
              <div key={i} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <input style={{ ...input, flex: 1 }} value={k} placeholder="字段名"
                  onChange={(e) => setEditFields((rows) => rows.map((rr, j) => (j === i ? [e.target.value, rr[1]] : rr)))} />
                <input style={{ ...input, flex: 1 }} value={v} placeholder="值"
                  onChange={(e) => setEditFields((rows) => rows.map((rr, j) => (j === i ? [rr[0], e.target.value] : rr)))} />
                <button style={{ border: "none", color: demo.red, background: "transparent", cursor: "pointer" }}
                  onClick={() => setEditFields((rows) => rows.filter((_, j) => j !== i))}>×</button>
              </div>
            ))}
            <div>
              <button style={btnBase} onClick={() => setEditFields((rows) => [...rows, ["", ""]])}>＋ 加字段</button>
            </div>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 4 }}>
              <button style={btnBase} onClick={() => setEditOpen(false)}>取消</button>
              <button style={btnPrimary} onClick={saveTerm}>保存</button>
            </div>
          </div>
        </div>
      )}

      {/* 回收站说明:软删词条经 WS 广播从本视图移除;K6-C1 起墓碑跨重启保留,恢复走左栏「回收站」 */}
    </div>
  );
}
