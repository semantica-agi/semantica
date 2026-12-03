import { useCallback, useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";
import Editor, { type Monaco } from "@monaco-editor/react";
import { FileCode2, Loader2, Play, Shield, Wand2 } from "lucide-react";
import {
  generateShacl,
  loadOntologyRegistry,
  loadShaclShapes,
  validateShacl,
} from "./api";
import type { OntologyEntry, ShaclShapeSummary, ShaclValidationResponse } from "./types";

interface ShaclStudioProps {
  onJumpToNode?: (nodeId: string) => void;
}

export function ShaclStudio({ onJumpToNode }: ShaclStudioProps) {
  const [registry, setRegistry] = useState<OntologyEntry[]>([]);
  const [selectedUri, setSelectedUri] = useState("");
  const [shacl, setShacl] = useState("");
  const [fullShacl, setFullShacl] = useState(""); // preserves complete Turtle across shape selections
  const [shapes, setShapes] = useState<ShaclShapeSummary[]>([]);
  const [selectedShapeId, setSelectedShapeId] = useState<string | null>(null);
  const [validation, setValidation] = useState<ShaclValidationResponse | null>(null);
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
    setShacl("");
    setFullShacl("");
    setSelectedShapeId(null);
    setValidation(null);
    setLoading(true);
    setError("");
  }

  useEffect(() => {
    let ignore = false;
    async function fetchShapes() {
      if (!selectedUri) return;
      try {
        const data = await loadShaclShapes(selectedUri);
        if (!ignore) {
          setShapes(data.shapes);
          const turtle = data.shacl_turtle;
          setFullShacl(turtle);
          setShacl((current) => current || turtle);
          setSelectedShapeId(null);
          setValidation(null);
        }
      } catch {
        if (!ignore) setShapes([]);
      } finally {
        if (!ignore) setLoading(false);
      }
    }
    void fetchShapes();
    return () => {
      ignore = true;
    };
  }, [selectedUri]);

  const handleGenerate = useCallback(async () => {
    if (!selectedUri) return;
    setLoading(true);
    setError("");
    try {
      const data = await generateShacl(selectedUri, "strict");
      setFullShacl(data.shacl_turtle);
      setShacl(data.shacl_turtle);
      setSelectedShapeId(null);
      const shapeData = await loadShaclShapes(selectedUri);
      setShapes(shapeData.shapes);
      setValidation(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法生成 SHACL。");
    } finally {
      setLoading(false);
    }
  }, [selectedUri]);

  const handleSelectShape = useCallback((shapeId: string) => {
    setSelectedShapeId(shapeId);
    // Extract the Turtle block for this shape from the full SHACL so the editor
    // pre-populates with the selected shape's definition.
    const src = fullShacl || shacl;
    const normalised = src.replace(/\r\n/g, "\n");
    // Split on blank lines to isolate statement groups.
    const blocks = normalised.split(/\n{2,}/).filter((b) => b.trim());
    const match = blocks.find((b) => {
      const first = b.trimStart();
      return first.startsWith(shapeId + " ") || first.startsWith(shapeId + "\n") || first.startsWith(shapeId + "\t");
    });
    if (match) {
      setShacl(match.trim());
    }
  }, [fullShacl, shacl]);

  const handleShowAllShapes = useCallback(() => {
    setSelectedShapeId(null);
    setShacl(fullShacl);
  }, [fullShacl]);

  const handleValidate = async () => {
    if (!selectedUri || !shacl.trim()) return;
    setLoading(true);
    setError("");
    try {
      setValidation(await validateShacl(selectedUri, shacl));
    } catch (err) {
      setError(err instanceof Error ? err.message : "无法校验 SHACL。");
    } finally {
      setLoading(false);
    }
  };

  const groupedShapes = useMemo(() => {
    const groups = new Map<string, ShaclShapeSummary[]>();
    for (const shape of shapes) {
      const key = shape.target_class || "未指定目标的形状";
      groups.set(key, [...(groups.get(key) || []), shape]);
    }
    return Array.from(groups.entries());
  }, [shapes]);

  const beforeMount = useCallback((monaco: Monaco) => {
    try {
      if (!monaco.languages.getLanguages().some((language: { id: string }) => language.id === "turtle")) {
        monaco.languages.register({ id: "turtle", extensions: [".ttl"], mimetypes: ["text/turtle"] });
        monaco.languages.setMonarchTokensProvider("turtle", {
          tokenizer: {
            root: [
              [/#[^\n]*/, "comment"],
              [/"(?:[^"\\]|\\.)*"/, "string"],
              [/'(?:[^'\\]|\\.)*'/, "string"],
              [/"""[\s\S]*?"""/, "string"],
              [/<[^>]*>/, "type.identifier"],
              // Use [@] to avoid Monarch treating @ as a language-property reference
              [/[@](?:prefix|base)\b/, "keyword"],
              [/\ba\b/, "keyword"],
              [/\b(?:sh|xsd|owl|rdf|rdfs|skos):[\w]+/, "variable"],
              [/[a-zA-Z_][\w-]*:[\w]+/, "namespace"],
              [/[;,.]/, "delimiter"],
              [/\d+(?:\.\d+)?/, "number"],
            ],
          },
        });
      }
      monaco.editor.defineTheme("shacl-light", {
        base: "vs",
        inherit: true,
        rules: [
          { token: "keyword", foreground: "1f7a4d" },
          { token: "string", foreground: "b5500a" },
          { token: "comment", foreground: "8a8f98", fontStyle: "italic" },
          { token: "type.identifier", foreground: "2ba471" },
          { token: "variable", foreground: "8250df" },
          { token: "namespace", foreground: "0b60c9" },
          { token: "number", foreground: "0052d9" },
          { token: "delimiter", foreground: "57606a" },
        ],
        colors: {
          "editor.background": "#ffffff",
          "editor.foreground": "#24292f",
          "editorLineNumber.foreground": "#b0b0b0",
        },
      });
    } catch {
      // Monaco setup failure should not crash the component
    }
  }, []);

  return (
    <div style={pageStyle}>
      <section style={heroStyle}>
        <h2 style={titleStyle}>
          <Shield size={15} color="#1f7a4d" />
          SHACL 工作室
        </h2>
        <p style={textStyle}>
          根据本体结构创建严格的 SHACL Turtle，检查形状目标，
          运行校验，并从违规项跳转回图谱。
        </p>
        <div style={selectorShellStyle}>
          <label style={labelStyle}>本体</label>
          <select style={inputStyle} value={selectedUri} onChange={(event) => setSelectedUri(event.target.value)}>
            {registry.map((entry) => <option key={entry.uri} value={entry.uri}>{entry.name}</option>)}
          </select>
        </div>
      </section>

      {error ? <div style={errorStyle}>{error}</div> : null}

      <div style={gridStyle}>
        <section style={cardStyle}>
          <div style={panelHeaderStyle}>
            <h3 style={sectionTitleStyle}>形状库</h3>
            <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <span style={countBadgeStyle}>{shapes.length} 个形状</span>
              {selectedShapeId ? (
                <button style={smallButtonStyle} onClick={handleShowAllShapes}>查看全部</button>
              ) : null}
            </div>
          </div>
          <div style={shapeListStyle}>
            {groupedShapes.map(([target, items]) => (
              <div key={target} style={shapeGroupStyle}>
                <div style={shapeTargetStyle}>{target}</div>
                {items.map((shape) => {
                  const isSelected = selectedShapeId === shape.id;
                  return (
                    <button
                      key={shape.id}
                      style={{
                        ...shapeRowStyle,
                        cursor: "pointer",
                        background: isSelected ? "rgba(0, 82, 217,0.1)" : "rgba(0, 0, 0, 0.03)",
                        border: isSelected ? "1px solid rgba(0, 82, 217,0.35)" : "1px solid rgba(54, 110, 244,0.08)",
                        textAlign: "left",
                        width: "100%",
                      }}
                      onClick={() => handleSelectShape(shape.id)}
                      title="点击将该形状载入编辑器"
                    >
                      <FileCode2 size={14} color={isSelected ? "#2ba471" : "#1f7a4d"} />
                      <div>
                        <div style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{shape.id}</div>
                        <div style={mutedStyle}>
                          {shape.constraint_count} 个约束
                          {shape.constraints.length ? ` · ${shape.constraints.join(", ")}` : ""}
                        </div>
                      </div>
                      <span style={violationBadgeStyle}>{shape.violation_count}</span>
                    </button>
                  );
                })}
              </div>
            ))}
            {!shapes.length ? <p style={mutedStyle}>尚未生成任何形状。</p> : null}
          </div>
        </section>

        <section style={editorShellStyle}>
          <div style={panelHeaderStyle}>
            <h3 style={sectionTitleStyle}>
              {selectedShapeId ? selectedShapeId : "Turtle 形状编辑器"}
            </h3>
            <div style={{ display: "flex", gap: 8 }}>
              <button style={secondaryButtonStyle} disabled={loading} onClick={handleGenerate}><Wand2 size={14} /> 生成严格 SHACL</button>
              <button style={primaryButtonStyle} disabled={loading || !shacl.trim()} onClick={handleValidate}>
                {loading ? <Loader2 size={14} className="ws-spin" /> : <Play size={14} />}
                校验
              </button>
            </div>
          </div>
          <div style={editorFrameStyle}>
            <Editor
              height="100%"
              language="turtle"
              theme="shacl-light"
              beforeMount={beforeMount}
              value={shacl}
              onChange={(value) => setShacl(value || "")}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                fontFamily: "JetBrains Mono, monospace",
                wordWrap: "on",
                scrollBeyondLastLine: false,
              }}
            />
          </div>
        </section>
      </div>

      <section style={{ ...cardStyle, flexShrink: 0 }}>
        <div style={panelHeaderStyle}>
          <h3 style={sectionTitleStyle}>校验报告</h3>
          {validation ? <span style={validationBadgeStyle(validation.status, validation.conforms)}>{validation.status}{validation.conforms ? " · 符合" : ""}</span> : null}
        </div>
        {validation ? (
          <>
            <p style={textStyle}>{validation.message}</p>
            <div style={shapeListStyle}>
              {validation.violations.map((violation, index) => {
                const nodeId = violation.focus_node || violation.node;
                return (
                  <div key={`${violation.node}-${violation.path}-${index}`} style={violationRowStyle}>
                    <div>
                      <div style={{ color: "rgba(0, 0, 0, 0.9)", fontWeight: 800 }}>{violation.message}</div>
                      <div style={mutedStyle}>{violation.severity} {violation.path ? `· ${violation.path}` : ""}</div>
                      {nodeId ? <div style={monoStyle}>{nodeId}</div> : null}
                    </div>
                    {nodeId ? (
                      <button style={smallButtonStyle} onClick={() => onJumpToNode?.(nodeId)}>
                        跳转到节点
                      </button>
                    ) : null}
                  </div>
                );
              })}
              {!validation.violations.length ? <p style={mutedStyle}>未返回任何校验违规。</p> : null}
            </div>
          </>
        ) : (
          <p style={mutedStyle}>请生成或编辑 SHACL Turtle，然后运行校验。</p>
        )}
      </section>
    </div>
  );
}

function validationBadgeStyle(status: string, conforms: boolean): CSSProperties {
  const color = status === "unavailable" ? "#e37318" : conforms ? "#2ba471" : "#d54941";
  return { color, border: `1px solid ${color}35`, background: `${color}14`, borderRadius: 999, padding: "4px 9px", fontSize: 11, fontWeight: 900, textTransform: "uppercase" };
}

const pageStyle: CSSProperties = { height: "100%", overflow: "auto", padding: 22, display: "flex", flexDirection: "column", gap: 16 };
const heroStyle: CSSProperties = { display: "flex", alignItems: "baseline", gap: 12, padding: "12px 18px", border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 16, background: "linear-gradient(135deg, rgba(255, 255, 255,0.94), rgba(255, 255, 255,0.9))", flexWrap: "wrap" };
const titleStyle: CSSProperties = { margin: 0, display: "inline-flex", alignItems: "center", gap: 7, color: "rgba(0, 0, 0, 0.9)", fontSize: 17, letterSpacing: "-0.02em", whiteSpace: "nowrap" };
const textStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.6)", lineHeight: 1.5, fontSize: 12.5 };
const selectorShellStyle: CSSProperties = { minWidth: 320, display: "flex", alignItems: "center", gap: 10, marginLeft: "auto" };
const labelStyle: CSSProperties = { color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontWeight: 800, textTransform: "uppercase", letterSpacing: "0.08em", whiteSpace: "nowrap" };
const inputStyle: CSSProperties = { width: "100%", boxSizing: "border-box", border: "1px solid rgba(54, 110, 244,0.14)", borderRadius: 12, padding: "10px 12px", background: "rgba(255, 255, 255,0.8)", color: "rgba(0, 0, 0, 0.9)" };
const gridStyle: CSSProperties = { display: "grid", gridTemplateColumns: "clamp(280px, 24vw, 360px) minmax(0, 1fr)", gap: 16, minHeight: 560, flexShrink: 0 };
const cardStyle: CSSProperties = { padding: 18, border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 20, background: "rgba(255, 255, 255,0.78)" };
const editorShellStyle: CSSProperties = { ...cardStyle, display: "flex", flexDirection: "column", minHeight: 560 };
const panelHeaderStyle: CSSProperties = { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 12 };
const sectionTitleStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.9)", fontSize: 16 };
const countBadgeStyle: CSSProperties = { color: "#1f7a4d", border: "1px solid rgba(0, 82, 217,0.2)", borderRadius: 999, padding: "4px 9px", fontSize: 11, fontWeight: 900 };
const shapeListStyle: CSSProperties = { display: "flex", flexDirection: "column", gap: 10, maxHeight: 560, overflowY: "auto", paddingRight: 4 };
const shapeGroupStyle: CSSProperties = { display: "flex", flexDirection: "column", gap: 6 };
const shapeTargetStyle: CSSProperties = { color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontWeight: 900, textTransform: "uppercase", letterSpacing: "0.08em" };
const shapeRowStyle: CSSProperties = { display: "grid", gridTemplateColumns: "18px 1fr auto", gap: 10, padding: 10, borderRadius: 14, background: "rgba(0, 0, 0, 0.03)", border: "1px solid rgba(54, 110, 244,0.08)" };
const violationBadgeStyle: CSSProperties = { color: "#e37318", fontWeight: 900 };
const editorFrameStyle: CSSProperties = { flex: 1, minHeight: 0, border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 16, overflow: "hidden" };
const primaryButtonStyle: CSSProperties = { border: "1px solid rgba(0, 82, 217,0.35)", borderRadius: 12, padding: "9px 11px", background: "linear-gradient(135deg, rgba(20,151,136,0.55), rgba(0, 82, 217,0.35))", color: "rgba(0, 0, 0, 0.9)", fontWeight: 900, cursor: "pointer", display: "inline-flex", alignItems: "center", gap: 8 };
const secondaryButtonStyle: CSSProperties = { ...primaryButtonStyle, background: "rgba(54, 110, 244,0.08)", borderColor: "rgba(54, 110, 244,0.18)" };
const violationRowStyle: CSSProperties = { display: "grid", gridTemplateColumns: "1fr auto", gap: 12, padding: 12, borderRadius: 14, background: "rgba(0, 0, 0, 0.03)", border: "1px solid rgba(54, 110, 244,0.08)" };
const smallButtonStyle: CSSProperties = { border: "1px solid rgba(54, 110, 244,0.16)", borderRadius: 10, padding: "7px 9px", background: "rgba(54, 110, 244,0.08)", color: "rgba(0, 0, 0, 0.9)", cursor: "pointer", fontWeight: 800 };
const monoStyle: CSSProperties = { marginTop: 4, color: "rgba(0, 0, 0, 0.6)", fontSize: 11, fontFamily: "JetBrains Mono, monospace", wordBreak: "break-all" };
const mutedStyle: CSSProperties = { margin: 0, color: "rgba(0, 0, 0, 0.6)", fontSize: 12, lineHeight: 1.5 };
const errorStyle: CSSProperties = { padding: 12, borderRadius: 14, color: "#d54941", background: "rgba(213, 73, 65,0.1)", border: "1px solid rgba(213, 73, 65,0.18)" };
