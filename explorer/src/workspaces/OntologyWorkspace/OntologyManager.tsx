import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  BookMarked,
  BookOpen,
  CheckCircle2,
  ExternalLink,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  ToggleLeft,
  ToggleRight,
} from "lucide-react";
import { OntologyLoader } from "./OntologyLoader";
import { OntologySearch } from "./OntologySearch";
import { SKOSVocabularyManager } from "./SKOSVocabularyManager";

interface OntologyEntry {
  uri: string;
  name: string;
  description?: string;
  format: string;
  status: "published" | "draft" | "external";
  source_url?: string;
  version?: string;
  class_count: number;
  concept_count: number;
  property_count: number;
  loaded_at: string;
  enabled: boolean;
  tags: string[];
}

type RightPanel = "none" | "search" | "skos";

const STATUS_COLORS: Record<string, string> = {
  published: "#2ba471",
  draft: "#e37318",
  external: "#0052d9",
};

const FORMAT_COLORS: Record<string, string> = {
  turtle: "#1f7a4d",
  xml: "#d54941",
  "json-ld": "#e37318",
  nt: "#5e3ab8",
  unknown: "rgba(0, 0, 0, 0.6)",
};

function StatusBadge({ status }: { status: string }) {
  const color = STATUS_COLORS[status] || "rgba(0, 0, 0, 0.6)";
  return (
    <span
      style={{
        padding: "2px 7px",
        borderRadius: 999,
        fontSize: 10,
        fontWeight: 700,
        letterSpacing: "0.07em",
        textTransform: "uppercase" as const,
        background: `${color}18`,
        border: `1px solid ${color}33`,
        color,
      }}
    >
      {status}
    </span>
  );
}

function FormatBadge({ format }: { format: string }) {
  const color = FORMAT_COLORS[format] || FORMAT_COLORS.unknown;
  return (
    <span
      style={{
        padding: "2px 7px",
        borderRadius: 999,
        fontSize: 10,
        fontWeight: 700,
        background: `${color}14`,
        border: `1px solid ${color}28`,
        color,
      }}
    >
      {format}
    </span>
  );
}

function Stat({ value, label }: { value: number; label: string }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 1 }}>
      <span style={{ color: "rgba(0, 0, 0, 0.9)", fontSize: 14, fontWeight: 800 }}>
        {value.toLocaleString()}
      </span>
      <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 10 }}>{label}</span>
    </div>
  );
}

function RegistryRow({
  entry,
  selected,
  onSelect,
  onToggle,
  onRefresh,
  onRemove,
}: {
  entry: OntologyEntry;
  selected: boolean;
  onSelect: (e: OntologyEntry) => void;
  onToggle: (uri: string) => void;
  onRefresh: (uri: string) => void;
  onRemove: (uri: string) => void;
}) {
  const [busyToggle, setBusyToggle] = useState(false);
  const [busyRefresh, setBusyRefresh] = useState(false);
  const [busyRemove, setBusyRemove] = useState(false);

  const handleToggle = async (ev: React.MouseEvent) => {
    ev.stopPropagation();
    setBusyToggle(true);
    await onToggle(entry.uri);
    setBusyToggle(false);
  };

  const handleRefresh = async (ev: React.MouseEvent) => {
    ev.stopPropagation();
    setBusyRefresh(true);
    await onRefresh(entry.uri);
    setBusyRefresh(false);
  };

  const handleRemove = async (ev: React.MouseEvent) => {
    ev.stopPropagation();
    if (!window.confirm(`确定要从注册表中移除“${entry.name}”吗？`)) return;
    setBusyRemove(true);
    await onRemove(entry.uri);
    setBusyRemove(false);
  };

  return (
    <div
      onClick={() => onSelect(entry)}
      style={{
        ...rowStyle,
        background: selected
          ? "rgba(0, 82, 217,0.1)"
          : "rgba(0, 0, 0, 0.03)",
        borderColor: selected
          ? "rgba(54, 110, 244,0.26)"
          : "rgba(54, 110, 244,0.08)",
        opacity: entry.enabled ? 1 : 0.55,
      }}
    >
      <div style={rowMainStyle}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <span style={rowNameStyle}>{entry.name}</span>
          <StatusBadge status={entry.status} />
          <FormatBadge format={entry.format} />
          {!entry.enabled && (
            <span style={disabledBadgeStyle}>已禁用</span>
          )}
        </div>
        <div style={rowUriStyle}>{entry.uri}</div>
        {entry.source_url && (
          <a
            href={entry.source_url}
            target="_blank"
            rel="noreferrer"
            onClick={(e) => e.stopPropagation()}
            style={sourceLinkStyle}
          >
            <ExternalLink size={10} />
            {entry.source_url.slice(0, 60)}{entry.source_url.length > 60 ? "…" : ""}
          </a>
        )}
      </div>

      <div style={rowStatsStyle}>
        <Stat value={entry.class_count} label="类" />
        <Stat value={entry.concept_count} label="概念" />
        <Stat value={entry.property_count} label="属性" />
      </div>

      <div style={rowActionsStyle}>
        <button
          title={entry.enabled ? "禁用" : "启用"}
          onClick={handleToggle}
          disabled={busyToggle}
          style={actionBtnStyle}
        >
          {busyToggle ? (
            <Loader2 size={13} style={{ animation: "spin 0.8s linear infinite" }} />
          ) : entry.enabled ? (
            <ToggleRight size={15} color="#2ba471" />
          ) : (
            <ToggleLeft size={15} color="rgba(0, 0, 0, 0.6)" />
          )}
        </button>

        {entry.source_url && (
          <button
            title="从源 URL 重新获取"
            onClick={handleRefresh}
            disabled={busyRefresh}
            style={actionBtnStyle}
          >
            {busyRefresh ? (
              <Loader2 size={13} style={{ animation: "spin 0.8s linear infinite" }} />
            ) : (
              <RefreshCw size={13} color="#0052d9" />
            )}
          </button>
        )}

        <button
          title="从注册表中移除"
          onClick={handleRemove}
          disabled={busyRemove}
          style={{ ...actionBtnStyle, color: "#d54941" }}
        >
          {busyRemove ? (
            <Loader2 size={13} style={{ animation: "spin 0.8s linear infinite" }} />
          ) : (
            <Trash2 size={13} />
          )}
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

export function OntologyManager() {
  const [entries, setEntries] = useState<OntologyEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [searchQ, setSearchQ] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [showLoader, setShowLoader] = useState(false);
  const [selectedEntry, setSelectedEntry] = useState<OntologyEntry | null>(null);
  const [rightPanel, setRightPanel] = useState<RightPanel>("none");
  const [actionMsg, setActionMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [prevSearchQ, setPrevSearchQ] = useState(searchQ);
  if (searchQ !== prevSearchQ) {
    setPrevSearchQ(searchQ);
    setLoading(true);
    setActionMsg(null);
  }

  const flashMsg = useCallback((type: "ok" | "err", text: string) => {
    setActionMsg({ type, text });
    setTimeout(() => setActionMsg(null), 3000);
  }, []);

  const fetchRegistry = useCallback(async () => {
    setLoading(true);
    setActionMsg(null);
    try {
      const params = new URLSearchParams();
      if (searchQ) params.set("q", searchQ);
      const res = await fetch(`/api/ontology/registry?${params}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      setEntries(data);
      if (res.status === 207) flashMsg("err", data.message || "警告：加载注册表部分成功。");
    } catch {
      setEntries([]);
      flashMsg("err", "无法加载本体注册表");
    } finally {
      setLoading(false);
    }
  }, [searchQ, flashMsg]);

  useEffect(() => {
    let ignore = false;
    async function fetchInitial() {
      try {
        const params = new URLSearchParams();
        if (searchQ) params.set("q", searchQ);
        const res = await fetch(`/api/ontology/registry?${params}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        if (ignore) return;
        setEntries(data);
        if (res.status === 207) flashMsg("err", data.message || "警告：加载注册表部分成功。");
      } catch {
        if (!ignore) {
          setEntries([]);
          flashMsg("err", "无法加载本体注册表");
        }
      } finally {
        if (!ignore) setLoading(false);
      }
    }
    void fetchInitial();
    return () => { ignore = true; };
  }, [searchQ, flashMsg]);

  const handleToggle = useCallback(async (uri: string) => {
    try {
      const res = await fetch(`/api/ontology/${encodeURIComponent(uri)}/toggle`, {
        method: "PATCH",
      });
      if (!res.ok) throw new Error("Toggle failed");
      const data = await res.json();
      setEntries((prev) =>
        prev.map((e) => (e.uri === uri ? { ...e, enabled: data.enabled } : e))
      );
    } catch {
      flashMsg("err", "无法切换本体状态");
    }
  }, []);

  const handleRefresh = useCallback(async (uri: string) => {
    try {
      const res = await fetch(`/api/ontology/${encodeURIComponent(uri)}/refresh`, {
        method: "POST",
      });
      if (!res.ok) throw new Error("Refresh failed");
      flashMsg("ok", "本体已刷新");
      fetchRegistry();
    } catch {
      flashMsg("err", "刷新失败 — 请检查源 URL");
    }
  }, [fetchRegistry]);

  const handleRemove = useCallback(async (uri: string) => {
    try {
      const res = await fetch(`/api/ontology/${encodeURIComponent(uri)}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Remove failed");
      setEntries((prev) => prev.filter((e) => e.uri !== uri));
      if (selectedEntry?.uri === uri) setSelectedEntry(null);
      flashMsg("ok", "已从注册表中移除");
    } catch {
      flashMsg("err", "无法移除本体");
    }
  }, [selectedEntry]);

  const handleSelect = (entry: OntologyEntry) => {
    setSelectedEntry((prev) => (prev?.uri === entry.uri ? null : entry));
    setRightPanel("none");
  };

  const handleLoaded = () => {
    setShowLoader(false);
    fetchRegistry();
  };

  const filteredEntries = entries.filter((e) => {
    if (statusFilter === "owl") return ["owl:Ontology"].includes(e.format) || e.format === "xml" || e.format === "turtle";
    if (statusFilter === "skos") return e.concept_count > 0;
    if (statusFilter === "internal") return e.status === "draft" || e.status === "published";
    if (statusFilter === "external") return e.status === "external";
    return true;
  });

  const isSKOS = selectedEntry ? selectedEntry.concept_count > 0 : false;

  return (
    <>
      {showLoader && (
        <OntologyLoader
          onLoaded={handleLoaded}
          onClose={() => setShowLoader(false)}
        />
      )}

      <div style={shellStyle}>
        {/* Hero(紧凑单行) */}
        <section style={heroStyle}>
          <h2 style={heroTitleStyle}>
            <BookMarked size={15} color="#1f7a4d" />
            已注册的本体
          </h2>
          <p style={heroTextStyle}>
            管理已加载的 OWL / SKOS 本体:查看状态与规模,选中查看详情,启用、刷新或移除。
          </p>
        </section>

        {/* 工具栏 + 列表:同一张内容卡 */}
        <div style={contentCardStyle}>
        {/* Toolbar */}
        <div style={toolbarStyle}>
          <div style={searchBoxStyle}>
            <Search size={14} color="rgba(0, 0, 0, 0.6)" />
            <input
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              placeholder="按名称、URI 或命名空间搜索本体…"
              style={searchInputStyle}
            />
          </div>

          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {(["all", "owl", "skos", "internal", "external"] as const).map((f) => (
              <button
                key={f}
                onClick={() => setStatusFilter(f)}
                style={{
                  ...filterPillBase,
                  ...(statusFilter === f ? filterPillActive : filterPillIdle),
                }}
              >
                {f === "all" ? "全部" : f === "internal" ? "内部" : f === "external" ? "外部" : f === "skos" ? "含SKOS概念" : "OWL文件"}
              </button>
            ))}
          </div>

          <div style={{ display: "flex", gap: 8, marginLeft: "auto" }}>
            <button
              onClick={() => setRightPanel((p) => (p === "search" ? "none" : "search"))}
              style={{
                ...toolBtnStyle,
                ...(rightPanel === "search" ? toolBtnActive : {}),
              }}
            >
              <Search size={13} />
              实体搜索
            </button>
            <button
              onClick={() => setShowLoader(true)}
              style={primaryToolBtnStyle}
            >
              <Plus size={13} />
              加载本体
            </button>
          </div>
        </div>

        {actionMsg && (
          <div
            style={{
              ...actionMsgStyle,
              borderColor:
                actionMsg.type === "ok"
                  ? "rgba(43, 164, 113,0.22)"
                  : "rgba(213, 73, 65,0.22)",
              background:
                actionMsg.type === "ok"
                  ? "rgba(43, 164, 113,0.06)"
                  : "rgba(213, 73, 65,0.06)",
              color: actionMsg.type === "ok" ? "#2ba471" : "#d54941",
            }}
          >
            {actionMsg.type === "ok" ? (
              <CheckCircle2 size={13} />
            ) : (
              <AlertCircle size={13} />
            )}
            {actionMsg.text}
          </div>
        )}

        {/* Main content area */}
        <div style={mainAreaStyle}>
          {/* Registry list */}
          <div style={listPanelStyle}>
            {loading ? (
              <div style={centerStyle}>
                <Loader2 size={22} color="#0052d9" style={{ animation: "spin 1s linear infinite" }} />
                <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 13, marginTop: 10 }}>正在加载注册表…</span>
              </div>
            ) : filteredEntries.length === 0 ? (
              <div style={emptyStateStyle}>
                <BookMarked size={36} color="rgba(0, 82, 217,0.18)" />
                <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 14, fontWeight: 600, marginTop: 14 }}>
                  {searchQ ? "没有匹配您搜索的本体" : "尚未加载任何本体"}
                </div>
                <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 12, marginTop: 6, textAlign: "center", maxWidth: 300, lineHeight: 1.6 }}>
                  {searchQ
                    ? "请尝试其他搜索词或清除筛选。"
                    : <>从 URL 导入、上传文件或创建新本体即可开始。点击上方的<strong style={{ color: "#366ef4" }}>加载本体</strong>。</>}
                </div>
                {!searchQ && (
                  <button onClick={() => setShowLoader(true)} style={{ ...primaryToolBtnStyle, marginTop: 18 }}>
                    <Plus size={13} />
                    加载本体
                  </button>
                )}
              </div>
            ) : (
              <div style={listStyle}>
                <div style={listHeaderStyle}>
                  <span style={listHeaderTextStyle}>
                    {filteredEntries.length} 个本体
                  </span>
                </div>
                {filteredEntries.map((entry) => (
                  <RegistryRow
                    key={entry.uri}
                    entry={entry}
                    selected={selectedEntry?.uri === entry.uri}
                    onSelect={handleSelect}
                    onToggle={handleToggle}
                    onRefresh={handleRefresh}
                    onRemove={handleRemove}
                  />
                ))}
              </div>
            )}
          </div>

          {/* Right panel */}
          {rightPanel === "search" && (
            <div style={rightPanelStyle}>
              <div style={rightPanelHeaderStyle}>
                <span style={rightPanelTitleStyle}>实体搜索</span>
                <button onClick={() => setRightPanel("none")} style={closePanelBtnStyle}>×</button>
              </div>
              <OntologySearch />
            </div>
          )}

          {rightPanel === "none" && selectedEntry && (
            <div style={rightPanelStyle}>
              <div style={rightPanelHeaderStyle}>
                <span style={rightPanelTitleStyle}>{selectedEntry.name}</span>
                <div style={{ display: "flex", gap: 6 }}>
                  {isSKOS && (
                    <button
                      onClick={() => setRightPanel("skos")}
                      style={browseBtnStyle}
                    >
                      <BookOpen size={12} />
                      浏览 SKOS
                    </button>
                  )}
                  <button onClick={() => setSelectedEntry(null)} style={closePanelBtnStyle}>×</button>
                </div>
              </div>
              <div style={detailBodyStyle}>
                <DetailSection label="URI">
                  <span style={{ fontFamily: "monospace", fontSize: 11, wordBreak: "break-all", color: "rgba(0, 0, 0, 0.7)" }}>
                    {selectedEntry.uri}
                  </span>
                </DetailSection>
                {selectedEntry.description && (
                  <DetailSection label="描述">
                    <span style={{ color: "rgba(0, 0, 0, 0.7)", fontSize: 13, lineHeight: 1.6 }}>
                      {selectedEntry.description}
                    </span>
                  </DetailSection>
                )}
                {selectedEntry.source_url && (
                  <DetailSection label="源 URL">
                    <a
                      href={selectedEntry.source_url}
                      target="_blank"
                      rel="noreferrer"
                      style={{ color: "#0052d9", fontSize: 11, wordBreak: "break-all" }}
                    >
                      {selectedEntry.source_url}
                    </a>
                  </DetailSection>
                )}
                {selectedEntry.version && (
                  <DetailSection label="版本">
                    <span style={{ color: "rgba(0, 0, 0, 0.7)", fontSize: 12 }}>{selectedEntry.version}</span>
                  </DetailSection>
                )}
                {selectedEntry.loaded_at && (
                  <DetailSection label="加载时间">
                    <span style={{ color: "rgba(0, 0, 0, 0.7)", fontSize: 12 }}>
                      {new Date(selectedEntry.loaded_at).toLocaleString()}
                    </span>
                  </DetailSection>
                )}
                <div style={statRowStyle}>
                  <StatBlock value={selectedEntry.class_count} label="类" color="#5e3ab8" />
                  <StatBlock value={selectedEntry.concept_count} label="概念" color="#1f7a4d" />
                  <StatBlock value={selectedEntry.property_count} label="属性" color="#e37318" />
                </div>
                {selectedEntry.tags.length > 0 && (
                  <DetailSection label="标签">
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      {selectedEntry.tags.map((tag) => (
                        <span key={tag} style={tagChipStyle}>{tag}</span>
                      ))}
                    </div>
                  </DetailSection>
                )}
              </div>
            </div>
          )}

          {rightPanel === "skos" && selectedEntry && (
            <div style={rightPanelStyle}>
              <div style={rightPanelHeaderStyle}>
                <span style={rightPanelTitleStyle}>SKOS — {selectedEntry.name}</span>
                <div style={{ display: "flex", gap: 6 }}>
                  <button onClick={() => setRightPanel("none")} style={browseBtnStyle}>
                    <Layers size={12} />
                    注册表详情
                  </button>
                  <button onClick={() => setRightPanel("none")} style={closePanelBtnStyle}>×</button>
                </div>
              </div>
              <SKOSVocabularyManager schemeUri={selectedEntry.uri} />
            </div>
          )}
        </div>
        </div>
      </div>
    </>
  );
}

/* ─── sub-components ─────────────────────────────────────────────────── */

function DetailSection({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div style={{ borderTop: "1px solid rgba(0, 0, 0, 0.05)", paddingTop: 10, paddingBottom: 2 }}>
      <div style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 10, fontWeight: 700, textTransform: "uppercase" as const, letterSpacing: "0.07em", marginBottom: 4 }}>
        {label}
      </div>
      {children}
    </div>
  );
}

function StatBlock({ value, label, color }: { value: number; label: string; color: string }) {
  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 2, padding: "10px 6px", background: "rgba(0, 0, 0, 0.02)", borderRadius: 8, border: "1px solid rgba(0, 0, 0, 0.05)" }}>
      <span style={{ color, fontSize: 18, fontWeight: 800 }}>{value.toLocaleString()}</span>
      <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 10 }}>{label}</span>
    </div>
  );
}

/* ─── styles ─────────────────────────────────────────────────────────── */

const shellStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  width: "100%",
  height: "100%",
  background: "transparent",
  overflow: "hidden",
  padding: 22,
  gap: 16,
};

// 对齐 tab 同款 hero 头部(紧凑单行)
const heroStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "baseline",
  gap: 12,
  padding: "12px 18px",
  border: "1px solid rgba(54, 110, 244,0.12)",
  borderRadius: 16,
  background: "linear-gradient(135deg, rgba(255, 255, 255,0.94), rgba(255, 255, 255,0.9))",
  flexShrink: 0,
  flexWrap: "wrap",
};

const heroTitleStyle: React.CSSProperties = {
  margin: 0,
  display: "inline-flex",
  alignItems: "center",
  gap: 7,
  color: "rgba(0, 0, 0, 0.9)",
  fontSize: 17,
  letterSpacing: "-0.02em",
  whiteSpace: "nowrap",
};

const heroTextStyle: React.CSSProperties = {
  margin: 0,
  color: "rgba(0, 0, 0, 0.6)",
  lineHeight: 1.5,
  fontSize: 12.5,
};

const toolbarStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 10,
  padding: "12px 16px",
  borderBottom: "1px solid rgba(54, 110, 244,0.1)",
  flexWrap: "wrap",
  flexShrink: 0,
};

// 工具栏 + 列表合并成的单张内容卡
const contentCardStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  flex: 1,
  minHeight: 0,
  border: "1px solid rgba(54, 110, 244,0.12)",
  borderRadius: 20,
  background: "rgba(255, 255, 255,0.78)",
  overflow: "hidden",
};

const searchBoxStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  padding: "7px 12px",
  borderRadius: 10,
  border: "1px solid rgba(54, 110, 244,0.14)",
  background: "rgba(255, 255, 255,0.9)",
  flex: "0 0 clamp(240px, 22vw, 280px)",
};

const searchInputStyle: React.CSSProperties = {
  background: "transparent",
  border: "none",
  outline: "none",
  color: "rgba(0, 0, 0, 0.9)",
  fontSize: 12,
  width: "100%",
};

const filterPillBase: React.CSSProperties = {
  padding: "5px 11px",
  borderRadius: 999,
  border: "1px solid transparent",
  fontSize: 11,
  fontWeight: 700,
  cursor: "pointer",
  transition: "160ms ease",
};

const filterPillIdle: React.CSSProperties = {
  background: "transparent",
  color: "rgba(0, 0, 0, 0.6)",
  borderColor: "rgba(54, 110, 244,0.1)",
};

const filterPillActive: React.CSSProperties = {
  background: "rgba(0, 82, 217,0.14)",
  color: "rgba(0, 0, 0, 0.9)",
  borderColor: "rgba(54, 110, 244,0.26)",
};

const toolBtnStyle: React.CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 6,
  padding: "7px 12px",
  borderRadius: 8,
  border: "1px solid rgba(54, 110, 244,0.16)",
  background: "rgba(0, 82, 217,0.06)",
  color: "rgba(0, 0, 0, 0.6)",
  fontSize: 12,
  fontWeight: 600,
  cursor: "pointer",
};

const toolBtnActive: React.CSSProperties = {
  background: "rgba(0, 82, 217,0.16)",
  color: "rgba(0, 0, 0, 0.9)",
  borderColor: "rgba(54, 110, 244,0.28)",
};

const primaryToolBtnStyle: React.CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 7,
  padding: "7px 14px",
  borderRadius: 9,
  border: "1px solid rgba(0, 82, 217,0.3)",
  background: "linear-gradient(135deg, rgba(0, 82, 217,0.2), rgba(0, 82, 217,0.08))",
  color: "#366ef4",
  fontSize: 12,
  fontWeight: 700,
  cursor: "pointer",
};

const actionMsgStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 8,
  padding: "8px 18px",
  fontSize: 12,
  borderBottom: "1px solid",
  flexShrink: 0,
};

const mainAreaStyle: React.CSSProperties = {
  flex: 1,
  minHeight: 0,
  display: "flex",
  overflow: "hidden",
};

const listPanelStyle: React.CSSProperties = {
  flex: 1,
  minWidth: 0,
  overflowY: "auto",
};

const listStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  padding: "14px 16px",
  gap: 8,
};

const listHeaderStyle: React.CSSProperties = {
  paddingBottom: 6,
};

const listHeaderTextStyle: React.CSSProperties = {
  color: "rgba(0, 0, 0, 0.55)",
  fontSize: 11,
  fontWeight: 800,
  letterSpacing: "0.08em",
  textTransform: "uppercase",
};

const rowStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  gap: 14,
  padding: "12px 14px",
  borderRadius: 12,
  border: "1px solid",
  cursor: "pointer",
  transition: "160ms ease",
};

const rowMainStyle: React.CSSProperties = {
  flex: 1,
  minWidth: 0,
  display: "flex",
  flexDirection: "column",
  gap: 4,
};

const rowNameStyle: React.CSSProperties = {
  color: "rgba(0, 0, 0, 0.9)",
  fontSize: 14,
  fontWeight: 700,
};

const rowUriStyle: React.CSSProperties = {
  color: "rgba(0, 0, 0, 0.6)",
  fontSize: 11,
  fontFamily: "monospace",
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
};

const sourceLinkStyle: React.CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 4,
  color: "#0052d9",
  fontSize: 11,
  textDecoration: "none",
};

const rowStatsStyle: React.CSSProperties = {
  display: "flex",
  gap: 16,
  flexShrink: 0,
};

const rowActionsStyle: React.CSSProperties = {
  display: "flex",
  gap: 4,
  flexShrink: 0,
};

const actionBtnStyle: React.CSSProperties = {
  background: "transparent",
  border: "none",
  cursor: "pointer",
  padding: 5,
  borderRadius: 6,
  display: "grid",
  placeItems: "center",
  color: "rgba(0, 0, 0, 0.6)",
};

const rightPanelStyle: React.CSSProperties = {
  width: 360,
  flexShrink: 0,
  display: "flex",
  flexDirection: "column",
  borderLeft: "1px solid rgba(54, 110, 244,0.1)",
  background: "rgba(255, 255, 255,0.6)",
  overflow: "hidden",
};

const rightPanelHeaderStyle: React.CSSProperties = {
  display: "flex",
  alignItems: "center",
  justifyContent: "space-between",
  padding: "14px 16px",
  borderBottom: "1px solid rgba(54, 110, 244,0.1)",
  flexShrink: 0,
};

const rightPanelTitleStyle: React.CSSProperties = {
  color: "rgba(0, 0, 0, 0.9)",
  fontSize: 13,
  fontWeight: 700,
  overflow: "hidden",
  textOverflow: "ellipsis",
  whiteSpace: "nowrap",
};

const closePanelBtnStyle: React.CSSProperties = {
  background: "transparent",
  border: "none",
  color: "rgba(0, 0, 0, 0.6)",
  cursor: "pointer",
  fontSize: 18,
  lineHeight: 1,
  padding: "0 2px",
};

const browseBtnStyle: React.CSSProperties = {
  display: "inline-flex",
  alignItems: "center",
  gap: 5,
  padding: "4px 10px",
  borderRadius: 7,
  border: "1px solid rgba(54, 110, 244,0.18)",
  background: "rgba(0, 82, 217,0.06)",
  color: "#366ef4",
  fontSize: 11,
  fontWeight: 600,
  cursor: "pointer",
};

const detailBodyStyle: React.CSSProperties = {
  padding: "14px 16px",
  overflowY: "auto",
  flex: 1,
  display: "flex",
  flexDirection: "column",
  gap: 0,
};

const statRowStyle: React.CSSProperties = {
  display: "flex",
  gap: 6,
  marginTop: 12,
  marginBottom: 4,
};

const tagChipStyle: React.CSSProperties = {
  padding: "3px 8px",
  borderRadius: 999,
  background: "rgba(0, 0, 0, 0.04)",
  border: "1px solid rgba(0, 0, 0, 0.08)",
  color: "rgba(0, 0, 0, 0.6)",
  fontSize: 11,
};

const disabledBadgeStyle: React.CSSProperties = {
  padding: "2px 7px",
  borderRadius: 999,
  fontSize: 10,
  fontWeight: 700,
  background: "rgba(0,0,0,0.04)",
  border: "1px solid rgba(0, 0, 0,0.2)",
  color: "rgba(0, 0, 0, 0.6)",
};

const centerStyle: React.CSSProperties = {
  display: "flex",
  flexDirection: "column",
  alignItems: "center",
  justifyContent: "center",
  height: "100%",
  padding: 40,
};

const emptyStateStyle: React.CSSProperties = {
  ...centerStyle,
  textAlign: "center",
};
