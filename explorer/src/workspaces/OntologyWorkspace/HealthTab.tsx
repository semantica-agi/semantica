import { useCallback, useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { Download, HeartPulse, Loader2, Wrench } from "lucide-react";
import { loadOntologyHealth, loadOntologyRegistry } from "./api";
import type { OntologyEntry, OntologyHealthResponse, HealthIssue } from "./types";

interface HealthTabProps {
  onFixInEditor?: (entityUri: string) => void;
}

export function HealthTab({ onFixInEditor }: HealthTabProps) {
  const [registry, setRegistry] = useState<OntologyEntry[]>([]);
  const [selectedUri, setSelectedUri] = useState("");
  const [health, setHealth] = useState<OntologyHealthResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    loadOntologyRegistry()
      .then((entries) => {
        if (cancelled) return;
        setRegistry(entries);
        setSelectedUri((current) => current || entries[0]?.uri || "");
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err instanceof Error ? err.message : "无法加载本体注册表。");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const [prevUri, setPrevUri] = useState(selectedUri);
  if (selectedUri !== prevUri) {
    setPrevUri(selectedUri);
    if (selectedUri) {
      setLoading(true);
      setError("");
    }
  }

  useEffect(() => {
    let ignore = false;
    async function fetchHealth() {
      if (!selectedUri) return;
      try {
        const data = await loadOntologyHealth(selectedUri);
        if (!ignore) setHealth(data);
      } catch {
        if (!ignore) setHealth(null);
      } finally {
        if (!ignore) setLoading(false);
      }
    }
    void fetchHealth();
    return () => { ignore = true; };
  }, [selectedUri]);

  const exportReport = useCallback(() => {
    if (!health) return;
    const blob = new Blob([JSON.stringify(health, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${health.name.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}-health.json`;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    setTimeout(() => URL.revokeObjectURL(url), 100);
  }, [health]);

  return (
    <div style={pageStyle}>
      <section style={heroStyle}>
        <h2 style={titleStyle}>
          <HeartPulse size={15} color="#1f7a4d" />
          质量与治理信号
        </h2>
        <p style={textStyle}>
          为所选本体评估完整性、一致性、SHACL 就绪度、对齐覆盖率
          与文档质量。
        </p>
        <div style={selectorShellStyle}>
          <label style={labelStyle}>本体</label>
          <select style={inputStyle} value={selectedUri} onChange={(event) => setSelectedUri(event.target.value)}>
            {registry.map((entry) => <option key={entry.uri} value={entry.uri}>{entry.name}</option>)}
          </select>
        </div>
      </section>

      {error ? <div style={errorStyle}>{error}</div> : null}

      {loading ? (
        <div style={loadingStyle}><Loader2 size={18} className="ws-spin" /> 正在计算健康度看板...</div>
      ) : health ? (
        <>
          <section style={scoreGridStyle}>
            <div style={scoreCardStyle}>
              <span style={scoreValueStyle}>{Math.round(health.total_score)}</span>
              <span style={mutedStyle}>总体健康度得分</span>
              <button style={secondaryButtonStyle} onClick={exportReport}><Download size={14} /> 导出报告</button>
            </div>
            {health.dimensions.map((dimension) => (
              <div key={dimension.key} style={dimensionCardStyle}>
                <div style={dimensionHeadStyle}>
                  <span style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 900 }}>{dimension.label}</span>
                  <span style={statusBadgeStyle(dimension.status)}>{dimension.status}</span>
                </div>
                <div style={barTrackStyle}>
                  <div style={{ ...barFillStyle, width: `${dimension.score}%`, background: dimensionColor(dimension.score, dimension.status) }} />
                </div>
                <div style={dimensionFootStyle}>
                  <span>{Math.round(dimension.score)} / 100</span>
                  <span>{dimension.detail}</span>
                </div>
              </div>
            ))}
          </section>

          <section style={cardStyle}>
            <h3 style={sectionTitleStyle}>可处理的问题</h3>
            <div style={issueListStyle}>
              {health.issues.map((issue) => (
                <IssueRow key={issue.id} issue={issue} onFixInEditor={onFixInEditor} />
              ))}
              {!health.issues.length ? <p style={mutedStyle}>该本体未报告可处理的问题。</p> : null}
            </div>
          </section>
        </>
      ) : (
        <div style={emptyStyle}>请选择一个本体以计算健康度信号。</div>
      )}
    </div>
  );
}

function IssueRow({ issue, onFixInEditor }: { issue: HealthIssue; onFixInEditor?: (entityUri: string) => void }) {
  return (
    <div style={issueRowStyle}>
      <div style={severityDotStyle(issue.severity)} />
      <div>
        <div style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{issue.entity_label || issue.category}</div>
        <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 13, lineHeight: 1.45 }}>{issue.message}</div>
        {issue.entity_uri ? <div style={monoStyle}>{issue.entity_uri}</div> : null}
      </div>
      <span style={categoryStyle}>{issue.category}</span>
      {issue.entity_uri ? (
        <button style={smallButtonStyle} onClick={() => onFixInEditor?.(issue.entity_uri || "")}>
          <Wrench size={13} />
          在编辑器中修复
        </button>
      ) : (
        <div />
      )}
    </div>
  );
}

function dimensionColor(score: number, status: string) {
  if (status === "unavailable") return "rgba(0, 0, 0, 0.6)";
  if (score >= 80) return "#2ba471";
  if (score >= 55) return "#e37318";
  return "#d54941";
}

function statusBadgeStyle(status: string): CSSProperties {
  const color = status === "ok" ? "#2ba471" : status === "unavailable" ? "rgba(0, 0, 0, 0.6)" : "#e37318";
  return {
    color,
    background: `${color}18`,
    border: `1px solid ${color}30`,
    borderRadius: 999,
    padding: "2px 7px",
    fontSize: 10,
    fontWeight: 900,
    textTransform: "uppercase",
  };
}

function severityDotStyle(severity: string): CSSProperties {
  const color = severity === "critical" ? "#d54941" : severity === "warning" ? "#e37318" : "#0052d9";
  return { width: 10, height: 10, borderRadius: "50%", background: color, boxShadow: `0 0 18px ${color}55`, marginTop: 5 };
}

const pageStyle: CSSProperties = { height: "100%", overflow: "auto", padding: 22, display: "flex", flexDirection: "column", gap: 16 };
const heroStyle: CSSProperties = { display: "flex", alignItems: "baseline", gap: 12, padding: "12px 18px", border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 16, background: "linear-gradient(135deg, rgba(255, 255, 255,0.94), rgba(255, 255, 255,0.9))", flexWrap: "wrap" };
const titleStyle: CSSProperties = { margin: 0, display: "inline-flex", alignItems: "center", gap: 7, color: "rgba(0, 0, 0, 0.9)", fontSize: 17, letterSpacing: "-0.02em", whiteSpace: "nowrap" };
const textStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.6)", lineHeight: 1.5, fontSize: 12.5 };
const selectorShellStyle: CSSProperties = { minWidth: 320, display: "flex", alignItems: "center", gap: 10, marginLeft: "auto" };
const labelStyle: CSSProperties = { color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontWeight: 800, textTransform: "uppercase", letterSpacing: "0.08em", whiteSpace: "nowrap" };
const inputStyle: CSSProperties = { width: "100%", boxSizing: "border-box", border: "1px solid rgba(54, 110, 244,0.14)", borderRadius: 12, padding: "10px 12px", background: "rgba(255, 255, 255,0.8)", color: "rgba(0, 0, 0, 0.9)" };
const scoreGridStyle: CSSProperties = { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 12 };
const scoreCardStyle: CSSProperties = { padding: 18, borderRadius: 20, background: "rgba(255, 255, 255,0.88)", border: "1px solid rgba(0, 82, 217,0.2)", display: "flex", flexDirection: "column", gap: 10 };
const scoreValueStyle: CSSProperties = { color: "#1f7a4d", fontSize: 52, lineHeight: 1, fontWeight: 950, letterSpacing: "-0.06em" };
const dimensionCardStyle: CSSProperties = { padding: 16, borderRadius: 18, background: "rgba(255, 255, 255,0.78)", border: "1px solid rgba(54, 110, 244,0.12)" };
const dimensionHeadStyle: CSSProperties = { display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 8, marginBottom: 12 };
const barTrackStyle: CSSProperties = { height: 8, borderRadius: 999, background: "rgba(0, 0, 0, 0.06)", overflow: "hidden" };
const barFillStyle: CSSProperties = { height: "100%", borderRadius: 999 };
const dimensionFootStyle: CSSProperties = { display: "flex", flexDirection: "column", gap: 6, color: "rgba(0, 0, 0, 0.6)", fontSize: 12, marginTop: 10 };
const cardStyle: CSSProperties = { padding: 18, border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 20, background: "rgba(255, 255, 255,0.78)" };
const sectionTitleStyle: CSSProperties = { margin: "0 0 14px", color: "rgba(0, 0, 0, 0.9)", fontSize: 16 };
const issueListStyle: CSSProperties = { display: "flex", flexDirection: "column", gap: 8 };
const issueRowStyle: CSSProperties = { display: "grid", gridTemplateColumns: "14px 1fr auto auto", gap: 12, alignItems: "start", padding: 12, borderRadius: 14, background: "rgba(0, 0, 0, 0.03)", border: "1px solid rgba(54, 110, 244,0.08)" };
const categoryStyle: CSSProperties = { color: "#1f7a4d", border: "1px solid rgba(0, 82, 217,0.22)", borderRadius: 999, padding: "4px 8px", fontSize: 10, fontWeight: 900 };
const smallButtonStyle: CSSProperties = { display: "inline-flex", gap: 6, alignItems: "center", border: "1px solid rgba(54, 110, 244,0.16)", borderRadius: 10, padding: "7px 9px", background: "rgba(54, 110, 244,0.08)", color: "rgba(0, 0, 0, 0.9)", cursor: "pointer", fontWeight: 800 };
const secondaryButtonStyle: CSSProperties = { display: "inline-flex", gap: 8, alignItems: "center", justifyContent: "center", border: "1px solid rgba(54, 110, 244,0.16)", borderRadius: 12, padding: "10px 12px", background: "rgba(54, 110, 244,0.08)", color: "rgba(0, 0, 0, 0.9)", cursor: "pointer", fontWeight: 900 };
const monoStyle: CSSProperties = { marginTop: 4, color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontFamily: "JetBrains Mono, monospace", wordBreak: "break-all" };
const mutedStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.6)", fontSize: 13 };
const loadingStyle: CSSProperties = { display: "inline-flex", alignItems: "center", gap: 8, color: "rgba(0, 0, 0, 0.6)", padding: 18 };
const emptyStyle: CSSProperties = { color: "rgba(0, 0, 0, 0.6)", padding: 22 };
const errorStyle: CSSProperties = { display: "flex", alignItems: "center", gap: 8, padding: 12, borderRadius: 14, color: "#d54941", background: "rgba(213, 73, 65,0.1)", border: "1px solid rgba(213, 73, 65,0.18)" };
