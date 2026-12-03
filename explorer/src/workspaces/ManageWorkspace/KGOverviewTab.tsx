/**
 * src/workspaces/ManageWorkspace/KGOverviewTab.tsx
 *
 * Quick-view dashboard for the Knowledge Graph: node/edge counts,
 * type distributions, and top connected nodes.
 */
import { useState, useEffect, useCallback } from "react";
import { Network, RefreshCw, Loader2 } from "lucide-react";

interface KGStats {
  node_count: number;
  edge_count: number;
  node_types?: Record<string, number>;
  edge_types?: Record<string, number>;
  [key: string]: unknown;
}

interface NodeItem {
  id: string;
  type: string;
  content: string;
  properties?: Record<string, unknown>;
}

interface NodeListResponse {
  nodes: NodeItem[];
  total: number;
}

function TypeBar({ label, count, total, color }: { label: string; count: number; total: number; color: string }) {
  const pct = total > 0 ? Math.round((count / total) * 100) : 0;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "5px 0" }}>
      <div style={{ width: 120, flexShrink: 0, color: "rgba(0, 0, 0, 0.7)", fontSize: 12, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={label}>
        {label}
      </div>
      <div style={{ flex: 1, height: 6, borderRadius: 999, background: "rgba(0, 0, 0, 0.06)", overflow: "hidden" }}>
        <div
          style={{
            width: `${pct}%`,
            height: "100%",
            borderRadius: 999,
            background: color,
            transition: "width 400ms ease",
          }}
        />
      </div>
      <div style={{ width: 52, textAlign: "right", flexShrink: 0, display: "flex", gap: 6, justifyContent: "flex-end" }}>
        <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 11 }}>{count.toLocaleString()}</span>
        <span style={{ color: "rgba(0, 0, 0, 0.6)", fontSize: 11 }}>{pct}%</span>
      </div>
    </div>
  );
}

const NODE_COLORS = ["#3E79F2", "#149287", "#2F9F61", "#555FD6", "#8A56D8", "#B65473", "#A0771D", "#0052d9", "#e37318"];
const EDGE_COLORS = ["#2ba471", "#0052d9", "#5e3ab8", "#e37318", "#d54941", "#0052d9", "#0052d9", "#8A56D8"];

function buildTypeMap(nodes: NodeItem[], key: keyof NodeItem): Record<string, number> {
  const map: Record<string, number> = {};
  for (const node of nodes) {
    const val = String(node[key] ?? "unknown");
    map[val] = (map[val] ?? 0) + 1;
  }
  return map;
}

export function KGOverviewTab() {
  const [stats, setStats] = useState<KGStats | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [topNodes, setTopNodes] = useState<{ node: NodeItem; neighborCount: number }[]>([]);
  const [nodeTypeMap, setNodeTypeMap] = useState<Record<string, number>>({});

  const fetchOverview = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [statsRes, nodesRes] = await Promise.all([
        fetch("/api/graph/stats"),
        fetch("/api/graph/nodes?limit=500"),
      ]);

      if (!statsRes.ok) throw new Error(`统计数据获取失败（${statsRes.status}）`);
      if (!nodesRes.ok) throw new Error(`节点数据获取失败（${nodesRes.status}）`);

      const statsData: KGStats = await statsRes.json();
      setStats(statsData);
      if (statsRes.status === 207) {
        setError((statsData as any).message || "警告：统计数据部分加载成功。");
      }

      const nodesData: NodeListResponse = await nodesRes.json();
      const nodes = nodesData.nodes ?? [];
      setNodeTypeMap(buildTypeMap(nodes, "type"));
      if (nodesRes.status === 207) {
        const nodesMessage = (nodesData as any).message || "警告：节点数据部分加载成功。";
        setError((prev) => (prev ? `${prev} ${nodesMessage}` : nodesMessage));
      }

      // Simulate neighbor counts via edges fetch for top-N
      const edgesRes = await fetch("/api/graph/edges?limit=2000");
      if (edgesRes.ok) {
        const edgesData = await edgesRes.json();
        // K6-M5: 统一闭窗谓词——未来时间窗不滤,仅已闭窗(软删)滤除
        const windowClosed = (v?: string) => { if (!v) return false; const ts = new Date(v).getTime(); return Number.isNaN(ts) ? true : ts <= Date.now(); };
        const edges: { source: string; target: string }[] = (edgesData.edges ?? []).filter((e: { valid_until?: string }) => !windowClosed(e.valid_until));
        const degreeMap: Record<string, number> = {};
        for (const edge of edges) {
          degreeMap[edge.source] = (degreeMap[edge.source] ?? 0) + 1;
          degreeMap[edge.target] = (degreeMap[edge.target] ?? 0) + 1;
        }
        const sorted = nodes
          .map((n) => ({ node: n, neighborCount: degreeMap[n.id] ?? 0 }))
          .sort((a, b) => b.neighborCount - a.neighborCount)
          .slice(0, 10);
        setTopNodes(sorted);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载图谱概览失败。请确保服务器正在运行。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let ignore = false;
    async function fetchInitial() {
      if (!ignore) {
        setLoading(true);
        setError("");
      }
      try {
        const [statsRes, nodesRes] = await Promise.all([
          fetch("/api/graph/stats"),
          fetch("/api/graph/nodes?limit=500"),
        ]);

        if (!statsRes.ok) throw new Error(`统计数据获取失败（${statsRes.status}）`);
        if (!nodesRes.ok) throw new Error(`节点数据获取失败（${nodesRes.status}）`);

        const statsData: KGStats = await statsRes.json();
        if (!ignore) {
          setStats(statsData);
          if (statsRes.status === 207) {
            setError((statsData as { message?: string }).message || "警告：统计数据部分加载成功。");
          }
        }

        const nodesData: NodeListResponse = await nodesRes.json();
        const nodes = nodesData.nodes ?? [];
        if (!ignore) {
          setNodeTypeMap(buildTypeMap(nodes, "type"));
          if (nodesRes.status === 207) {
            const nodesMessage = (nodesData as { message?: string }).message || "警告：节点数据部分加载成功。";
            setError((prev) => (prev ? `${prev} ${nodesMessage}` : nodesMessage));
          }
        }

        // Simulate neighbor counts via edges fetch for top-N
        const edgesRes = await fetch("/api/graph/edges?limit=2000");
        if (edgesRes.ok) {
          const edgesData = await edgesRes.json();
          // K6-M5: 统一闭窗谓词——未来时间窗不滤,仅已闭窗(软删)滤除
        const windowClosed = (v?: string) => { if (!v) return false; const ts = new Date(v).getTime(); return Number.isNaN(ts) ? true : ts <= Date.now(); };
        const edges: { source: string; target: string }[] = (edgesData.edges ?? []).filter((e: { valid_until?: string }) => !windowClosed(e.valid_until));
          const degreeMap: Record<string, number> = {};
          for (const edge of edges) {
            degreeMap[edge.source] = (degreeMap[edge.source] ?? 0) + 1;
            degreeMap[edge.target] = (degreeMap[edge.target] ?? 0) + 1;
          }
          const sorted = nodes
            .map((n) => ({ node: n, neighborCount: degreeMap[n.id] ?? 0 }))
            .sort((a, b) => b.neighborCount - a.neighborCount)
            .slice(0, 10);
          if (!ignore) setTopNodes(sorted);
        }
      } catch (err) {
        if (!ignore) setError(err instanceof Error ? err.message : "加载图谱概览失败。请确保服务器正在运行。");
      } finally {
        if (!ignore) setLoading(false);
      }
    }
    void fetchInitial();
    return () => { ignore = true; };
  }, []);

  const nodeTypeEntries = Object.entries(nodeTypeMap).sort((a, b) => b[1] - a[1]);
  const edgeTypeEntries = stats?.edge_types
    ? Object.entries(stats.edge_types).sort((a, b) => b[1] - a[1])
    : [];

  const totalNodes = stats?.node_count ?? 0;
  const totalEdges = stats?.edge_count ?? 0;

  const statCards = [
    { label: "节点",   value: totalNodes.toLocaleString(), color: "var(--ws-accent)",  sub: `${nodeTypeEntries.length} 种类型` },
    { label: "边",   value: totalEdges.toLocaleString(), color: "var(--ws-green)",   sub: `${edgeTypeEntries.length} 种关系类型` },
    { label: "密度", value: totalNodes > 1 ? ((totalEdges / (totalNodes * (totalNodes - 1))) * 100).toFixed(3) + "%" : "—", color: "var(--ws-purple)", sub: "图谱密度" },
  ];

  return (
    <div className="ws-page">
      {error ? (
        <div style={{ margin: "16px 22px 0 22px", padding: 12, borderRadius: 14, color: "#d54941", background: "rgba(213, 73, 65,0.1)", border: "1px solid rgba(213, 73, 65,0.18)" }}>
          {error}
        </div>
      ) : null}

      {/* Header */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "16px 22px", borderBottom: "1px solid var(--ws-border)", flexShrink: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ width: 32, height: 32, borderRadius: 9, background: "var(--ws-accent-soft)", border: "1px solid var(--ws-border-strong)", display: "grid", placeItems: "center", color: "var(--ws-accent)" }}>
            <Network size={16} />
          </div>
          <div>
            <div style={{ color: "var(--ws-text)", fontSize: 15, fontWeight: 700, lineHeight: 1 }}>知识图谱概览</div>
            <div className="ws-body" style={{ fontSize: 11, marginTop: 2 }}>节点/边数量、类型分布与连接最多的节点</div>
          </div>
        </div>
        <button className="ws-btn ws-btn--ghost" onClick={() => void fetchOverview()} disabled={loading} style={{ padding: "6px 12px" }}>
          {loading ? <Loader2 size={13} className="ws-spin" /> : <RefreshCw size={13} />}
          刷新
        </button>
      </div>



      <div className="ws-scroll" style={{ flex: 1, padding: "18px 22px", display: "flex", flexDirection: "column", gap: 16 }}>
        {/* Stat cards */}
        <div className="ws-stat-grid ws-stat-grid--3" style={{ flexShrink: 0 }}>
          {statCards.map(({ label, value, color, sub }) => (
            <div key={label} className="ws-stat-card">
              <div className="ws-eyebrow" style={{ marginBottom: 6 }}>{label}</div>
              <div className="ws-stat-value" style={{ color }}>{loading ? "—" : value}</div>
              <div className="ws-stat-label">{sub}</div>
            </div>
          ))}
        </div>

        {/* Type breakdowns */}
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
          <div className="ws-card" style={{ flexShrink: 0, padding: "16px 18px", gap: 8, display: "flex", flexDirection: "column" }}>
            <div className="ws-eyebrow" style={{ marginBottom: 4 }}>节点类型分布</div>
            {loading ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {[80, 65, 45, 35, 25].map((w, i) => <div key={i} className="ws-skeleton" style={{ height: 10, width: `${w}%` }} />)}
              </div>
            ) : nodeTypeEntries.length === 0 ? (
              <div className="ws-body" style={{ fontSize: 12 }}>暂无数据 — 请先加载图谱。</div>
            ) : (
              nodeTypeEntries.slice(0, 8).map(([type, count], i) => (
                <TypeBar key={type} label={type} count={count} total={totalNodes || 1} color={NODE_COLORS[i % NODE_COLORS.length]} />
              ))
            )}
          </div>

          <div className="ws-card" style={{ flexShrink: 0, padding: "16px 18px", gap: 8, display: "flex", flexDirection: "column" }}>
            <div className="ws-eyebrow" style={{ marginBottom: 4 }}>边类型分布</div>
            {loading ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {[70, 55, 48, 30, 20].map((w, i) => <div key={i} className="ws-skeleton" style={{ height: 10, width: `${w}%` }} />)}
              </div>
            ) : edgeTypeEntries.length === 0 ? (
              <div className="ws-body" style={{ fontSize: 12 }}>边类型分布需要 stats 接口返回 edge_types。</div>
            ) : (
              edgeTypeEntries.slice(0, 8).map(([type, count], i) => (
                <TypeBar key={type} label={type} count={count} total={totalEdges || 1} color={EDGE_COLORS[i % EDGE_COLORS.length]} />
              ))
            )}
          </div>
        </div>

        {/* Top connected nodes */}
        {topNodes.length > 0 && (
          <div className="ws-card" style={{ flexShrink: 0, padding: "16px 18px" }}>
            <div className="ws-eyebrow" style={{ marginBottom: 12 }}>连接最多的节点（按度数）</div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))", gap: 8 }}>
              {topNodes.map(({ node, neighborCount }, rank) => (
                <div key={node.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "9px 12px", borderRadius: "var(--ws-radius-sm)", background: "rgba(0,0,0,0.04)", border: "1px solid var(--ws-border)" }}>
                  <div style={{ color: "var(--ws-text-dim)", fontSize: 11, fontWeight: 700, minWidth: 22 }}>#{rank + 1}</div>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ color: "var(--ws-text)", fontSize: 12, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{node.content || node.id}</div>
                    <div className="ws-eyebrow" style={{ marginTop: 2, fontSize: 9 }}>{node.type}</div>
                  </div>
                  <span className="ws-pill ws-pill--accent" style={{ fontSize: 10 }}>{neighborCount}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
