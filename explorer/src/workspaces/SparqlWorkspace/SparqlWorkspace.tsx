import { useState, useRef } from "react";
import Editor, { useMonaco } from "@monaco-editor/react";
import { Play, Copy, Download, Table2, AlertCircle, FileCode2 } from "lucide-react";

const TEMPLATES: { label: string; query: string }[] = [
  { label: "全部三元组", query: "SELECT ?s ?p ?o\nWHERE {\n  ?s ?p ?o\n}\nLIMIT 20" },
  { label: "节点类型", query: "SELECT ?type (COUNT(?s) AS ?count)\nWHERE {\n  ?s a ?type\n}\nGROUP BY ?type\nORDER BY DESC(?count)" },
  { label: "L001 出边", query: "SELECT ?predicate ?object\nWHERE {\n  <http://semantica.local/entity/L001> ?predicate ?object\n}\nLIMIT 50" },
  { label: "L001→L002 路径", query: "SELECT ?mid ?p1 ?p2\nWHERE {\n  <http://semantica.local/entity/L001> ?p1 ?mid .\n  ?mid ?p2 <http://semantica.local/entity/L002>\n}\nLIMIT 20" },
  { label: "Q-Time 约束的批次", query: "SELECT ?lot ?rule\nWHERE {\n  ?lot ?p ?rule .\n  ?rule <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://semantica.local/entity/QTimeRule>\n}\nLIMIT 20" },
];

export function SparqlWorkspace() {
  const monaco = useMonaco();
  const editorRef = useRef<unknown>(null);
  const [query, setQuery] = useState(TEMPLATES[0].query);
  const [result, setResult] = useState<{ columns?: string[]; rows?: Record<string, string>[]; error?: string; error_line?: number } | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [copyState, setCopyState] = useState(false);

  function handleEditorWillMount(monacoIns: { languages: { getLanguages(): { id: string }[]; register(opts: { id: string }): void; setMonarchTokensProvider(id: string, p: unknown): void }; editor: { defineTheme(id: string, t: unknown): void } }) {
    if (!monacoIns.languages.getLanguages().some((l) => l.id === "sparql")) {
      monacoIns.languages.register({ id: "sparql" });
      monacoIns.languages.setMonarchTokensProvider("sparql", {
        keywords: ["SELECT", "WHERE", "LIMIT", "FILTER", "OPTIONAL", "PREFIX", "ORDER", "BY", "DESC", "ASC", "GROUP", "DISTINCT", "CONSTRUCT", "ASK", "DESCRIBE"],
        tokenizer: {
          root: [
            [/[a-zA-Z_]\w*/, { cases: { "@keywords": "keyword", "@default": "identifier" } }],
            [/[?$][a-zA-Z_]\w*/, "variable.name"],
            [/<[^>]+>/, "string.uri"],
            [/"[^"]*"/, "string"],
            [/#.*/, "comment"],
            [/[0-9]+(\.[0-9]+)?/, "number"],
          ],
        },
      });
      monacoIns.editor.defineTheme("sparql-light", {
        base: "vs",
        inherit: true,
        rules: [
          { token: "keyword", foreground: "0052d9", fontStyle: "bold" },
          { token: "variable.name", foreground: "0b60c9" },
          { token: "string.uri", foreground: "116329" },
          { token: "string", foreground: "0b60c9" },
          { token: "comment", foreground: "8a8f98", fontStyle: "italic" },
          { token: "number", foreground: "b5500a" },
        ],
        colors: {
          "editor.background": "#ffffff",
          "editor.lineHighlightBackground": "#f3f3f3",
          "editorLineNumber.foreground": "#b0b0b0",
          "editorCursor.foreground": "#0052d9",
          "editor.selectionBackground": "#d9e1ff",
        },
      });
    }
  }

  function handleEditorDidMount(editor: unknown) {
    editorRef.current = editor;
  }

  async function handleRun() {
    setIsLoading(true);
    setResult(null);
    if (monaco && editorRef.current) {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (monaco as any).editor.setModelMarkers((editorRef.current as any).getModel(), "sparql", []);
    }
    try {
      const res = await fetch("/api/sparql", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      });
      if (!res.headers.get("content-type")?.includes("application/json")) {
        const text = await res.text();
        throw new Error(`HTTP ${res.status}: ${text.substring(0, 100)}`);
      }
      const data = await res.json();
      if (res.status === 207) {
        data.error = data.message || "警告：查询部分成功。";
      }

      if (data.error && data.error_line && monaco && editorRef.current) {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        (monaco as any).editor.setModelMarkers((editorRef.current as any).getModel(), "sparql", [{
          startLineNumber: data.error_line,
          startColumn: data.error_column || 1,
          endLineNumber: data.error_line,
          endColumn: 100,
          message: data.error,
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          severity: (monaco as any).MarkerSeverity.Error,
        }]);
      }
      setResult(data);
    } catch (e) {
      const msg = e instanceof Error ? e.message : "网络错误 — 无法连接 SPARQL 端点。";
      setResult({ error: msg });
    } finally {
      setIsLoading(false);
    }
  }

  function handleCopyQuery() {
    navigator.clipboard.writeText(query).then(() => {
      setCopyState(true);
      setTimeout(() => setCopyState(false), 1500);
    }).catch(() => {
      // Clipboard API unavailable (insecure context or denied) — no-op; query is visible in editor
    });
  }

  function handleExportCSV() {
    if (!result?.rows || !result?.columns) return;
    const cols = result.columns;
    const header = cols.join(",");
    const rows = result.rows.map((r) => cols.map((c) => JSON.stringify(r[c] ?? "")).join(",")).join("\n");
    const blob = new Blob([`${header}\n${rows}`], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "sparql_results.csv";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  return (
    <div className="ws-page">
      <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
        {/* ── Toolbar ── */}
        <div style={{ padding: "10px 16px", borderBottom: "1px solid var(--ws-border)", display: "flex", alignItems: "center", gap: 8, flexShrink: 0, background: "rgba(0,0,0,0.04)" }}>
          <div style={{ display: "flex", gap: 6, flex: 1, flexWrap: "wrap" }}>
            <span className="ws-eyebrow" style={{ alignSelf: "center", marginRight: 4 }}>模板：</span>
            {TEMPLATES.map((t) => (
              <button
                key={t.label}
                className="ws-btn ws-btn--ghost"
                style={{ padding: "4px 10px", fontSize: 11 }}
                onClick={() => { setQuery(t.query); setResult(null); }}
              >
                {t.label}
              </button>
            ))}
          </div>
          <button className="ws-btn ws-btn--ghost" style={{ padding: "6px 10px" }} onClick={handleCopyQuery} title="复制查询">
            <Copy size={13} />{copyState ? "已复制！" : "复制"}
          </button>
          <button
            className="ws-btn ws-btn--primary"
            onClick={handleRun}
            disabled={isLoading}
            style={{ minWidth: 110, justifyContent: "center" }}
          >
            {isLoading
              ? <><span className="ws-spin" style={{ display: "inline-block" }}><Play size={13} /></span>执行中…</>
              : <><Play size={13} />执行查询</>}
          </button>
        </div>

        {/* ── Editor + Results split ── */}
        <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden" }}>
          {/* Editor */}
          <div style={{ flex: "0 0 55%", minHeight: 0, borderBottom: "1px solid var(--ws-border)", position: "relative" }}>
            <div style={{ position: "absolute", top: 8, right: 12, zIndex: 10, display: "flex", alignItems: "center", gap: 6 }}>
              <span className="ws-pill ws-pill--mono"><FileCode2 size={9} />SPARQL</span>
            </div>
            <Editor
              height="100%"
              defaultLanguage="sparql"
              theme="sparql-light"
              value={query}
              onChange={(v) => setQuery(v || "")}
              beforeMount={handleEditorWillMount}
              onMount={handleEditorDidMount}
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                fontFamily: "'JetBrains Mono','Fira Code',Consolas,monospace",
                lineHeight: 22,
                padding: { top: 16 },
                scrollBeyondLastLine: false,
                renderLineHighlight: "gutter",
                wordWrap: "on",
              }}
            />
          </div>

          {/* Results */}
          <div style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column", overflow: "hidden", background: "rgba(0,0,0,0.035)" }}>
            <div style={{ padding: "10px 16px", borderBottom: "1px solid var(--ws-border)", display: "flex", alignItems: "center", gap: 10, flexShrink: 0 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 7, color: "var(--ws-text-muted)", fontSize: 13, fontWeight: 700 }}>
                <Table2 size={14} />
                结果
                {result?.rows && <span className="ws-pill ws-pill--accent">{result.rows.length} 行</span>}
              </div>
              {result?.rows && result.rows.length > 0 && (
                <button className="ws-btn ws-btn--ghost" style={{ marginLeft: "auto", padding: "4px 10px", fontSize: 11 }} onClick={handleExportCSV}>
                  <Download size={12} />导出 CSV
                </button>
              )}
            </div>

            <div className="ws-scroll" style={{ flex: 1 }}>
              {isLoading && (
                <div style={{ padding: 24, display: "flex", flexDirection: "column", gap: 8 }}>
                  {[1, 2, 3].map((i) => <div key={i} className="ws-skeleton" style={{ height: 36 }} />)}
                </div>
              )}

              {result?.error && !isLoading && (
                <div className="ws-animate-in" style={{ margin: 16, display: "flex", gap: 10, padding: "12px 14px", borderRadius: "var(--ws-radius-sm)", background: "var(--ws-red-soft)", border: "1px solid rgba(213, 73, 65,0.28)", color: "#d54941", fontSize: 13 }}>
                  <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
                  {result.error}
                </div>
              )}

              {result?.rows && result?.columns && !isLoading && (
                <div className="ws-animate-in" style={{ overflowX: "auto" }}>
                  {result.rows.length === 0 ? (
                    <div className="ws-empty">
                      <div className="ws-empty-title">无结果</div>
                      <div className="ws-empty-body">查询返回 0 行。请尝试更宽泛的查询或检查您的数据。</div>
                    </div>
                  ) : (
                    <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12, color: "var(--ws-text)" }}>
                      <thead>
                        <tr style={{ borderBottom: "1px solid var(--ws-border)", background: "rgba(0,0,0,0.04)" }}>
                          <th style={{ padding: "8px 14px", textAlign: "left", color: "var(--ws-text-dim)", fontFamily: "monospace", fontSize: 11, fontWeight: 700, letterSpacing: "0.06em", width: 40 }}>#</th>
                          {result.columns.map((c) => (
                            <th key={c} style={{ padding: "8px 14px", textAlign: "left", color: "var(--ws-text-muted)", fontFamily: "monospace", fontSize: 11, fontWeight: 700, letterSpacing: "0.06em" }}>?{c}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {result.rows.map((r, i) => (
                          <tr key={i} style={{ borderBottom: "1px solid rgba(0, 82, 217,0.06)" }}>
                            <td style={{ padding: "7px 14px", color: "var(--ws-text-dim)", fontFamily: "monospace", fontSize: 11 }}>{i + 1}</td>
                            {(result.columns ?? []).map((c) => (
                              <td key={c} style={{ padding: "7px 14px", maxWidth: 300, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontFamily: "monospace" }} title={String(r[c] ?? "")}>
                                {r[c] != null ? (
                                  String(r[c]).startsWith("urn:") || String(r[c]).startsWith("http")
                                    ? <span style={{ color: "#1a7f37" }}>{String(r[c])}</span>
                                    : String(r[c])
                                ) : <span style={{ color: "var(--ws-text-dim)", fontStyle: "italic" }}>null</span>}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              )}

              {!result && !isLoading && (
                <div className="ws-empty">
                  <div className="ws-empty-icon"><Table2 size={28} /></div>
                  <div className="ws-empty-title">执行查询</div>
                  <div className="ws-empty-body">在上方编写 SPARQL 或选择一个模板，然后点击“执行查询”在此处查看结果。</div>
                  <div style={{ marginTop: 10, fontSize: 11.5, color: "#5a6b8c" }}>口径说明：画布仅显示活跃数据；此处可查全量历史，含已回收记录（带 valid_until 标记，可用于追溯与恢复）。</div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
