/**
 * src/workspaces/ManageWorkspace/OntologySummaryTab.tsx
 *
 * A compact read-only view of all loaded SKOS ConceptSchemes and their
 * top-level concepts. Clicking a concept deep-links to the Vocabulary Browser.
 */
import { useEffect, useState } from "react";
import { BookOpen, ChevronRight, ChevronDown, ExternalLink } from "lucide-react";
import { useVocabularies, useConceptHierarchy } from "../VocabularyWorkspace/queries";
import type { ConceptNode, VocabularyScheme } from "../VocabularyWorkspace/types";

function countConcepts(nodes: ConceptNode[]): number {
  return nodes.reduce((acc, node) => {
    return acc + 1 + countConcepts(node.children ?? []);
  }, 0);
}

function ConceptRow({
  concept,
  depth,
  onSelect,
}: {
  concept: ConceptNode;
  depth: number;
  onSelect: (concept: ConceptNode) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const children = concept.children ?? [];
  const hasChildren = children.length > 0;

  return (
    <>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 6,
          paddingLeft: 12 + depth * 16,
          paddingRight: 12,
          paddingTop: 7,
          paddingBottom: 7,
          borderRadius: 6,
          cursor: "pointer",
          color: depth === 0 ? "rgba(0, 0, 0, 0.7)" : "rgba(0, 0, 0, 0.6)",
          fontSize: depth === 0 ? 13 : 12,
          transition: "background 120ms ease",
        }}
        onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "rgba(0, 82, 217,0.07)"; }}
        onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = "transparent"; }}
      >
        {hasChildren ? (
          <button
            onClick={() => setExpanded((v) => !v)}
            style={{ background: "transparent", border: "none", color: "rgba(0, 0, 0, 0.6)", cursor: "pointer", padding: 0, display: "flex", alignItems: "center" }}
          >
            {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
          </button>
        ) : (
          <span style={{ width: 12, display: "inline-block" }} />
        )}
        <span
          onClick={() => onSelect(concept)}
          style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
        >
          {concept.pref_label || concept.uri}
        </span>
        {children.length > 0 ? (
          <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 10 }}>{children.length}</span>
        ) : null}
      </div>
      {expanded && hasChildren
        ? children.map((child) => (
            <ConceptRow key={child.uri} concept={child} depth={depth + 1} onSelect={onSelect} />
          ))
        : null}
    </>
  );
}

function SchemePanel({
  scheme,
  onSelectConcept,
}: {
  scheme: VocabularyScheme;
  onSelectConcept: (concept: ConceptNode) => void;
}) {
  const [expanded, setExpanded] = useState(true);
  const { data: hierarchy = [], isLoading } = useConceptHierarchy(scheme.uri);
  const totalConcepts = countConcepts(hierarchy);

  return (
    <div style={schemeCardStyle}>
      {/* Scheme header */}
      <button
        onClick={() => setExpanded((v) => !v)}
        style={schemeHeaderStyle}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {expanded ? <ChevronDown size={14} color="rgba(0, 0, 0, 0.6)" /> : <ChevronRight size={14} color="rgba(0, 0, 0, 0.6)" />}
          <span style={{ color: "rgba(0, 0, 0, 0.9)", fontSize: 14, fontWeight: 700 }}>{scheme.label}</span>
        </div>
        <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 11 }}>
          {isLoading ? "…" : `${totalConcepts} 个概念`}
        </span>
      </button>

      {/* Concept tree */}
      {expanded ? (
        <div style={{ paddingTop: 4, paddingBottom: 8 }}>
          {isLoading ? (
            <div style={{ padding: "8px 24px", color: "rgba(0, 0, 0, 0.6)", fontSize: 12 }}>正在加载概念…</div>
          ) : hierarchy.length === 0 ? (
            <div style={{ padding: "8px 24px", color: "rgba(0, 0, 0, 0.6)", fontSize: 12, fontStyle: "italic" }}>
              该方案中没有概念。
            </div>
          ) : (
            hierarchy.map((concept) => (
              <ConceptRow key={concept.uri} concept={concept} depth={0} onSelect={onSelectConcept} />
            ))
          )}
        </div>
      ) : null}
    </div>
  );
}

export function OntologySummaryTab({
  onOpenVocabularyBrowser,
}: {
  onOpenVocabularyBrowser?: () => void;
}) {
  const { data: schemes = [], isLoading } = useVocabularies();
  const [selectedConcept, setSelectedConcept] = useState<ConceptNode | null>(null);
  // 数据串联:展示已注册本体(类型层/元层产物),而非仅 SKOS 词汇方案
  const [registries, setRegistries] = useState<{ uri: string; name: string; description?: string; class_count: number; property_count: number; version: string }[]>([]);
  const [selectedRegistry, setSelectedRegistry] = useState<(typeof registries)[number] | null>(null);
  // 已注册本体与 SKOS 词汇方案是平级的两类资源(ontology.py / vocabulary.py 两个独立子系统)→ tab 切换
  const [listTab, setListTab] = useState<"ontologies" | "schemes">("ontologies");
  useEffect(() => {
    let alive = true;
    fetch("/api/ontology/registry")
      .then((r) => r.json())
      .then((d) => { if (alive && Array.isArray(d)) setRegistries(d); })
      .catch(() => { /* 注册表拉取失败不影响词汇方案展示 */ });
    return () => { alive = false; };
  }, []);

  return (
    <div style={shellStyle}>
      {/* Header */}
      <div style={headerStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <BookOpen size={18} color="#0052d9" />
          <div>
            <div style={{ color: "rgba(0, 0, 0, 0.9)", fontSize: 16, fontWeight: 700 }}>本体概览</div>
            <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 12 }}>
              {isLoading
                ? "正在加载方案…"
                : `${registries.length} 个已注册本体 · ${schemes.length} 个词汇方案`}
            </div>
          </div>
        </div>
        {onOpenVocabularyBrowser ? (
          <button onClick={onOpenVocabularyBrowser} style={openBrowserBtnStyle}>
            <ExternalLink size={12} />
            <span>打开完整浏览器</span>
          </button>
        ) : null}
      </div>

      {/* master-detail:左清单(本体条目 + SKOS 树)| 右详情(三态常驻) */}
      <div style={{ flex: 1, display: "flex", overflow: "hidden" }}>
        {/* 左:清单列 */}
        <div style={{ flex: 1, minWidth: 0, overflowY: "auto", borderRight: "1px solid rgba(0, 0, 0, 0.06)", padding: "14px 16px", display: "flex", flexDirection: "column", gap: 10 }}>
          {/* 平级资源 tab 切换 */}
          <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
            {([["ontologies", `已注册本体 ${registries.length}`], ["schemes", `词汇方案 ${schemes.length}`]] as const).map(([key, label]) => (
              <button key={key}
                onClick={() => setListTab(key)}
                style={{ border: `1px solid ${listTab === key ? "rgba(0, 82, 217,0.35)" : "rgba(0, 82, 217,0.12)"}`, background: listTab === key ? "rgba(0, 82, 217,0.1)" : "rgba(255,255,255,0.7)", color: listTab === key ? "#0052d9" : "rgba(0,0,0,0.55)", borderRadius: 999, padding: "4px 14px", fontSize: 12, fontWeight: 600, cursor: "pointer", transition: "all 120ms ease" }}>
                {label}
              </button>
            ))}
          </div>
          {listTab === "ontologies" && registries.map((o) => {
            const active = selectedRegistry?.uri === o.uri;
            return (
              <div key={o.uri}
                onClick={() => { setSelectedRegistry(o); setSelectedConcept(null); }}
                style={{ border: `1px solid ${active ? "rgba(0, 82, 217,0.4)" : "rgba(0, 82, 217,0.12)"}`, background: active ? "rgba(0, 82, 217,0.06)" : "rgba(255,255,255,0.88)", borderRadius: 10, padding: "9px 12px", cursor: "pointer", transition: "background 120ms ease" }}>
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                  <div style={{ fontSize: 12.5, fontWeight: 700, color: "rgba(0,0,0,0.85)" }}>{o.name}</div>
                  <span style={{ border: "1px solid rgba(0,82,217,0.25)", background: "rgba(0,82,217,0.08)", color: "#0052d9", borderRadius: 999, padding: "1px 8px", fontSize: 10, fontWeight: 700 }}>v{o.version}</span>
                </div>
                <div style={{ fontSize: 11, color: "rgba(0,0,0,0.55)", marginTop: 3 }}>{o.class_count} 类 · {o.property_count} 属性</div>
              </div>
            );
          })}

          {listTab === "schemes" && (isLoading ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {[90, 75, 60].map((w, i) => (
                <div key={i} style={{ height: 36, borderRadius: 8, background: "rgba(0, 0, 0, 0.04)", width: `${w}%` }} />
              ))}
            </div>
          ) : schemes.length === 0 ? (
            <div style={{ border: "1px dashed rgba(0, 82, 217,0.2)", borderRadius: 12, padding: "12px 14px", display: "flex", alignItems: "center", gap: 10, background: "rgba(255,255,255,0.5)" }}>
              <BookOpen size={16} color="rgba(0, 82, 217,0.4)" />
              <div style={{ color: "rgba(0,0,0,0.55)", fontSize: 12 }}>
                尚未加载 SKOS 词汇方案 — 通过词汇浏览器导入 .ttl 或 .rdf 文件后，此处展示概念树。
              </div>
            </div>
          ) : (
            schemes.map((scheme) => (
              <SchemePanel key={scheme.uri} scheme={scheme} onSelectConcept={(c) => { setSelectedConcept(c); setSelectedRegistry(null); }} />
            ))
          ))}
        </div>

        {/* 右:详情面板(常驻三态) */}
        <div style={detailPanelStyle}>
          {selectedRegistry ? (
            <>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16 }}>
                <div style={{ color: "#0052d9", fontSize: 11, fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase" }}>本体详情</div>
                <button onClick={() => setSelectedRegistry(null)} style={{ background: "transparent", border: "none", color: "rgba(0, 0, 0, 0.6)", cursor: "pointer", fontSize: 16 }}>×</button>
              </div>
              <h3 style={{ color: "rgba(0,0,0,0.9)", fontSize: 17, fontWeight: 800, margin: "0 0 6px 0" }}>{selectedRegistry.name}</h3>
              <div style={{ color: "rgba(0,0,0,0.6)", fontSize: 11, fontFamily: "monospace", wordBreak: "break-all", marginBottom: 14 }}>v{selectedRegistry.version}</div>
              <div style={detailSectionStyle}>
                <div style={detailLabelStyle}>规模</div>
                <div style={{ display: "flex", gap: 16, fontVariantNumeric: "tabular-nums" }}>
                  <div><b style={{ fontSize: 18, color: "#0052d9" }}>{selectedRegistry.class_count}</b><div style={{ fontSize: 10.5, color: "rgba(0,0,0,0.5)" }}>类</div></div>
                  <div><b style={{ fontSize: 18, color: "#2ba471" }}>{selectedRegistry.property_count}</b><div style={{ fontSize: 10.5, color: "rgba(0,0,0,0.5)" }}>属性</div></div>
                </div>
              </div>
              {selectedRegistry.description ? (
                <div style={detailSectionStyle}>
                  <div style={detailLabelStyle}>描述</div>
                  <div style={{ color: "rgba(0,0,0,0.7)", fontSize: 13, lineHeight: 1.6 }}>{selectedRegistry.description}</div>
                </div>
              ) : null}
              <div style={detailSectionStyle}>
                <div style={detailLabelStyle}>关联操作</div>
                <div style={{ color: "rgba(0,0,0,0.55)", fontSize: 12, lineHeight: 1.7 }}>
                  词条浏览与编辑见「类型层」；实例数据落真见「实例层」；审计历史见「数据增强 → 注册表」。
                </div>
              </div>
            </>
          ) : selectedConcept ? (
            <>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16 }}>
                <div style={{ color: "#0052d9", fontSize: 11, fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase" }}>概念详情</div>
                <button onClick={() => setSelectedConcept(null)} style={{ background: "transparent", border: "none", color: "rgba(0, 0, 0, 0.6)", cursor: "pointer", fontSize: 16 }}>×</button>
              </div>
              <h3 style={{ color: "rgba(0,0,0,0.9)", fontSize: 18, fontWeight: 800, letterSpacing: "-0.02em", margin: "0 0 6px 0" }}>
                {selectedConcept.pref_label}
              </h3>
              {selectedConcept.notation ? (
                <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 12, marginBottom: 8 }}>标识：{selectedConcept.notation}</div>
              ) : null}
              <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontFamily: "monospace", wordBreak: "break-all", marginBottom: 14 }}>
                {selectedConcept.uri}
              </div>
              {selectedConcept.description ? (
                <div style={detailSectionStyle}>
                  <div style={detailLabelStyle}>描述</div>
                  <div style={{ color: "rgba(0,0,0,0.7)", fontSize: 13, lineHeight: 1.6 }}>{selectedConcept.description}</div>
                </div>
              ) : null}
              {selectedConcept.alt_labels?.length ? (
                <div style={detailSectionStyle}>
                  <div style={detailLabelStyle}>别名</div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {selectedConcept.alt_labels.map((label) => (
                      <span key={label} style={altLabelChipStyle}>{label}</span>
                    ))}
                  </div>
                </div>
              ) : null}
              {(selectedConcept.children?.length ?? 0) > 0 ? (
                <div style={detailSectionStyle}>
                  <div style={detailLabelStyle}>下位概念（{selectedConcept.children!.length}）</div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    {selectedConcept.children!.slice(0, 8).map((child) => (
                      <div key={child.uri} onClick={() => setSelectedConcept(child)} style={{ color: "#0052d9", fontSize: 12, cursor: "pointer", padding: "3px 0" }}>
                        → {child.pref_label}
                      </div>
                    ))}
                    {selectedConcept.children!.length > 8 ? (
                      <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 11 }}>还有 {selectedConcept.children!.length - 8} 个</div>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", height: "100%", textAlign: "center", gap: 8 }}>
              <BookOpen size={28} color="rgba(0, 82, 217,0.2)" />
              <div style={{ color: "rgba(0,0,0,0.55)", fontSize: 12.5, lineHeight: 1.7 }}>
                从左侧选择一个本体或概念
                <br />查看详情。
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}


/* ─── styles ─────────────────────────────────────────────────────── */

const shellStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  width: "100%",
  height: "100%",
  background: "transparent",
  overflow: "hidden",
};

const headerStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  padding: "20px 24px 16px",
  borderBottom: "1px solid rgba(0, 82, 217,0.1)",
  flexShrink: 0,
};

const openBrowserBtnStyle: React.CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
  padding: "6px 12px",
  borderRadius: 8,
  border: "1px solid rgba(0, 82, 217,0.22)",
  background: "rgba(0, 82, 217,0.08)",
  color: "#0052d9",
  fontSize: 12,
  fontWeight: 600,
  cursor: "pointer",
};

const treeColumnStyle: React.CSSProperties = {
  flex: 1,
  overflowY: "auto",
  borderRight: "1px solid rgba(0, 0, 0, 0.06)",
};

const schemeCardStyle: React.CSSProperties = {
  borderRadius: 10,
  border: "1px solid rgba(123, 83, 216,0.1)",
  background: "rgba(0, 0, 0, 0.02)",
  overflow: "hidden",
};

const schemeHeaderStyle: React.CSSProperties = {
  width: "100%",
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  padding: "10px 14px",
  background: "transparent",
  border: "none",
  cursor: "pointer",
  borderBottom: "1px solid rgba(0, 0, 0, 0.05)",
};

const detailPanelStyle: React.CSSProperties = {
  width: 300,
  padding: "20px",
  overflowY: "auto",
  borderLeft: "1px solid rgba(0, 0, 0, 0.06)",
  flexShrink: 0,
};

const detailSectionStyle: React.CSSProperties = {
  marginTop: 14,
  paddingTop: 12,
  borderTop: "1px solid rgba(0, 0, 0, 0.06)",
};

const detailLabelStyle: React.CSSProperties = {
  color: "rgba(0, 0, 0, 0.6)",
  fontSize: 10,
  fontWeight: 700,
  textTransform: "uppercase",
  letterSpacing: "0.07em",
  marginBottom: 6,
};

const altLabelChipStyle: React.CSSProperties = {
  padding: "3px 8px",
  borderRadius: 999,
  background: "rgba(0, 0, 0, 0.05)",
  border: "1px solid rgba(0, 0, 0, 0.08)",
  color: "rgba(0, 0, 0, 0.6)",
  fontSize: 11,
};

const emptyStateStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  justifyContent: "center",
  padding: 40,
  height: "100%",
};
