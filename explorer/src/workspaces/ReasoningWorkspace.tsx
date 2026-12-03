import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { BrainCircuit, Play, RotateCcw, CheckCircle2, AlertCircle, Zap, GitBranch, Info } from "lucide-react";

const SAMPLE_FACTS = `inhibits(Metformin, mTOR)
causes(mTOR, Neurodegeneration)
treats(Metformin, Diabetes)`;

const SAMPLE_RULE = `IF inhibits(Metformin, mTOR) AND causes(mTOR, Neurodegeneration) THEN candidate(Metformin, Alzheimer's)`;

const TEMPLATES = [
  {
    label: "药物候选",
    facts: `inhibits(Metformin, mTOR)\ncauses(mTOR, Neurodegeneration)\ntreats(Metformin, Diabetes)`,
    rule: `IF inhibits(Metformin, mTOR) AND causes(mTOR, Neurodegeneration) THEN candidate(Metformin, Alzheimer's)`,
  },
  {
    label: "基因 → 疾病",
    facts: `expressed_in(BRCA1, Breast)\nmutated_in(BRCA1, Cancer)\nassociated_with(Breast, Cancer)`,
    rule: `IF mutated_in(X, Cancer) AND expressed_in(X, Y) THEN risk_gene(X, Y)`,
  },
  {
    label: "通路激活",
    facts: `activates(EGF, EGFR)\ndownstream_of(MAPK, EGFR)\ndownstream_of(AKT, EGFR)`,
    rule: `IF activates(X, EGFR) AND downstream_of(Y, EGFR) THEN activates(X, Y)`,
  },
];

export function ReasoningWorkspace() {
  const queryClient = useQueryClient();
  const [facts, setFacts] = useState(SAMPLE_FACTS);
  const [rules, setRules] = useState(SAMPLE_RULE);
  const [applyToGraph, setApplyToGraph] = useState(true);
  const [result, setResult] = useState<{
    inferred_facts?: string[];
    rules_fired?: number;
    added_edges?: number;
    mutated?: boolean;
  } | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [error, setError] = useState("");

  async function handleRun() {
    setIsRunning(true);
    setError("");
    setResult(null);
    try {
      const response = await fetch("/api/reason", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          facts: facts.split(/\r?\n/).map((l) => l.trim()).filter(Boolean),
          rules: rules.split(/\r?\n/).map((l) => l.trim()).filter(Boolean),
          mode: "forward",
          apply_to_graph: applyToGraph,
        }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || `状态码 ${response.status}`);
      if (response.status === 207) setError(data.message || "警告：推理部分成功。");
      setResult(data);
      if (data.mutated) queryClient.invalidateQueries({ queryKey: ["graph", "full-load"] });
    } catch (e) {
      setError(e instanceof Error ? e.message : "推理失败");
    } finally {
      setIsRunning(false);
    }
  }

  function loadTemplate(t: (typeof TEMPLATES)[number]) {
    setFacts(t.facts);
    setRules(t.rule);
    setResult(null);
    setError("");
  }

  function handleReset() {
    setFacts(SAMPLE_FACTS);
    setRules(SAMPLE_RULE);
    setResult(null);
    setError("");
  }

  // B5: 规则仓库桥——载入/存入,格式与手贴完全一致
  const [repoMsg, setRepoMsg] = useState("");

  async function loadFromRepo() {
    setRepoMsg("");
    try {
      const r = await fetch("/api/rules?enabled=true");
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail || `状态码 ${r.status}`);
      const defs: string[] = (d.rules || []).map((x: { definition: string }) => x.definition);
      if (defs.length === 0) { setRepoMsg("仓库中没有启用规则。"); return; }
      if (rules.trim() && !window.confirm("载入将覆盖当前规则文本,继续?")) return;
      setRules(defs.join("\n"));
      setRepoMsg(`已载入 ${defs.length} 条仓库规则。`);
    } catch (e) {
      setRepoMsg(`载入失败: ${e instanceof Error ? e.message : "未知错误"}`);
    }
  }

  async function saveToRepo() {
    setRepoMsg("");
    const lines = rules.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    if (lines.length === 0) { setRepoMsg("规则文本为空。"); return; }
    let ok = 0; const fails: string[] = [];
    for (let i = 0; i < lines.length; i++) {
      try {
        const r = await fetch("/api/rules", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: `推理演练场 Rule ${i + 1}`, definition: lines[i] }),
        });
        if (!r.ok) { const d = await r.json(); fails.push(`第 ${i + 1} 行: ${d.detail || r.status}`); }
        else ok++;
      } catch { fails.push(`第 ${i + 1} 行: 网络错误`); }
    }
    setRepoMsg(fails.length ? `存入 ${ok} 条,失败 ${fails.length} 条(${fails[0]}${fails.length > 1 ? " …" : ""})` : `已存入 ${ok} 条规则。`);
  }

  return (
    <div className="ws-page" style={{ flexDirection: "row" }}>
      {/* ── Left: Input panel ── */}
      <div style={{ width: "clamp(320px, 33vw, 480px)", flexShrink: 0, display: "flex", flexDirection: "column", borderRight: "1px solid var(--ws-border)", overflow: "hidden" }}>
        {/* Header */}
        <div style={{ padding: "18px 20px 14px", borderBottom: "1px solid var(--ws-border)", flexShrink: 0 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 2 }}>
            <div style={{ width: 32, height: 32, borderRadius: 10, background: "var(--ws-accent-soft)", border: "1px solid var(--ws-border-strong)", display: "grid", placeItems: "center", color: "var(--ws-accent)", flexShrink: 0 }}>
              <BrainCircuit size={16} />
            </div>
            <div>
              <div className="ws-eyebrow" style={{ marginBottom: 2 }}>前向链接</div>
              <div style={{ color: "var(--ws-text)", fontWeight: 700, fontSize: 15, lineHeight: 1 }}>推理引擎</div>
            </div>
          </div>
        </div>

        {/* Templates */}
        <div style={{ padding: "12px 16px 10px", borderBottom: "1px solid var(--ws-border)", flexShrink: 0 }}>
          <div className="ws-eyebrow" style={{ marginBottom: 8 }}>快速模板</div>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {TEMPLATES.map((t) => (
              <button key={t.label} className="ws-btn ws-btn--ghost" style={{ padding: "5px 10px", fontSize: 11 }} onClick={() => loadTemplate(t)}>
                {t.label}
              </button>
            ))}
          </div>
          <div className="ws-eyebrow" style={{ margin: "10px 0 8px" }}>规则仓库</div>
          <div style={{ display: "flex", gap: 6 }}>
            <button className="ws-btn ws-btn--ghost" style={{ padding: "5px 10px", fontSize: 11 }} title="把启用规则填入上方规则文本框" onClick={loadFromRepo}>
              载入仓库规则
            </button>
            <button className="ws-btn ws-btn--ghost" style={{ padding: "5px 10px", fontSize: 11 }} title="把规则文本框按行逐条存入规则仓库(持久化)" onClick={saveToRepo}>
              存入仓库
            </button>
          </div>
          {repoMsg && <div className="ws-body" style={{ marginTop: 6, fontSize: 11 }}>{repoMsg}</div>}
        </div>

        {/* Input area */}
        <div className="ws-scroll ws-padded" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div>
            <label className="ws-label">事实</label>
            <div className="ws-body" style={{ marginBottom: 8 }}>每行一条事实，使用 <code style={{ color: "var(--ws-accent)", fontSize: 11 }}>predicate(subject, object)</code> 形式。</div>
            <textarea
              className="ws-textarea"
              value={facts}
              onChange={(e) => setFacts(e.target.value)}
              rows={6}
              spellCheck={false}
            />
          </div>

          <div>
            <label className="ws-label">规则</label>
            <div className="ws-body" style={{ marginBottom: 8 }}>使用 <code style={{ color: "var(--ws-amber)", fontSize: 11 }}>IF … AND … THEN …</code> 语法。若推理服务不可用，将回退到内置匹配器。</div>
            <textarea
              className="ws-textarea"
              value={rules}
              onChange={(e) => setRules(e.target.value)}
              rows={5}
              spellCheck={false}
            />
          </div>

          {/* Apply toggle */}
          <label style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer", padding: "10px 12px", borderRadius: "var(--ws-radius-sm)", border: "1px solid var(--ws-border)", background: applyToGraph ? "var(--ws-green-soft)" : "var(--ws-surface)" }}>
            <div style={{ position: "relative", width: 36, height: 20, flexShrink: 0 }}>
              <input
                type="checkbox"
                checked={applyToGraph}
                onChange={(e) => setApplyToGraph(e.target.checked)}
                style={{ opacity: 0, position: "absolute", inset: 0, cursor: "pointer", margin: 0 }}
              />
              <div style={{ position: "absolute", inset: 0, borderRadius: 999, background: applyToGraph ? "var(--ws-green)" : "rgba(0, 0, 0, 0.12)", transition: "background 180ms ease" }} />
              <div style={{ position: "absolute", top: 3, left: applyToGraph ? 19 : 3, width: 14, height: 14, borderRadius: 999, background: "#fff", transition: "left 180ms ease", boxShadow: "0 1px 4px rgba(0,0,0,0.2)" }} />
            </div>
            <div>
              <div style={{ fontSize: 13, fontWeight: 700, color: applyToGraph ? "#2ba471" : "var(--ws-text-muted)" }}>将推断事实写入图谱</div>
              <div style={{ fontSize: 11, color: "var(--ws-text-dim)" }}>推断的二元事实将作为边添加</div>
            </div>
          </label>

          {/* Actions */}
          <div style={{ display: "flex", gap: 8 }}>
            <button
              className="ws-btn ws-btn--primary"
              onClick={handleRun}
              disabled={isRunning}
              style={{ flex: 1, justifyContent: "center" }}
            >
              {isRunning
                ? <><span className="ws-spin" style={{ display: "inline-block" }}><Zap size={15} /></span>运行中…</>
                : <><Play size={14} />运行推理</>}
            </button>
            <button className="ws-btn ws-btn--ghost" onClick={handleReset} title="重置为默认值">
              <RotateCcw size={14} />
            </button>
          </div>
        </div>
      </div>

      {/* ── Right: Results panel ── */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden" }}>
        <div style={{ padding: "18px 24px 14px", borderBottom: "1px solid var(--ws-border)", flexShrink: 0, display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ fontSize: 15, fontWeight: 700, color: "var(--ws-text)" }}>推理结果</div>
          {result && !isRunning && (
            <div style={{ marginLeft: "auto", display: "flex", gap: 6 }}>
              <span className="ws-pill ws-pill--accent">
                <Zap size={9} /> 触发 {result.rules_fired ?? 0} 条规则
              </span>
              <span className="ws-pill ws-pill--green">
                <GitBranch size={9} /> 新增 {result.added_edges ?? 0} 条边
              </span>
              {result.mutated
                ? <span className="ws-pill ws-pill--green">图谱已更新</span>
                : <span className="ws-pill ws-pill--mono">仅预览</span>}
            </div>
          )}
        </div>

        <div className="ws-scroll ws-padded" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {error && (
            <div className="ws-animate-in" style={{ display: "flex", gap: 10, padding: "12px 14px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-red-soft)", border: "1px solid rgba(213, 73, 65,0.28)", color: "#d54941", fontSize: 13 }}>
              <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
              <div>{error}</div>
            </div>
          )}

          {isRunning && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {[1,2,3,4].map((i) => <div key={i} className="ws-skeleton" style={{ height: 52 }} />)}
            </div>
          )}

          {result && !isRunning && (
            <div className="ws-animate-in">
              {(result.inferred_facts ?? []).length === 0 ? (
                <div className="ws-empty">
                  <div className="ws-empty-icon"><CheckCircle2 size={32} /></div>
                  <div className="ws-empty-title">推理完成</div>
                  <div className="ws-empty-body">当前规则集与事实未推断出新的事实。</div>
                </div>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                  {result.inferred_facts!.map((fact, i) => (
                    <div key={`${fact}-${i}`} style={{ display: "flex", alignItems: "flex-start", gap: 10, padding: "12px 14px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-surface)", border: "1px solid var(--ws-border)" }}>
                      <div style={{ width: 20, height: 20, borderRadius: 6, background: "var(--ws-green-soft)", border: "1px solid rgba(43, 164, 113,0.28)", display: "grid", placeItems: "center", flexShrink: 0, marginTop: 1 }}>
                        <CheckCircle2 size={11} color="var(--ws-green)" />
                      </div>
                      <code style={{ fontFamily: "'JetBrains Mono','Fira Code',monospace", fontSize: 12, color: "var(--ws-text)", lineHeight: 1.6, wordBreak: "break-all" }}>{fact}</code>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {!result && !isRunning && !error && (
            <div className="ws-empty">
              <div className="ws-empty-icon"><Info size={32} /></div>
              <div className="ws-empty-title">准备就绪</div>
              <div className="ws-empty-body">在左侧输入事实与规则，然后点击“运行推理”即可在此查看推断结果。</div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
