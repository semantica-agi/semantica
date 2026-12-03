import { useEffect, useState } from "react";
import { BrainCircuit, Play, CheckCircle2, AlertCircle, Zap, Info, Trash2, Pencil, Plus } from "lucide-react";

type RuleRow = {
  id: string;
  name: string;
  definition: string;
  actions?: { type: string; fact?: string; event?: string }[];
  enabled: boolean;
  created_at?: string;
  updated_at?: string;
};

type EvalResult = {
  rule_id: string;
  name?: string;
  conclusions?: string[];
  action_types?: (string | null)[];
  error?: string;
};

type RuleEvent = { rule_name?: string; event?: string; ts?: string };

const SAMPLE_RULE = `IF subject_to(?lot, ?r) AND has_prop(?r, 阈值min, ?t) THEN breach(?lot, ?r)`;

export function RulesWorkspace() {
  const [rules, setRules] = useState<RuleRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<RuleRow | null>(null); // null=关弹窗; {id:""}=新建
  const [formName, setFormName] = useState("");
  const [formDef, setFormDef] = useState("");
  const [formActions, setFormActions] = useState("");
  const [saving, setSaving] = useState(false);
  const [evaluating, setEvaluating] = useState(false);
  const [results, setResults] = useState<EvalResult[] | null>(null);
  const [matched, setMatched] = useState<number | null>(null);
  const [events, setEvents] = useState<RuleEvent[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");

  async function refresh() {
    setError("");
    try {
      const r = await fetch("/api/rules");
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `状态码 ${r.status}`);
      setRules(d.rules || []);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void refresh(); }, []);

  // WS rule_event 触发日志(与实例层同一条 socket,按事件类型过滤)
  useEffect(() => {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${protocol}//${window.location.host}/ws/graph-updates`);
    socket.onmessage = (m) => {
      try {
        const message = JSON.parse(m.data);
        if (message.event !== "rule_event") return;
        setEvents((prev) => [message.data as RuleEvent, ...prev].slice(0, 20));
      } catch { /* 忽略非 JSON 帧 */ }
    };
    return () => socket.close();
  }, []);

  function openCreate() {
    setEditing({ id: "", name: "", definition: "", enabled: true } as RuleRow);
    setFormName("");
    setFormDef("");
    setFormActions("");
    setResults(null);
  }

  function openEdit(row: RuleRow) {
    setEditing(row);
    setFormName(row.name);
    setFormDef(row.definition);
    setFormActions(row.actions?.length ? JSON.stringify(row.actions, null, 2) : "");
    setResults(null);
  }

  async function handleSave() {
    if (!editing) return;
    setSaving(true);
    setError("");
    try {
      let actions: RuleRow["actions"] | undefined;
      if (formActions.trim()) {
        try { actions = JSON.parse(formActions); }
        catch { throw new Error("动作规格不是合法 JSON"); }
      }
      const payload = { name: formName, definition: formDef, actions };
      const isNew = !editing.id;
      const r = await fetch(isNew ? "/api/rules" : `/api/rules/${editing.id}`, {
        method: isNew ? "POST" : "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `状态码 ${r.status}`);
      setEditing(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggle(row: RuleRow) {
    setError("");
    try {
      const r = await fetch(`/api/rules/${row.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: !row.enabled }),
      });
      if (!r.ok) throw new Error((await r.json()).detail);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "切换失败");
    }
  }

  async function handleDelete(row: RuleRow) {
    if (!window.confirm(`删除规则「${row.name}」?此操作不可恢复。`)) return;
    setError("");
    try {
      const r = await fetch(`/api/rules/${row.id}`, { method: "DELETE" });
      if (!r.ok) throw new Error((await r.json()).detail);
      if (results) setResults((prev) => (prev || []).filter((x) => x.rule_id !== row.id));
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "删除失败");
    }
  }

  async function handleEvaluate(ids?: string[]) {
    setEvaluating(true);
    setError("");
    setResults(null);
    setMatched(null);
    try {
      const r = await fetch("/api/rules/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(ids ? { ids } : {}),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `状态码 ${r.status}`);
      setResults(d.results || []);
      setMatched(d.matched ?? 0);
    } catch (e) {
      setError(e instanceof Error ? e.message : "评估失败");
    } finally {
      setEvaluating(false);
    }
  }

  return (
    <div className="ws-page" style={{ flexDirection: "row" }}>
      {/* ── Left: 规则清单 ── */}
      <div style={{ width: "clamp(360px, 36vw, 520px)", flexShrink: 0, display: "flex", flexDirection: "column", borderRight: "1px solid var(--ws-border)", overflow: "hidden" }}>
        <div style={{ padding: "18px 20px 14px", borderBottom: "1px solid var(--ws-border)", flexShrink: 0, display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ width: 32, height: 32, borderRadius: 10, background: "var(--ws-accent-soft)", border: "1px solid var(--ws-border-strong)", display: "grid", placeItems: "center", color: "var(--ws-accent)", flexShrink: 0 }}>
            <BrainCircuit size={16} />
          </div>
          <div style={{ flex: 1 }}>
            <div className="ws-eyebrow" style={{ marginBottom: 2 }}>IF..THEN 规则仓库</div>
            <div style={{ color: "var(--ws-text)", fontWeight: 700, fontSize: 15, lineHeight: 1 }}>规则</div>
          </div>
          <button className="ws-btn ws-btn--ghost" style={{ padding: "5px 10px", fontSize: 11 }} onClick={openCreate}>
            <Plus size={12} /> 新建规则
          </button>
        </div>

        <div className="ws-scroll" style={{ flex: 1, padding: "12px 16px", display: "flex", flexDirection: "column", gap: 8 }}>
          {error && (
            <div style={{ display: "flex", gap: 10, padding: "12px 14px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-red-soft)", border: "1px solid rgba(213, 73, 65,0.28)", color: "#d54941", fontSize: 13 }}>
              <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
              <div style={{ wordBreak: "break-all" }}>{error}</div>
            </div>
          )}
          {loading && [1, 2, 3].map((i) => <div key={i} className="ws-skeleton" style={{ height: 64 }} />)}
          {!loading && rules.length === 0 && (
            <div className="ws-empty">
              <div className="ws-empty-icon"><Info size={32} /></div>
              <div className="ws-empty-title">仓库为空</div>
              <div className="ws-empty-body">新建一条 IF..THEN 规则;规则持久化在 semantica-rules.json,重启后自动还原。</div>
            </div>
          )}
          {rules.map((row) => (
            <div key={row.id}
              onClick={() => { setSelectedId(row.id); void handleEvaluate([row.id]); }}
              style={{ padding: "12px 14px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-surface)", border: selectedId === row.id ? "1px solid var(--ws-accent)" : "1px solid var(--ws-border)", cursor: "pointer" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
                <span style={{ fontSize: 13, fontWeight: 700, color: "var(--ws-text)", flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{row.name}</span>
                <button
                  className="ws-pill ws-pill--mono"
                  style={{ fontSize: 10, cursor: "pointer", border: "none", color: row.enabled ? "#0e7c66" : "var(--ws-text-dim)", background: row.enabled ? "rgba(14,124,102,0.12)" : "rgba(0,0,0,0.06)" }}
                  title={row.enabled ? "点击停用" : "点击启用"}
                  onClick={(e) => { e.stopPropagation(); void handleToggle(row); }}>
                  {row.enabled ? "启用" : "停用"}
                </button>
                <button className="ws-btn ws-btn--ghost" style={{ padding: "3px 8px", fontSize: 11 }} title="编辑"
                  onClick={(e) => { e.stopPropagation(); openEdit(row); }}>
                  <Pencil size={11} />
                </button>
                <button className="ws-btn ws-btn--ghost" style={{ padding: "3px 8px", fontSize: 11, color: "#d54941" }} title="删除"
                  onClick={(e) => { e.stopPropagation(); handleDelete(row); }}>
                  <Trash2 size={11} />
                </button>
              </div>
              <code style={{ fontFamily: "'JetBrains Mono','Fira Code',monospace", fontSize: 11, color: "var(--ws-text-muted)", lineHeight: 1.6, wordBreak: "break-all", display: "block" }}>{row.definition}</code>
              <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 8 }}>
                {(row.actions?.length ?? 0) > 0 && <span className="ws-pill ws-pill--mono" style={{ fontSize: 10 }}>动作: {row.actions!.map((a) => a.type).join("/")}</span>}
                <button className="ws-btn ws-btn--ghost" style={{ padding: "3px 10px", fontSize: 11, marginLeft: "auto" }} disabled={evaluating}
                  onClick={(e) => { e.stopPropagation(); setSelectedId(row.id); void handleEvaluate([row.id]); }}>
                  <Play size={11} /> 评估
                </button>
              </div>
            </div>
          ))}
        </div>

        <div style={{ padding: "12px 16px", borderTop: "1px solid var(--ws-border)", flexShrink: 0 }}>
          <button className="ws-btn ws-btn--primary" style={{ width: "100%", justifyContent: "center" }} disabled={evaluating || rules.every((r) => !r.enabled)} onClick={() => handleEvaluate()}>
            {evaluating ? "评估中…" : <><Play size={14} /> 全部评估(启用规则)</>}
          </button>
        </div>
      </div>

      {/* ── Right: 结果 + 触发日志 ── */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ padding: "18px 24px 14px", borderBottom: "1px solid var(--ws-border)", flexShrink: 0, display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ fontSize: 15, fontWeight: 700, color: "var(--ws-text)" }}>评估结果</div>
          {matched !== null && !evaluating && (
            <div style={{ marginLeft: "auto", display: "flex", gap: 6 }}>
              <span className="ws-pill ws-pill--accent"><Zap size={9} /> 命中 {matched} 条</span>
            </div>
          )}
        </div>

        <div className="ws-scroll ws-padded" style={{ flex: 1, display: "flex", flexDirection: "column", gap: 12 }}>
          {evaluating && [1, 2].map((i) => <div key={i} className="ws-skeleton" style={{ height: 52 }} />)}
          {results && !evaluating && results.map((res) => (
            <div key={res.rule_id} className="ws-animate-in" style={{ padding: "12px 14px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-surface)", border: "1px solid var(--ws-border)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: res.error ? 0 : 8 }}>
                {res.error
                  ? <AlertCircle size={13} color="#d54941" />
                  : <CheckCircle2 size={13} color="var(--ws-green)" />}
                <span style={{ fontSize: 13, fontWeight: 700, color: "var(--ws-text)" }}>{res.name || res.rule_id}</span>
                {!res.error && <span className="ws-pill ws-pill--mono" style={{ fontSize: 10 }}>结论 {res.conclusions?.length ?? 0}</span>}
                {(res.action_types?.length ?? 0) > 0 && <span className="ws-pill ws-pill--mono" style={{ fontSize: 10 }}>动作 {res.action_types!.join("/")}</span>}
              </div>
              {res.error && <div style={{ fontSize: 12, color: "#d54941" }}>{res.error}</div>}
              {(res.conclusions?.length ?? 0) > 0 && (
                <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  {res.conclusions!.slice(0, 6).map((c, i) => (
                    <code key={`${c}-${i}`} style={{ fontFamily: "'JetBrains Mono','Fira Code',monospace", fontSize: 11, color: "var(--ws-text-muted)", wordBreak: "break-all" }}>{c}</code>
                  ))}
                  {(res.conclusions?.length ?? 0) > 6 && (
                    <span style={{ fontSize: 11, color: "var(--ws-text-dim)" }}>… 共 {(res.conclusions?.length ?? 0)} 条(回写边已实时写入图谱)</span>
                  )}
                </div>
              )}
            </div>
          ))}
          {!results && !evaluating && (
            <div className="ws-empty">
              <div className="ws-empty-icon"><Info size={32} /></div>
              <div className="ws-empty-title">准备就绪</div>
              <div className="ws-empty-body">评估会:① 把当前图谱导出为谓词事实(节点/边/属性,含实例层阈值数据);② 注入启用规则跑原生推理引擎;③ 命中后按动作回写图谱(assert 边实时出现在实例层画布)。</div>
            </div>
          )}

          <div>
            <div className="ws-eyebrow" style={{ marginBottom: 8 }}>触发日志(实时)</div>
            {events.length === 0 ? (
              <div style={{ fontSize: 12, color: "var(--ws-text-dim)" }}>暂无。规则命中且配置 emit_event 动作时,此处实时显示。</div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                {events.map((ev, i) => (
                  <div key={i} style={{ display: "flex", gap: 8, fontSize: 12, color: "var(--ws-text-muted)", padding: "6px 10px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-surface)", border: "1px solid var(--ws-border)" }}>
                    <span className="ws-pill ws-pill--accent" style={{ fontSize: 10 }}>{ev.event}</span>
                    <span style={{ fontWeight: 600, color: "var(--ws-text)" }}>{ev.rule_name}</span>
                    <span style={{ marginLeft: "auto", color: "var(--ws-text-dim)" }}>{ev.ts}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* ── 新建/编辑弹窗 ── */}
      {editing && (
        <div style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.5)", display: "grid", placeItems: "center", zIndex: 1000 }} onClick={() => setEditing(null)}>
          <div style={{ width: 640, maxHeight: "85vh", overflow: "auto", background: "var(--ws-surface)", border: "1px solid var(--ws-border-strong)", borderRadius: "var(--ws-radius)", padding: 20, display: "flex", flexDirection: "column", gap: 12 }} onClick={(e) => e.stopPropagation()}>
            <div style={{ fontSize: 15, fontWeight: 700, color: "var(--ws-text)" }}>{editing.id ? "编辑规则" : "新建规则"}</div>
            <div>
              <label className="ws-label">名称</label>
              <input className="ws-input" value={formName} onChange={(e) => setFormName(e.target.value)} placeholder="如 QTime 阈值批次告警" />
            </div>
            <div>
              <label className="ws-label">规则(IF..THEN,唯一判定语言)</label>
              <textarea className="ws-textarea" rows={3} value={formDef} onChange={(e) => setFormDef(e.target.value)} spellCheck={false} placeholder="IF <条件> [AND <条件>] THEN <结论>" />
              <div className="ws-body" style={{ marginTop: 4 }}>
                变量用 <code style={{ color: "var(--ws-accent)", fontSize: 11 }}>?var</code>。条件谓词来自图谱导出:边
                <code style={{ color: "var(--ws-accent)", fontSize: 11 }}> subject_to(L001, QT-OP01-P23)</code>、属性
                <code style={{ color: "var(--ws-accent)", fontSize: 11 }}> has_prop(QT-OP01-P23, 阈值min, 240)</code>。
              </div>
              <button className="ws-btn ws-btn--ghost" style={{ padding: "4px 10px", fontSize: 11, marginTop: 6 }} onClick={() => setFormDef(SAMPLE_RULE)}>
                插入示例(MES QTime)
              </button>
            </div>
            <div>
              <label className="ws-label">动作规格(可选 JSON;缺省 = 仅判定不回写)</label>
              <textarea className="ws-textarea" rows={5} value={formActions} onChange={(e) => setFormActions(e.target.value)} spellCheck={false} placeholder={`[{"type":"assert","fact":"breach(?lot, ?r)"},{"type":"emit_event","event":"qtime.breach"}]`} />
              <div className="ws-body" style={{ marginTop: 4 }}>type ∈ assert / retract / emit_event。命中动作经 P1 溯源落图,assert 边实时出现在实例层画布。</div>
            </div>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <button className="ws-btn ws-btn--ghost" onClick={() => setEditing(null)}>取消</button>
              <button className="ws-btn ws-btn--primary" disabled={saving || !formName.trim() || !formDef.trim()} onClick={handleSave}>
                {saving ? "保存中…" : "保存"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
