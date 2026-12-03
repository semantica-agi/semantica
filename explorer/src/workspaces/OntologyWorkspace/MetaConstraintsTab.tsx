import { useCallback, useEffect, useState } from "react";
import { Wrench } from "lucide-react";

interface SearchResult {
  uri: string;
  label: string;
  type: string;
  entity_type: string;
}

interface TermConstraints {
  uri: string;
  type: string;
  label: string;
  constraints: {
    required?: boolean;
    one_of?: string[];
    pattern?: string;
    min_count?: number;
    max_count?: number;
  };
  properties: Record<string, unknown>;
}

const inputStyle: React.CSSProperties = {
  width: "100%",
  padding: "6px 9px",
  border: "1px solid var(--ws-border, #d8dce6)",
  borderRadius: 6,
  fontSize: 12,
  boxSizing: "border-box",
  // 显式白底:压住 Chromium autofill 强制注入的绿/黄底(computed bg 不受作者样式控制,配合全局 inset 白影)
  background: "#ffffff",
};

export function MetaConstraintsTab() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [selectedUri, setSelectedUri] = useState("");
  const [term, setTerm] = useState<TermConstraints | null>(null);
  const [required, setRequired] = useState(false);
  const [oneOf, setOneOf] = useState("");
  const [pattern, setPattern] = useState("");
  const [minCount, setMinCount] = useState("");
  const [maxCount, setMaxCount] = useState("");
  const [message, setMessage] = useState("");
  const [turtle, setTurtle] = useState("");

  const search = useCallback(async (q: string) => {
    try {
      const res = await fetch(
        `/api/ontology/search?q=${encodeURIComponent(q)}&entity_type=property&limit=50`,
      );
      const data = (await res.json()) as SearchResult[];
      setResults(Array.isArray(data) ? data : []);
    } catch (error) {
      console.error("search failed", error);
    }
  }, []);

  // 进入页面即加载全部属性词条(后端空 q = 列全部),不再要求手动搜索才有数据
  useEffect(() => {
    void search("");
  }, [search]);

  // 默认载入列表首项:进入页面右侧面板即有内容(master-detail 标准行为)
  useEffect(() => {
    if (!selectedUri && results.length) void loadTerm(results[0].uri);
  }, [results]);

  const loadTerm = useCallback(async (uri: string) => {
    setMessage("");
    setTurtle("");
    try {
      const res = await fetch(
        // 全编码(含 %2F):分段编码会产生 "http%3A//" 字面双斜杠,经 Vite 代理会 404
        `/api/ontology/term/${encodeURIComponent(uri)}`,
      );
      if (!res.ok) {
        setMessage(`加载失败:${res.status}`);
        return;
      }
      const data = (await res.json()) as TermConstraints;
      setTerm(data);
      setSelectedUri(uri);
      setRequired(data.constraints.required === true);
      setOneOf((data.constraints.one_of ?? []).join(", "));
      setPattern(data.constraints.pattern ?? "");
      setMinCount(data.constraints.min_count?.toString() ?? "");
      setMaxCount(data.constraints.max_count?.toString() ?? "");
    } catch (error) {
      console.error("load failed", error);
      setMessage(`加载失败:${String(error)}`);
    }
  }, []);

  const save = useCallback(async () => {
    if (!selectedUri) return;
    const body: Record<string, unknown> = {
      required: required ? true : null,
      one_of: oneOf.trim()
        ? oneOf.split(/[,，、]/).map((s) => s.trim()).filter(Boolean)
        : null,
      pattern: pattern.trim() || null,
      min_count: minCount ? Number(minCount) : null,
      max_count: maxCount ? Number(maxCount) : null,
    };
    try {
      const res = await fetch(
        `/api/ontology/term/${selectedUri.split("/").map(encodeURIComponent).join("/")}`,
        { method: "PATCH", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body) },
      );
      const data = await res.json();
      setMessage(res.ok ? `已保存:${data.status}` : `保存失败:${data.detail ?? res.status}`);
      if (res.ok) await loadTerm(selectedUri);
    } catch (error) {
      setMessage(`保存失败:${String(error)}`);
    }
  }, [selectedUri, required, oneOf, pattern, minCount, maxCount, loadTerm]);

  const preview = useCallback(async () => {
    if (!selectedUri) return;
    try {
      const res = await fetch(
        `/api/ontology/term/${encodeURIComponent(selectedUri)}/shacl-preview`,
      );
      const data = await res.json();
      setTurtle(data.turtle ?? JSON.stringify(data));
    } catch (error) {
      setMessage(`预览失败:${String(error)}`);
    }
  }, [selectedUri]);


  // ---- 领域模板(P3:按领域创建类型的入口) ----

    // 轻提示:初次进入给一次空查询引导
  useEffect(() => {
    setMessage("先搜索属性名,选中词条后编辑约束(模具)。保存即生效,SHACL 预览可用于核对。");
  }, []);

  return (
    <div style={{ height: "100%", padding: 16, overflow: "hidden", display: "flex", flexDirection: "column", gap: 12 }}>
      {/* 业务闭环(紧凑单行 hero) */}
      <section style={{ display: "flex", alignItems: "baseline", gap: 12, padding: "12px 18px", border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 16, background: "linear-gradient(135deg, rgba(255, 255, 255,0.94), rgba(255, 255, 255,0.9))", flexShrink: 0, flexWrap: "wrap" }}>
        <b style={{ color: "rgba(0, 0, 0, 0.9)", fontSize: 17, letterSpacing: "-0.02em", whiteSpace: "nowrap", display: "inline-flex", alignItems: "center", gap: 7 }}>
          <Wrench size={15} color="#1f7a4d" />
          约束模具
        </b>
        <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 12.5, lineHeight: 1.5 }}>
          给属性词条定义约束(必填/选项/正则/数量)→ 实例层新建业务对象时表单自动按约束渲染 → SHACL 预览随时核对。约束即「模具」:决定实例数据长什么样。
        </span>
      </section>

      {/* 主区:搜索 + 结果列表 + 编辑表单,单卡上下结构(卡定高,列表内部滚动) */}
      <div style={{ background: "rgba(255, 255, 255,0.88)", border: "1px solid rgba(54, 110, 244,0.12)", borderRadius: 16, overflow: "hidden", flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}>
        <div style={{ display: "flex", gap: 8, padding: "12px 16px", borderBottom: "1px solid rgba(54, 110, 244,0.1)", flexShrink: 0 }}>
          <input
            style={{ ...inputStyle, flex: 1 }}
            placeholder="搜索属性词条(如:发生、质量)…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && search(query)}
          />
          <button onClick={() => search(query)} style={{ padding: "6px 16px", cursor: "pointer", borderRadius: 6, border: "1px solid #0672ff", background: "#0672ff", color: "#fff", fontSize: 12, fontWeight: 700 }}>搜索</button>
        </div>
        {/* 主区:左列表(主)| 右详情/编辑面板(从),master-detail */}
        <div style={{ flex: 1, minHeight: 0, display: "flex", gap: 12, padding: 16, overflow: "hidden" }}>
          <div style={{ width: 300, flexShrink: 0, overflowY: "auto", padding: "10px 12px", border: "1px solid rgba(54, 110, 244,0.08)", borderRadius: 12, background: "rgba(0, 0, 0, 0.02)", display: "flex", flexDirection: "column", gap: 4 }}>
            {!results.length && (
              <div style={{ color: "var(--ws-text-muted, #7a8aa6)", fontSize: 12, padding: "4px 6px" }}>
                {message || "没有匹配的属性词条;换个关键词试试。"}
              </div>
            )}
            {results.map((r) => (
              <button
                key={r.uri}
                onClick={() => loadTerm(r.uri)}
                style={{ textAlign: "left", padding: "6px 10px", borderRadius: 8, border: `1px solid ${r.uri === selectedUri ? "rgba(54, 110, 244,0.26)" : "transparent"}`, background: r.uri === selectedUri ? "var(--ws-accent-soft, #eef3fb)" : "transparent", cursor: "pointer", fontSize: 12 }}
              >
                <div style={{ fontWeight: 600 }}>{r.label || r.uri}</div>
                <div style={{ fontSize: 10.5, color: "var(--ws-text-muted, #7a8aa6)" }}>{r.type}</div>
              </button>
            ))}
          </div>
          <div style={{ flex: 1, minWidth: 0, overflowY: "auto", padding: 16, border: "1px solid rgba(54, 110, 244,0.08)", borderRadius: 12, background: "rgba(0, 0, 0, 0.02)" }}>
            {!term ? (
              <div style={{ color: "var(--ws-text-muted, #7a8aa6)", fontSize: 12.5 }}>
                从左侧选择一个属性词条,在此查看并编辑其约束(字段模板)。
              </div>
            ) : (
            <div style={{ maxWidth: 640, display: "flex", flexDirection: "column", gap: 12 }}>
              <div>
                <div style={{ fontSize: 15, fontWeight: 700 }}>{term.label || term.uri}</div>
                <div style={{ fontSize: 11, color: "var(--ws-text-muted, #7a8aa6)" }}>{term.type} · {term.uri}</div>
              </div>
              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 12.5 }}>
                <input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} />
                必填(required → sh:minCount=1)
              </label>
              <label style={{ fontSize: 12.5 }}>
                下拉选项 one_of(逗号分隔 → sh:in)
                <input style={{ ...inputStyle, marginTop: 4 }} value={oneOf} onChange={(e) => setOneOf(e.target.value)} placeholder="如: A, B, C" />
              </label>
              <label style={{ fontSize: 12.5 }}>
                正则 pattern(→ sh:pattern)
                <input style={{ ...inputStyle, marginTop: 4 }} value={pattern} onChange={(e) => setPattern(e.target.value)} placeholder="如: ^[A-Z]{2}\d+$" />
              </label>
              <div style={{ display: "flex", gap: 10 }}>
                <label style={{ fontSize: 12.5, flex: 1 }}>
                  最小数量 min_count
                  <input style={{ ...inputStyle, marginTop: 4 }} type="number" min={0} value={minCount} onChange={(e) => setMinCount(e.target.value)} />
                </label>
                <label style={{ fontSize: 12.5, flex: 1 }}>
                  最大数量 max_count
                  <input style={{ ...inputStyle, marginTop: 4 }} type="number" min={0} value={maxCount} onChange={(e) => setMaxCount(e.target.value)} />
                </label>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="primary" onClick={save} style={{ padding: "7px 16px", cursor: "pointer", fontWeight: 700, borderRadius: 6, border: "1px solid #0672ff", background: "#0672ff", color: "#fff" }}>保存约束</button>
                <button onClick={preview} style={{ padding: "7px 16px", cursor: "pointer", borderRadius: 6, border: "1px solid var(--ws-border, #d8dce6)", background: "#fff" }}>SHACL 预览</button>
              </div>
              {message && <div style={{ fontSize: 12, color: "var(--ws-text-muted, #5a6b8c)" }}>{message}</div>}
              {turtle && (
                <pre style={{ background: "#0f1729", color: "#cfe3ff", padding: 12, borderRadius: 8, fontSize: 11, overflow: "auto", maxHeight: 320 }}>{turtle}</pre>
              )}
            </div>
            )}
          </div>
        </div>
      </div>

    </div>
  );
}
