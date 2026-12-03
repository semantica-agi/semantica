import { useState, useEffect, useMemo, useRef } from "react";
import { Scale, Search, ArrowRight, Info } from "lucide-react";

type OutcomeKind = "approved" | "rejected" | "deferred" | "pending" | string;

function outcomeColor(outcome: string) {
  const o = (outcome ?? "").toLowerCase();
  if (o.includes("approv") || o.includes("accept")) return { color: "#2ba471", bg: "var(--ws-green-soft)", border: "rgba(43, 164, 113,0.3)" };
  if (o.includes("reject") || o.includes("denied") || o.includes("fail"))  return { color: "#d54941", bg: "var(--ws-red-soft)",   border: "rgba(213, 73, 65,0.3)" };
  if (o.includes("defer") || o.includes("pending") || o.includes("review")) return { color: "#e37318", bg: "var(--ws-amber-soft)", border: "rgba(227, 115, 24,0.3)" };
  return { color: "var(--ws-text-muted)", bg: "rgba(0, 0, 0, 0.04)", border: "rgba(0, 0, 0, 0.1)" };
}

function OutcomeBadge({ outcome }: { outcome: OutcomeKind }) {
  const c = outcomeColor(outcome);
  return (
    <span style={{ display: "inline-block", padding: "2px 8px", borderRadius: 999, fontSize: 10, fontWeight: 800, letterSpacing: "0.08em", textTransform: "uppercase", color: c.color, background: c.bg, border: `1px solid ${c.border}` }}>
      {outcome || "未知"}
    </span>
  );
}

interface ChainStep {
  id: string;
  relationship: string;
  content?: string;
  type?: string;
  [key: string]: unknown;
}

const NODE_ACCENTS = ["#0052d9","#2ba471","#e37318","#7b53d8","#d54941","#366ef4","#5e3ab8"];

function ChainNode({ step, index }: { step: ChainStep; index: number }) {
  const accent = NODE_ACCENTS[index % NODE_ACCENTS.length];
  return (
    <div style={{ padding: "14px 16px", borderRadius: "var(--ws-radius)", background: "var(--ws-surface)", border: `1px solid ${accent}28`, borderLeft: `3px solid ${accent}`, position: "relative" }}>
      {step.type && (
        <div style={{ fontFamily: "monospace", fontSize: 10, fontWeight: 700, letterSpacing: "0.1em", textTransform: "uppercase", color: accent, marginBottom: 5 }}>
          {step.type}
        </div>
      )}
      <div style={{ color: "var(--ws-text)", fontSize: 13, fontWeight: 600 }}>{step.content || step.id}</div>
      {step.id && step.id !== step.content && (
        <div style={{ fontFamily: "monospace", fontSize: 10, color: "var(--ws-text-dim)", marginTop: 3 }}>{step.id}</div>
      )}
    </div>
  );
}

function RelEdge({ label }: { label: string }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 0, padding: "2px 0" }}>
      <div style={{ width: 2, height: 10, background: "var(--ws-border)" }} />
      <div style={{ display: "flex", alignItems: "center", gap: 6, padding: "3px 10px", borderRadius: 999, background: "var(--ws-accent-soft)", border: "1px solid var(--ws-border-strong)", maxWidth: 260 }}>
        <ArrowRight size={10} color="var(--ws-accent)" />
        <span style={{ fontSize: 10, fontWeight: 700, color: "var(--ws-accent)", letterSpacing: "0.06em", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{label}</span>
      </div>
      <div style={{ width: 2, height: 10, background: "var(--ws-border)" }} />
    </div>
  );
}

function CausalFlow({ chain, loading }: { chain: ChainStep[]; loading: boolean }) {
  if (loading) return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {[1,2,3].map((i) => <div key={i} className="ws-skeleton" style={{ height: 68 }} />)}
    </div>
  );
  if (!chain.length) return (
    <div className="ws-empty">
      <div className="ws-empty-icon"><Info size={28} /></div>
      <div className="ws-empty-title">暂无链路步骤</div>
      <div className="ws-empty-body">未找到该决策的因果链步骤。</div>
    </div>
  );
  return (
    <div style={{ display: "flex", flexDirection: "column" }}>
      {chain.map((step, i) => (
        <div key={`${step.id}-${i}`}>
          <ChainNode step={step} index={i} />
          {i < chain.length - 1 && <RelEdge label={chain[i + 1]?.relationship || "→"} />}
        </div>
      ))}
    </div>
  );
}

export function DecisionWorkspace() {
  const [decisions, setDecisions] = useState<{ decision_id: string; category?: string; outcome?: string }[]>([]);
  const [selected, setSelected] = useState<{ decision_id: string; category?: string; outcome?: string } | null>(null);
  const [chain, setChain] = useState<ChainStep[]>([]);
  const [chainLoading, setChainLoading] = useState(false);
  const [listLoading, setListLoading] = useState(true);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [precedents, setPrecedents] = useState<Array<{ decision_id: string; category?: string; outcome?: string; scenario?: string }> | null>(null);
  const [compliance, setCompliance] = useState<{ compliant?: boolean; violations?: unknown[] } | null>(null);

  // Tracks the active chain request so stale responses from rapid selections are ignored.
  const chainCtrlRef = useRef<AbortController | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setListLoading(true);
    setError("");
    fetch("/api/decisions", { signal: ctrl.signal })
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const data = await r.json();
        if (r.status === 207) setError(data.message || "警告：加载决策时仅部分成功。");
        return data;
      })
      .then((data) => {
        if (ctrl.signal.aborted) return;
        setDecisions(data);
        if (data.length > 0) void loadChain(data[0]);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setError(e instanceof Error ? e.message : "加载决策失败。");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setListLoading(false);
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Cancel any in-flight chain request when the workspace unmounts.
  useEffect(() => () => { chainCtrlRef.current?.abort(); }, []);

  async function loadChain(d: { decision_id: string; category?: string; outcome?: string }) {
    chainCtrlRef.current?.abort();
    const ctrl = new AbortController();
    chainCtrlRef.current = ctrl;

    setSelected(d);
    setChainLoading(true);
    setChain([]);
    setPrecedents(null);
    setCompliance(null);
    setError("");
    // K12: 先例匹配 + 合规检查与因果链并行拉取(页面副标题承诺的能力)
    fetch(`/api/decisions/${encodeURIComponent(d.decision_id)}/precedents`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => { if (!ctrl.signal.aborted && Array.isArray(data)) setPrecedents(data); })
      .catch(() => undefined);
    fetch(`/api/decisions/${encodeURIComponent(d.decision_id)}/compliance`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => { if (!ctrl.signal.aborted && data) setCompliance(data); })
      .catch(() => undefined);
    try {
      const res = await fetch(`/api/decisions/${encodeURIComponent(d.decision_id)}/chain`, { signal: ctrl.signal });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (res.status === 207 && !ctrl.signal.aborted) {
        setError(data.message || "警告：加载因果链时仅部分成功。");
      }
      if (!ctrl.signal.aborted) setChain(data.chain || []);
    } catch (e) {
      if (e instanceof Error && e.name !== "AbortError") {
        setError(e.message);
      }
    } finally {
      if (!ctrl.signal.aborted) setChainLoading(false);
    }
  }

  const filtered = useMemo(() => {
    const q = filter.toLowerCase().trim();
    if (!q) return decisions;
    return decisions.filter((d) =>
      d.decision_id.toLowerCase().includes(q) ||
      (d.category ?? "").toLowerCase().includes(q) ||
      (d.outcome ?? "").toLowerCase().includes(q)
    );
  }, [decisions, filter]);

  return (
    <div className="ws-page" style={{ flexDirection: "row" }}>
      {/* ── Sidebar list ── */}
      <div className="ws-sidebar" style={{ width: 290 }}>
        <div className="ws-sidebar-header">
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
            <div style={{ width: 30, height: 30, borderRadius: 9, background: "var(--ws-accent-soft)", border: "1px solid var(--ws-border-strong)", display: "grid", placeItems: "center", color: "var(--ws-accent)", flexShrink: 0 }}>
              <Scale size={15} />
            </div>
            <div style={{ color: "var(--ws-text)", fontSize: 14, fontWeight: 700 }}>决策</div>
            {decisions.length > 0 && !listLoading && (
              <span className="ws-pill ws-pill--mono" style={{ marginLeft: "auto" }}>{decisions.length}</span>
            )}
          </div>
          <div style={{ position: "relative" }}>
            <Search size={12} color="var(--ws-text-dim)" style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", pointerEvents: "none" }} />
            <input
              className="ws-input"
              type="text"
              placeholder="按 ID、类别、结果筛选…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              style={{ paddingLeft: 30, fontSize: 12 }}
            />
          </div>
        </div>

        <div className="ws-sidebar-body">
          {listLoading ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {[1,2,3,4,5].map((i) => <div key={i} className="ws-skeleton" style={{ height: 58 }} />)}
            </div>
          ) : filtered.length === 0 ? (
            <div className="ws-empty" style={{ padding: "28px 12px" }}>
              <div className="ws-empty-title">{decisions.length === 0 ? "暂无决策" : "无匹配项"}</div>
              <div className="ws-empty-body">{decisions.length === 0 ? "图谱中没有可用的决策。" : "请调整筛选条件。"}</div>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              {filtered.map((d) => {
                const active = selected?.decision_id === d.decision_id;
                return (
                  <button
                    key={d.decision_id}
                    className={`ws-list-item${active ? " ws-list-item--active" : ""}`}
                    onClick={() => void loadChain(d)}
                  >
                    <div style={{ fontWeight: 700, fontSize: 12, marginBottom: 5, color: active ? "rgba(0, 0, 0, 0.9)" : "var(--ws-text)" }}>
                      {d.decision_id}
                    </div>
                    <div style={{ display: "flex", alignItems: "center", gap: 5, flexWrap: "wrap" }}>
                      {d.category && <span style={{ fontSize: 10, color: "var(--ws-text-dim)" }}>{d.category}</span>}
                      {d.outcome && <OutcomeBadge outcome={d.outcome} />}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* ── Detail pane ── */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", position: "relative" }}>
        <div style={{ position: "absolute", inset: 0, background: "radial-gradient(ellipse 60% 40% at 70% 20%, rgba(0, 82, 217,0.04), transparent 55%)", pointerEvents: "none" }} />

        {error ? (
          <div style={{ padding: 12, borderRadius: 14, color: "#d54941", background: "rgba(213, 73, 65,0.1)", border: "1px solid rgba(213, 73, 65,0.18)", margin: "16px 16px 0 16px", zIndex: 2, position: "relative" }}>
            {error}
          </div>
        ) : null}

        {selected ? (
          <div className="ws-scroll ws-padded ws-animate-in" style={{ position: "relative", zIndex: 1 }}>
            {/* Decision header */}
            <div style={{ marginBottom: 28 }}>
              <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between", gap: 12, flexWrap: "wrap", marginBottom: 10 }}>
                <div>
                  <div className="ws-eyebrow" style={{ marginBottom: 6 }}>决策记录</div>
                  <h2 className="ws-title">{selected.decision_id}</h2>
                </div>
                {selected.outcome && <OutcomeBadge outcome={selected.outcome} />}
              </div>
              {selected.category && (
                <span className="ws-pill ws-pill--mono">{selected.category}</span>
              )}
            </div>

            {/* Chain section */}
            <div className="ws-card" style={{ padding: 22 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 20 }}>
                <div style={{ width: 8, height: 8, borderRadius: 999, background: "linear-gradient(135deg, var(--ws-accent), var(--ws-amber))", boxShadow: "0 0 10px rgba(0, 82, 217,0.4)" }} />
                <div style={{ color: "var(--ws-text)", fontSize: 14, fontWeight: 700 }}>因果链</div>
                {chain.length > 0 && !chainLoading && (
                  <span className="ws-pill ws-pill--accent" style={{ marginLeft: "auto" }}>{chain.length} 个步骤</span>
                )}
              </div>
              <CausalFlow chain={chain} loading={chainLoading} />
            </div>

            {/* 先例匹配 */}
            <div className="ws-card" style={{ padding: 22, marginTop: 16 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
                <div style={{ width: 8, height: 8, borderRadius: 999, background: "var(--ws-accent)" }} />
                <div style={{ color: "var(--ws-text)", fontSize: 14, fontWeight: 700 }}>先例匹配</div>
                {precedents !== null && (
                  <span className="ws-pill ws-pill--accent" style={{ marginLeft: "auto" }}>{precedents.length} 个同类先例</span>
                )}
              </div>
              {precedents === null ? (
                <div style={{ color: "var(--ws-text-dim)", fontSize: 12.5 }}>加载中…</div>
              ) : precedents.length === 0 ? (
                <div style={{ color: "var(--ws-text-dim)", fontSize: 12.5 }}>没有找到同类先例(按类别与场景词匹配)。</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {precedents.map((p) => (
                    <div key={p.decision_id} style={{ padding: "10px 12px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-surface)", border: "1px solid var(--ws-border)" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <span style={{ fontSize: 12.5, fontWeight: 700, color: "var(--ws-text)" }}>{p.decision_id}</span>
                        {p.category && <span className="ws-pill ws-pill--mono" style={{ fontSize: 10 }}>{p.category}</span>}
                        {p.outcome && <OutcomeBadge outcome={p.outcome} />}
                      </div>
                      {p.scenario && <div style={{ marginTop: 5, fontSize: 11.5, color: "var(--ws-text-muted)" }}>{p.scenario}</div>}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* 合规检查 */}
            <div className="ws-card" style={{ padding: 22, marginTop: 16 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
                <div style={{ width: 8, height: 8, borderRadius: 999, background: compliance?.compliant ? "#0e7c66" : "var(--ws-amber)" }} />
                <div style={{ color: "var(--ws-text)", fontSize: 14, fontWeight: 700 }}>合规检查</div>
                {compliance && (
                  <span className="ws-pill ws-pill--mono" style={{ marginLeft: "auto", fontSize: 10 }}>
                    {compliance.compliant ? "合规" : `${(compliance.violations ?? []).length} 项待处理`}
                  </span>
                )}
              </div>
              {compliance === null ? (
                <div style={{ color: "var(--ws-text-dim)", fontSize: 12.5 }}>加载中…</div>
              ) : compliance.compliant ? (
                <div style={{ color: "#0e7c66", fontSize: 12.5 }}>✓ 未发现合规违规。</div>
              ) : (compliance.violations ?? []).length === 0 ? (
                <div style={{ color: "var(--ws-text-dim)", fontSize: 12.5 }}>无违规记录。</div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  {compliance.violations!.map((v, idx) => (
                    <div key={idx} style={{ padding: "8px 12px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-red-soft)", border: "1px solid rgba(213, 73, 65,0.25)", fontSize: 12, color: "#d54941" }}>
                      {typeof v === "string" ? v : JSON.stringify(v)}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", position: "relative", zIndex: 1 }}>
            <div className="ws-empty">
              <div className="ws-empty-icon"><Scale size={32} /></div>
              <div className="ws-empty-title">未选择决策</div>
              <div className="ws-empty-body">从列表中选择一个决策，以查看其因果链和元数据。</div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
