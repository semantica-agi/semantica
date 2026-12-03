/**
 * K8: 全局回收站工作台 —— 左栏一级入口,四类已删数据聚合页。
 * 词条 / 业务对象 / 关系 / 种类 各一个 tab;支持单条恢复、批量勾选恢复/彻底删除。
 * 数据源 GET /api/recycle;恢复/清除调各域既有端点(本页只做编排)。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Trash2, RotateCcw, XCircle, CheckSquare, Square } from "lucide-react";
import { demo, btnBase, btnDanger, mutedText } from "./demoTheme";

type Category = "terms" | "instances" | "edges" | "kinds";
type TabKey = Category | "all";

interface RecycleItem {
  id: string;
  label: string;
  meta: string;
  cat: Category;
  raw: Record<string, unknown>;
  deletedAt?: string;
  cascadedTerms?: string[];
}

const TAB_DEFS: { key: TabKey; label: string }[] = [
  { key: "all", label: "全部" },
  { key: "terms", label: "词条" },
  { key: "instances", label: "业务对象" },
  { key: "edges", label: "关系" },
  { key: "kinds", label: "种类" },
];

const ENDPOINTS: Record<Category, { restore: (id: string) => string; purge: (id: string) => string }> = {
  terms: {
    restore: (id) => `/api/ontology/term-node/${encodeURIComponent(id)}/restore`,
    purge: (id) => `/api/ontology/term-node/${encodeURIComponent(id)}/purge`,
  },
  instances: {
    restore: (id) => `/api/instances/node/${encodeURIComponent(id)}/restore`,
    purge: (id) => `/api/instances/node/${encodeURIComponent(id)}/purge`,
  },
  edges: {
    restore: (id) => `/api/instances/edge/${encodeURIComponent(id)}/restore`,
    purge: (id) => `/api/instances/edge/${encodeURIComponent(id)}/purge`,
  },
  kinds: {
    restore: (id) => `/api/meta/domains/${encodeURIComponent(id)}/restore`,
    purge: (id) => `/api/meta/domains/${encodeURIComponent(id)}/purge`,
  },
};

// URI → 本地名(如 http://..#ontology/WENT_THROUGH → WENT_THROUGH)
const localName = (v: unknown): string => {
  const s = String(v ?? "");
  const part = s.split("#").pop()!.split("/").pop()!;
  return part || s;
};

const CAT_ZH: Record<Category, string> = { terms: "词条", instances: "业务对象", edges: "关系", kinds: "种类" };

function itemsOf(data: Record<string, unknown> | null, cat: TabKey): RecycleItem[] {
  if (!data) return [];
  if (cat === "all") {
    return (["terms", "instances", "edges", "kinds"] as Category[]).flatMap((c) => itemsOf(data, c));
  }
  const arr = (data[cat] as Array<Record<string, unknown>>) ?? [];
  return arr.map((r) => {
    if (cat === "terms") {
      return {
        cat,
        raw: r,
        id: String(r.id ?? ""),
        label: String(r.label ?? r.content ?? r.id ?? ""),
        meta: `${String(r.type ?? "")} · 回收于 ${String(r.retracted_at ?? r.deleted_at ?? "—")}`,
        deletedAt: r.retracted_at ? String(r.retracted_at) : undefined,
      };
    }
    if (cat === "instances") {
      return {
        cat,
        raw: r,
        id: String(r.id ?? ""),
        label: String(r.content ?? r.id ?? ""),
        meta: `${String(r.type ?? "")} · ${String(r.id ?? "")}`,
        deletedAt: r.deleted_at ? String(r.deleted_at) : undefined,
      };
    }
    if (cat === "edges") {
      return {
        cat,
        raw: r,
        id: String(r.id ?? ""),
        label: `${localName(r.source)} —${localName(r.type)}→ ${localName(r.target)}`,
        meta: `关系 · 回收于 ${String(r.deleted_at ?? "—")}`,
        deletedAt: r.deleted_at ? String(r.deleted_at) : undefined,
      };
    }
    return {
      cat,
      id: String(r.id ?? ""),
      label: String(r.name ?? r.id ?? ""),
      meta: `种类(自定义模板)· 关联词条 ${((r.cascaded_terms as string[]) ?? []).length}`,
      deletedAt: r.deleted_at ? String(r.deleted_at) : undefined,
      cascadedTerms: (r.cascaded_terms as string[]) ?? [],
    };
  });
}

export function RecycleBinWorkspace() {
  const [tab, setTab] = useState<TabKey>("terms");
  const [data, setData] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [detailItem, setDetailItem] = useState<RecycleItem | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch("/api/recycle");
      if (res.ok) setData(await res.json());
    } catch { /* noop */ } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const items = useMemo(() => itemsOf(data, tab), [data, tab]);
  const counts = (data?.counts as Record<string, number> | undefined) ?? {};
  const allCount = (counts.terms ?? 0) + (counts.instances ?? 0) + (counts.edges ?? 0) + (counts.kinds ?? 0);

  const notify = (text: string) => {
    setMessage(text);
    window.dispatchEvent(new Event("k8-recycle-changed")); // 左栏徽标刷新
  };

  const call = async (url: string, method: string) => {
    const res = await fetch(url, { method, headers: { "Content-Type": "application/json" } });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(String(body.detail ?? res.status));
    }
  };

  // K9: 智能恢复——对象带级联关系(二选一);种类带级联词条+关系(二选一)
  const restoreItem = useCallback(async (cat: Category, item: RecycleItem) => {
    setBusy(true);
    try {
      const allEdges = ((data?.edges) as Array<{ id: string; source: string; target: string }> | undefined) ?? [];
      if (cat === "instances") {
        const related = allEdges.filter((e) => e.source === item.id || e.target === item.id);
        if (related.length) {
          const withEdges = window.confirm(`「${item.label}」名下有 ${related.length} 条已回收关系。\n确定 = 节点与关系一并恢复;取消 = 仅恢复节点(关系留在回收站)。`);
          await call(ENDPOINTS.instances.restore(item.id), "POST");
          if (withEdges) for (const e of related) await call(ENDPOINTS.edges.restore(e.id), "POST").catch(() => undefined);
        } else {
          await call(ENDPOINTS.instances.restore(item.id), "POST");
        }
      } else if (cat === "kinds") {
        const cascaded = item.cascadedTerms ?? [];
        const termIds = (((data?.terms) as Array<{ id: string }> | undefined) ?? [])
          .filter((t2) => cascaded.includes(t2.id)).map((t2) => t2.id);
        const relatedEdges = allEdges.filter((e) => termIds.includes(String(e.source)) || termIds.includes(String(e.target)));
        if (termIds.length || relatedEdges.length) {
          const withAll = window.confirm(`该种类含 ${termIds.length} 个词条、${relatedEdges.length} 条关系在回收站。\n确定 = 种类与词条/关系一并恢复;取消 = 仅恢复种类(词条/关系留在回收站)。`);
          await call(ENDPOINTS.kinds.restore(item.id), "POST");
          if (withAll) {
            for (const tid of termIds) await call(ENDPOINTS.terms.restore(tid), "POST").catch(() => undefined);
            for (const e of relatedEdges) await call(ENDPOINTS.edges.restore(e.id), "POST").catch(() => undefined);
          }
        } else {
          await call(ENDPOINTS.kinds.restore(item.id), "POST");
        }
      } else {
        await call(ENDPOINTS[cat].restore(item.id), "POST");
      }
      notify(`已恢复 ${item.label || item.id}`);
      await load();
    } catch (e) { setMessage(`恢复失败: ${(e as Error).message}`); } finally { setBusy(false); }
  }, [data, load]);

  const purgeOne = useCallback(async (cat: Category, id: string) => {
    if (!window.confirm(`彻底删除 ${id}?此操作不可恢复。`)) return;
    setBusy(true);
    try {
      await call(ENDPOINTS[cat].purge(id), "POST");
      notify(`已彻底删除 ${id}`);
      await load();
    } catch (e) { setMessage(`删除失败: ${(e as Error).message}`); } finally { setBusy(false); }
  }, [load]);

  const batchRestore = useCallback(async () => {
    if (!selected.size) return;
    setBusy(true);
    let ok = 0, fail = 0;
    for (const item of items.filter((i) => selected.has(i.id))) {
      try { await call(ENDPOINTS[item.cat].restore(item.id), "POST"); ok += 1; }
      catch { fail += 1; }
    }
    setBusy(false);
    setSelected(new Set());
    notify(`批量恢复完成:${ok} 成功${fail ? `,${fail} 失败` : ""}`);
    await load();
  }, [selected, items, load]);

  const batchPurge = useCallback(async () => {
    if (!selected.size) return;
    if (!window.confirm(`彻底删除选中的 ${selected.size} 项?不可恢复。`)) return;
    setBusy(true);
    let ok = 0, fail = 0;
    for (const item of items.filter((i) => selected.has(i.id))) {
      try { await call(ENDPOINTS[item.cat].purge(item.id), "POST"); ok += 1; }
      catch { fail += 1; }
    }
    setBusy(false);
    setSelected(new Set());
    notify(`批量删除完成:${ok} 成功${fail ? `,${fail} 失败` : ""}`);
    await load();
  }, [selected, items, load]);

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const allSelected = items.length > 0 && items.every((i) => selected.has(i.id));

  return (
    <div style={{ padding: "16px 18px", display: "flex", flexDirection: "column", gap: 14, height: "100%", boxSizing: "border-box" }}>
      {/* 分类 pill(约束模具蓝 pill 语言) */}
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexShrink: 0 }}>
        {TAB_DEFS.map(({ key, label }) => (
          <button key={key}
            style={{ ...btnBase, background: tab === key ? "rgba(0, 82, 217, 0.1)" : "rgba(255,255,255,0.88)", color: tab === key ? "#0052d9" : demo.muted, borderColor: tab === key ? "rgba(0, 82, 217, 0.35)" : demo.border, fontWeight: tab === key ? 700 : 500 }}
            onClick={() => { setTab(key); setSelected(new Set()); }}>
            {label} · {key === "all" ? allCount : counts[key] ?? 0}
          </button>
        ))}
        <div style={{ flex: 1 }} />
        {selected.size > 0 && (
          <>
            <span style={{ fontSize: 11.5, color: demo.muted, alignSelf: "center" }}>已选 {selected.size} 项</span>
            <button style={{ ...btnBase, color: "#0e7c66", borderColor: "#0e7c66" }} disabled={busy}
              onClick={() => void batchRestore()}>
              <CheckSquare size={13} /> 批量恢复
            </button>
            <button style={btnDanger} disabled={busy} onClick={() => void batchPurge()}>
              <XCircle size={13} /> 批量彻底删除
            </button>
          </>
        )}
      </div>

      {message && (
        <div style={{ flexShrink: 0, padding: "7px 12px", fontSize: 12, background: "#eaf3fd", border: "1px solid #bcd4f7", borderRadius: 8, color: "#0b6bcb" }}>
          {message}
        </div>
      )}

      {/* 列表(直接铺在白卡容器内,不做嵌套卡) */}
      <div style={{ flex: 1, minHeight: 0, overflowY: "auto" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 14px", borderBottom: `1px solid ${demo.border}` }}>
          <button style={{ border: "none", background: "transparent", cursor: "pointer", display: "flex", alignItems: "center", gap: 4, fontSize: 11.5, color: demo.muted }}
            onClick={() => setSelected(allSelected ? new Set() : new Set(items.map((i) => i.id)))}>
            {allSelected ? <CheckSquare size={13} color="#0052d9" /> : <Square size={13} />}
            全选
          </button>
        </div>
        {loading ? (
          <div style={{ padding: 24, ...mutedText }}>加载中…</div>
        ) : items.length === 0 ? (
          <div style={{ padding: "28px 24px", ...mutedText }}>
            回收站是空的。删除的{TAB_DEFS.find((t) => t.key === tab)?.label}都会先移到这里,随时可恢复——可以放心删。
          </div>
        ) : (
          items.map((i) => (
            <div key={i.id}
              style={{ display: "flex", alignItems: "center", gap: 10, padding: "9px 14px", borderBottom: `1px solid ${demo.border}` }}>
              <button style={{ border: "none", background: "transparent", cursor: "pointer", display: "flex" }}
                onClick={() => toggle(i.id)} title="选中">
                {selected.has(i.id) ? <CheckSquare size={15} color="#0052d9" /> : <Square size={15} color={demo.muted} />}
              </button>
              <div style={{ flex: 1, minWidth: 0, display: "flex", alignItems: "center", gap: 10 }}>
                <button style={{ border: "none", background: "transparent", cursor: "pointer", padding: 0, fontSize: 12.5, color: demo.title, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", textAlign: "left" }}
                  title="点击查看详情"
                  onClick={() => setDetailItem(i)}>
                  {i.label}
                </button>
                <span style={{ flexShrink: 0, fontSize: 10, padding: "2px 8px", borderRadius: 999, background: "rgba(0, 82, 217, 0.08)", color: "#0052d9" }}>{CAT_ZH[i.cat]}</span>
                <span style={{ flexShrink: 0, fontSize: 10.5, color: demo.muted }}>
                  {i.deletedAt ? new Date(i.deletedAt).toLocaleString() : "—"}
                </span>
              </div>
              <button style={{ ...btnBase, color: "#0e7c66", borderColor: "#0e7c66", whiteSpace: "nowrap" }} disabled={busy}
                onClick={() => void restoreItem(i.cat, i)}>
                <RotateCcw size={12} /> 恢复
              </button>
              <button style={{ ...btnDanger, whiteSpace: "nowrap" }} disabled={busy}
                onClick={() => void purgeOne(i.cat, i.id)}>
                彻底删除
              </button>
            </div>
          ))
        )}
      </div>
      {detailItem && (
        <div style={{ position: "fixed", inset: 0, background: "rgba(0, 0, 0, 0.55)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 1000 }}
          onClick={() => setDetailItem(null)}>
          <div style={{ background: "#ffffff", borderRadius: 12, padding: "20px 24px", minWidth: 420, maxWidth: 560, maxHeight: "76vh", overflowY: "auto" }}
            onClick={(e) => e.stopPropagation()}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
              <div style={{ fontSize: 15, fontWeight: 700, color: demo.title }}>回收详情 · {CAT_ZH[detailItem.cat]}</div>
              <button style={{ border: "none", background: "transparent", cursor: "pointer", fontSize: 14, color: demo.muted }}
                onClick={() => setDetailItem(null)}>✕</button>
            </div>
            {(() => {
              const r = detailItem.raw ?? {};
              const row = (k: string, v: unknown) => (
                <div key={k} style={{ display: "flex", gap: 10, padding: "7px 0", borderBottom: "1px solid rgba(0, 82, 217, 0.08)", fontSize: 12.5 }}>
                  <span style={{ width: 76, flexShrink: 0, color: demo.muted }}>{k}</span>
                  <span style={{ color: demo.title, wordBreak: "break-all" }}>{String(v ?? "—")}</span>
                </div>
              );
              return (
                <div>
                  {row("名称", detailItem.label)}
                  {row("ID", r.id)}
                  {detailItem.cat === "edges" && row("起点", r.source)}
                  {detailItem.cat === "edges" && row("关系类型", r.type)}
                  {detailItem.cat === "edges" && row("终点", r.target)}
                  {detailItem.cat === "terms" && row("词条类型", r.type)}
                  {detailItem.cat === "instances" && row("实例类型", r.type)}
                  {detailItem.cat === "kinds" && row("级联词条", (detailItem.cascadedTerms ?? []).join("、") || "无")}
                  {row("回收时间", detailItem.deletedAt ? new Date(detailItem.deletedAt).toLocaleString() : "—")}
                </div>
              );
            })()}
            <div style={{ display: "flex", gap: 8, marginTop: 16, justifyContent: "flex-end" }}>
              <button style={{ ...btnBase, color: "#0e7c66", borderColor: "#0e7c66" }} disabled={busy}
                onClick={() => { const it = detailItem; setDetailItem(null); void restoreItem(it.cat, it); }}>
                <RotateCcw size={12} /> 恢复
              </button>
              <button style={btnDanger} disabled={busy}
                onClick={() => { const it = detailItem; setDetailItem(null); void purgeOne(it.cat, it.id); }}>
                彻底删除
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
