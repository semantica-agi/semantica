import { useCallback, useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";
import { GitMerge, Loader2, Sparkles, Trash2 } from "lucide-react";
import {
  loadAlignments,
  loadOntologyRegistry,
  removeAlignment,
  saveAlignment,
  suggestAlignments,
} from "./api";
import type { AlignmentRelation, AlignmentSuggestion, OntologyAlignment, OntologyEntry } from "./types";

const RELATIONS: AlignmentRelation[] = [
  "owl:equivalentClass",
  "owl:equivalentProperty",
  "skos:exactMatch",
  "skos:closeMatch",
  "skos:broadMatch",
  "skos:narrowMatch",
  "skos:relatedMatch",
];

const RELATION_COLORS: Record<AlignmentRelation, string> = {
  "owl:equivalentClass": "#2ba471",
  "owl:equivalentProperty": "#2ba471",
  "skos:exactMatch": "#1f7a4d",
  "skos:closeMatch": "#0052d9",
  "skos:broadMatch": "#e37318",
  "skos:narrowMatch": "#e37318",
  "skos:relatedMatch": "#5e3ab8",
};

export function AlignmentsTab() {
  const [registry, setRegistry] = useState<OntologyEntry[]>([]);
  const [alignments, setAlignments] = useState<OntologyAlignment[]>([]);
  const [suggestions, setSuggestions] = useState<AlignmentSuggestion[]>([]);
  const [sourceOntology, setSourceOntology] = useState("");
  const [targetOntology, setTargetOntology] = useState("");
  const [sourceUri, setSourceUri] = useState("");
  const [targetUri, setTargetUri] = useState("");
  const [relation, setRelation] = useState<AlignmentRelation>("skos:exactMatch");
  const [confidence, setConfidence] = useState(0.86);
  const [provenance, setProvenance] = useState("");
  const [source, setSource] = useState("本体中心");
  const [reviewer, setReviewer] = useState("");
  const [threshold, setThreshold] = useState(0.68);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const reload = useCallback(async () => {
    setError("");
    const [registryResult, alignmentResult] = await Promise.allSettled([
      loadOntologyRegistry(),
      loadAlignments(),
    ]);

    const errors: string[] = [];
    if (registryResult.status === "fulfilled") {
      setRegistry(registryResult.value);
      setSourceOntology((current) => current || registryResult.value[0]?.uri || "");
      setTargetOntology((current) => current || registryResult.value[1]?.uri || registryResult.value[0]?.uri || "");
    } else {
      errors.push(registryResult.reason instanceof Error ? registryResult.reason.message : "无法加载本体注册表。");
    }
    if (alignmentResult.status === "fulfilled") {
      setAlignments(alignmentResult.value);
    } else {
      errors.push(alignmentResult.reason instanceof Error ? alignmentResult.reason.message : "无法加载对齐。");
    }
    if (errors.length) setError(errors.join(" "));
  }, []);

  useEffect(() => {
    let ignore = false;
    async function fetchInitial() {
      const [registryResult, alignmentResult] = await Promise.allSettled([
        loadOntologyRegistry(),
        loadAlignments(),
      ]);
      if (ignore) return;

      const errors: string[] = [];
      if (registryResult.status === "fulfilled") {
        setRegistry(registryResult.value);
        setSourceOntology((current) => current || registryResult.value[0]?.uri || "");
        setTargetOntology((current) => current || registryResult.value[1]?.uri || registryResult.value[0]?.uri || "");
      } else {
        errors.push(registryResult.reason instanceof Error ? registryResult.reason.message : "无法加载本体注册表。");
      }
      if (alignmentResult.status === "fulfilled") {
        setAlignments(alignmentResult.value);
      } else {
        errors.push(alignmentResult.reason instanceof Error ? alignmentResult.reason.message : "无法加载对齐。");
      }
      if (errors.length) setError(errors.join(" "));
    }
    void fetchInitial();
    return () => { ignore = true; };
  }, []);

  const relationCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of alignments) {
      counts.set(item.relation, (counts.get(item.relation) ?? 0) + 1);
    }
    return counts;
  }, [alignments]);

  // Pairwise matrix: group alignments by (source_ontology, target_ontology) pair.
  const matrix = useMemo(() => {
    function ontologyOfUri(uri: string): string {
      for (const entry of registry) {
        if (uri === entry.uri || uri.startsWith(entry.uri + "#") || uri.startsWith(entry.uri + "/")) {
          return entry.uri;
        }
      }
      const hashIdx = uri.lastIndexOf("#");
      if (hashIdx > 0) return uri.substring(0, hashIdx);
      const slashIdx = uri.lastIndexOf("/");
      return slashIdx > 0 ? uri.substring(0, slashIdx) : uri;
    }
    const cells: Map<string, OntologyAlignment[]> = new Map();
    for (const alignment of alignments) {
      const key = `${ontologyOfUri(alignment.source_uri)}|||${ontologyOfUri(alignment.target_uri)}`;
      const bucket = cells.get(key) ?? [];
      bucket.push(alignment);
      cells.set(key, bucket);
    }
    return { ontologies: registry, cells };
  }, [registry, alignments]);

  const handleSave = useCallback(async () => {
    if (!sourceUri.trim() || !targetUri.trim()) {
      setError("请提供源实体和目标实体的 URI。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await saveAlignment({
        source_uri: sourceUri.trim(),
        target_uri: targetUri.trim(),
        relation,
        confidence,
        provenance: provenance || undefined,
        source: source || undefined,
        reviewer: reviewer || undefined,
      });
      setSourceUri("");
      setTargetUri("");
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法保存对齐。");
    } finally {
      setBusy(false);
    }
  }, [sourceUri, targetUri, relation, confidence, provenance, source, reviewer, reload]);

  const handleSuggest = useCallback(async () => {
    setBusy(true);
    setError("");
    try {
      const data = await suggestAlignments({
        source_ontology_uri: sourceOntology || undefined,
        target_ontology_uri: targetOntology || undefined,
        threshold,
        limit: 40,
      });
      setSuggestions(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法生成对齐建议。");
    } finally {
      setBusy(false);
    }
  }, [sourceOntology, targetOntology, threshold]);

  const handleAcceptSuggestion = useCallback((suggestion: AlignmentSuggestion) => {
    setSourceUri(suggestion.source_uri);
    setTargetUri(suggestion.target_uri);
    setRelation(suggestion.relation);
    setConfidence(Math.max(0.1, Math.min(1, suggestion.score)));
    setProvenance(suggestion.reason);
  }, []);

  const handleRemove = useCallback(async (id: string) => {
    setBusy(true);
    setError("");
    try {
      await removeAlignment(id);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法删除对齐。");
    } finally {
      setBusy(false);
    }
  }, [reload]);

  return (
    <div style={pageStyle}>
      <section style={heroStyle}>
        <h2 style={titleStyle}>
          <GitMerge size={15} color="#1f7a4d" />
          跨本体映射
        </h2>
        <p style={textStyle}>
          管理等价与 SKOS 匹配关系，包含置信度、来源说明、
          审核人信息以及基于标签的建议。
        </p>
        <div style={summaryGridStyle}>
          <Metric label="映射数" value={alignments.length} />
          <Metric label="关系数" value={relationCounts.size} />
          <Metric label="建议数" value={suggestions.length} />
        </div>
      </section>

      {error ? <div style={errorStyle}>{error}</div> : null}

      <div style={ephemeralBannerStyle}>
        对齐数据已自动持久化到本体 sidecar(随图谱文件保存),重启后自动还原。</div>

      {matrix.ontologies.length >= 2 ? (
        <section style={cardStyle}>
          <h3 style={sectionTitleStyle}>成对对齐矩阵</h3>
          <div style={{ overflowX: "auto" }}>
            <table style={matrixTableStyle}>
              <thead>
                <tr>
                  <th style={matrixCornerStyle} />
                  {matrix.ontologies.map((col) => (
                    <th key={col.uri} style={matrixColHeaderStyle}>{col.name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {matrix.ontologies.map((row) => (
                  <tr key={row.uri}>
                    <td style={matrixRowHeaderStyle}>{row.name}</td>
                    {matrix.ontologies.map((col) => {
                      const key = `${row.uri}|||${col.uri}`;
                      const cellItems = matrix.cells.get(key) ?? [];
                      const isDiag = row.uri === col.uri;
                      return (
                        <td key={col.uri} style={{ ...matrixCellStyle, background: isDiag ? "rgba(0, 0, 0, 0.015)" : undefined }}>
                          {isDiag ? <span style={mutedStyle}>—</span> : cellItems.length ? (
                            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                              {cellItems.map((item) => (
                                <span
                                  key={item.id}
                                  style={{ ...relationBadgeStyle, color: RELATION_COLORS[item.relation], borderColor: `${RELATION_COLORS[item.relation]}44`, cursor: "pointer", fontSize: 9 }}
                                  title={`${item.source_label} → ${item.target_label} (${Math.round(item.confidence * 100)}%)`}
                                  onClick={() => {
                                    setSourceUri(item.source_uri);
                                    setTargetUri(item.target_uri);
                                    setRelation(item.relation);
                                    setConfidence(item.confidence);
                                    setProvenance(item.provenance ?? "");
                                  }}
                                >
                                  {item.relation.split(":")[1]}
                                </span>
                              ))}
                            </div>
                          ) : <span style={{ color: "rgba(54, 110, 244,0.15)", fontSize: 12 }}>·</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p style={{ ...mutedStyle, marginTop: 10 }}>点击关系徽章可将其载入下方编辑器。</p>
        </section>
      ) : null}

      <div style={gridStyle}>
        <section style={cardStyle}>
          <h3 style={sectionTitleStyle}>创建或更新对齐</h3>
          <label style={labelStyle}>源实体 URI</label>
          <input style={inputStyle} value={sourceUri} onChange={(event) => setSourceUri(event.target.value)} />
          <label style={labelStyle}>目标实体 URI</label>
          <input style={inputStyle} value={targetUri} onChange={(event) => setTargetUri(event.target.value)} />
          <div style={twoColStyle}>
            <div>
              <label style={labelStyle}>关系</label>
              <select style={inputStyle} value={relation} onChange={(event) => setRelation(event.target.value as AlignmentRelation)}>
                {RELATIONS.map((item) => <option key={item}>{item}</option>)}
              </select>
            </div>
            <div>
              <label style={labelStyle}>置信度 {confidence.toFixed(2)}</label>
              <input
                type="range"
                min="0"
                max="1"
                step="0.01"
                value={confidence}
                onChange={(event) => setConfidence(Number(event.target.value))}
                style={{ width: "100%" }}
              />
            </div>
          </div>
          <label style={labelStyle}>来源说明</label>
          <textarea style={{ ...inputStyle, minHeight: 74, resize: "vertical" }} value={provenance} onChange={(event) => setProvenance(event.target.value)} />
          <div style={twoColStyle}>
            <div>
              <label style={labelStyle}>来源</label>
              <input style={inputStyle} value={source} onChange={(event) => setSource(event.target.value)} />
            </div>
            <div>
              <label style={labelStyle}>审核人</label>
              <input style={inputStyle} value={reviewer} onChange={(event) => setReviewer(event.target.value)} />
            </div>
          </div>
          <button style={primaryButtonStyle} disabled={busy} onClick={handleSave}>
            {busy ? <Loader2 size={14} className="ws-spin" /> : <GitMerge size={14} />}
            保存对齐
          </button>
        </section>

        <section style={cardStyle}>
          <h3 style={sectionTitleStyle}>生成对齐建议</h3>
          <div style={twoColStyle}>
            <div>
              <label style={labelStyle}>源本体</label>
              <select style={inputStyle} value={sourceOntology} onChange={(event) => setSourceOntology(event.target.value)}>
                <option value="">任意本体</option>
                {registry.map((entry) => <option key={entry.uri} value={entry.uri}>{entry.name}</option>)}
              </select>
            </div>
            <div>
              <label style={labelStyle}>目标本体</label>
              <select style={inputStyle} value={targetOntology} onChange={(event) => setTargetOntology(event.target.value)}>
                <option value="">任意本体</option>
                {registry.map((entry) => <option key={entry.uri} value={entry.uri}>{entry.name}</option>)}
              </select>
            </div>
          </div>
          <label style={labelStyle}>相似度阈值 {threshold.toFixed(2)}</label>
          <input
            type="range"
            min="0.25"
            max="0.95"
            step="0.01"
            value={threshold}
            onChange={(event) => setThreshold(Number(event.target.value))}
            style={{ width: "100%" }}
          />
          <button style={secondaryButtonStyle} disabled={busy} onClick={handleSuggest}>
            <Sparkles size={14} />
            生成对齐建议
          </button>
          <div style={suggestionListStyle}>
            {suggestions.map((item) => (
              <button key={`${item.source_uri}-${item.target_uri}-${item.relation}`} style={suggestionStyle} onClick={() => handleAcceptSuggestion(item)}>
                <span style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{item.source_label}</span>
                <span style={{ color: RELATION_COLORS[item.relation] }}>{item.relation}</span>
                <span style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{item.target_label}</span>
                <span style={{ color: "rgba(0, 0, 0, 0.6)" }}>{Math.round(item.score * 100)}%</span>
              </button>
            ))}
            {!suggestions.length ? <p style={mutedStyle}>运行建议功能以查看排序后的候选映射。</p> : null}
          </div>
        </section>
      </div>

      <section style={cardStyle}>
        <h3 style={sectionTitleStyle}>已记录的对齐</h3>
        <div style={tableStyle}>
          {alignments.map((item) => (
            <div key={item.id} style={rowStyle}>
              <div>
                <div style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{item.source_label || item.source_uri}</div>
                <div style={monoStyle}>{item.source_uri}</div>
              </div>
              <div style={{ ...relationBadgeStyle, color: RELATION_COLORS[item.relation], borderColor: `${RELATION_COLORS[item.relation]}55` }}>
                {item.relation}
              </div>
              <div>
                <div style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{item.target_label || item.target_uri}</div>
                <div style={monoStyle}>{item.target_uri}</div>
              </div>
              <div style={confidenceStyle}>{Math.round(item.confidence * 100)}%</div>
              <button style={iconButtonStyle} disabled={busy} onClick={() => handleRemove(item.id)} title="删除对齐">
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          {!alignments.length ? <p style={mutedStyle}>尚无已记录的对齐。</p> : null}
        </div>
      </section>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div style={metricStyle}>
      <span style={{ color: "#1f7a4d", fontSize: 20, fontWeight: 900 }}>{value.toLocaleString()}</span>
      <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 11 }}>{label}</span>
    </div>
  );
}

const pageStyle: CSSProperties = { height: "100%", overflow: "auto", padding: 22, display: "flex", flexDirection: "column", gap: 16 };
const heroStyle: CSSProperties = { display: "flex", alignItems: "baseline", gap: 12, padding: "12px 18px", border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 16, background: "linear-gradient(135deg, rgba(255, 255, 255,0.94), rgba(255, 255, 255,0.9))", flexWrap: "wrap" };
const titleStyle: CSSProperties = { margin: 0, display: "inline-flex", alignItems: "center", gap: 7, color: "rgba(0, 0, 0, 0.9)", fontSize: 17, letterSpacing: "-0.02em", whiteSpace: "nowrap" };
const textStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.6)", lineHeight: 1.5, fontSize: 12.5 };
const summaryGridStyle: CSSProperties = { display: "grid", gridTemplateColumns: "repeat(3, minmax(100px, 1fr))", gap: 10, minWidth: 320, marginLeft: "auto" };
const metricStyle: CSSProperties = { padding: 14, borderRadius: 16, background: "rgba(0, 0, 0, 0.035)", border: "1px solid rgba(54, 110, 244,0.1)", display: "flex", flexDirection: "column", gap: 4 };
const gridStyle: CSSProperties = { display: "grid", gridTemplateColumns: "minmax(320px, 0.9fr) minmax(360px, 1.1fr)", gap: 16 };
const cardStyle: CSSProperties = { padding: 18, border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 20, background: "rgba(255, 255, 255,0.78)", boxShadow: "inset 0 1px 0 rgba(0, 0, 0, 0.04)" };
const sectionTitleStyle: CSSProperties = { margin: "0 0 14px", color: "rgba(0, 0, 0, 0.9)", fontSize: 16 };
const labelStyle: CSSProperties = { display: "block", color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontWeight: 800, margin: "10px 0 6px", textTransform: "uppercase", letterSpacing: "0.08em" };
const inputStyle: CSSProperties = { width: "100%", boxSizing: "border-box", border: "1px solid rgba(54, 110, 244,0.14)", borderRadius: 12, padding: "10px 12px", background: "rgba(255, 255, 255,0.8)", color: "rgba(0, 0, 0, 0.9)" };
const twoColStyle: CSSProperties = { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 };
const primaryButtonStyle: CSSProperties = { marginTop: 14, width: "100%", border: "1px solid rgba(0, 82, 217,0.35)", borderRadius: 12, padding: "11px 13px", background: "linear-gradient(135deg, rgba(20,151,136,0.55), rgba(0, 82, 217,0.35))", color: "rgba(0, 0, 0, 0.9)", fontWeight: 900, cursor: "pointer", display: "inline-flex", alignItems: "center", justifyContent: "center", gap: 8 };
const secondaryButtonStyle: CSSProperties = { ...primaryButtonStyle, background: "rgba(54, 110, 244,0.08)", borderColor: "rgba(54, 110, 244,0.18)" };
const suggestionListStyle: CSSProperties = { display: "flex", flexDirection: "column", gap: 8, marginTop: 14, maxHeight: 260, overflow: "auto" };
const suggestionStyle: CSSProperties = { display: "grid", gridTemplateColumns: "1fr auto 1fr auto", gap: 10, alignItems: "center", textAlign: "left", border: "1px solid rgba(54, 110, 244,0.1)", borderRadius: 12, background: "rgba(0, 0, 0, 0.03)", padding: 10, cursor: "pointer" };
const tableStyle: CSSProperties = { display: "flex", flexDirection: "column", gap: 8 };
const rowStyle: CSSProperties = { display: "grid", gridTemplateColumns: "1fr auto 1fr auto auto", gap: 12, alignItems: "center", padding: 12, borderRadius: 14, background: "rgba(0, 0, 0, 0.03)", border: "1px solid rgba(54, 110, 244,0.08)" };
const monoStyle: CSSProperties = { color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontFamily: "JetBrains Mono, monospace", wordBreak: "break-all" };
const relationBadgeStyle: CSSProperties = { padding: "5px 9px", border: "1px solid", borderRadius: 999, fontSize: 10, fontWeight: 900 };
const confidenceStyle: CSSProperties = { color: "#e37318", fontWeight: 900 };
const iconButtonStyle: CSSProperties = { width: 34, height: 34, borderRadius: 10, border: "1px solid rgba(213, 73, 65,0.18)", background: "rgba(213, 73, 65,0.08)", color: "#d54941", cursor: "pointer" };
const mutedStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.6)", fontSize: 13 };
const errorStyle: CSSProperties = { padding: 12, borderRadius: 14, color: "#d54941", background: "rgba(213, 73, 65,0.1)", border: "1px solid rgba(213, 73, 65,0.18)" };
const ephemeralBannerStyle: CSSProperties = { padding: "9px 14px", borderRadius: 12, color: "#e37318", background: "rgba(227, 115, 24,0.08)", border: "1px solid rgba(227, 115, 24,0.22)", fontSize: 12 };
const matrixTableStyle: CSSProperties = { borderCollapse: "collapse", minWidth: "100%", fontSize: 12 };
const matrixCornerStyle: CSSProperties = { padding: "8px 12px", borderBottom: "1px solid rgba(54, 110, 244,0.1)" };
const matrixColHeaderStyle: CSSProperties = { padding: "8px 12px", color: "#1f7a4d", fontWeight: 900, borderBottom: "1px solid rgba(54, 110, 244,0.1)", textAlign: "center", whiteSpace: "nowrap" };
const matrixRowHeaderStyle: CSSProperties = { padding: "8px 12px", color: "#1f7a4d", fontWeight: 900, borderRight: "1px solid rgba(54, 110, 244,0.1)", whiteSpace: "nowrap" };
const matrixCellStyle: CSSProperties = { padding: "8px 10px", borderBottom: "1px solid rgba(54, 110, 244,0.06)", borderRight: "1px solid rgba(54, 110, 244,0.06)", textAlign: "center", verticalAlign: "middle", minWidth: 100 };
