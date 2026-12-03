import { useEffect, useRef, useState } from "react";
import {
  forceSimulation, forceLink, forceManyBody, forceCenter, forceCollide,
  type Simulation, type SimulationNodeDatum,
} from "d3-force";
import { select } from "d3-selection";
import { drag } from "d3-drag";
import { zoom, zoomIdentity, type ZoomBehavior } from "d3-zoom";
import "d3-transition";

/**
 * 类型层图谱画布 —— demo(semantica_admin_ux)drawGraph/applyHighlight/fitView
 * 的逐行 d3 移植。数据由父组件转换为本组件的 GraphTerm 形态;
 * 渲染层为 d3 全权的 SVG 子树,React 只持有容器(勿在 React 中管理其子节点)。
 */

export interface GraphTerm {
  name: string;       // localName(URI 末段),demo terms 的 key
  kind: string;       // 元层种类代号:class / rel / rule / action / evidence / playbook
  label: string;      // 中文名
  comment?: string;
  domain?: string;    // rel:起点类 localName
  range?: string;     // rel:终点类 localName
}

/** demo CLS_COLOR 原表(类词条逐个着色;与 lot_agent MES 类名吻合) */
export const CLS_COLOR: Record<string, string> = {
  Lot: "#6aa5fc", Flow: "#5b6fab", Operation: "#89ddff", Equipment: "#b78cff",
  QTimeRule: "#ffb454", HoldEvent: "#ff6f91", TrackRecord: "#63d5b0", PatrolEvent: "#e8a87c",
};

/** demo termColor:class 查表,其余用种类色 */
export function graphTermColor(name: string, kind: string, kindColor: string): string {
  return kind === "class" ? (CLS_COLOR[name] || "#8ec5ff") : (kindColor || "#8ea7d9");
}

const clsShort = (l: string) => (l.includes("(") ? l.slice(0, l.indexOf("(")) : l || "");
const trunc14 = (s: string) => (String(s ?? "").length > 14 ? String(s).slice(0, 14) + "…" : String(s ?? ""));

/** demo RADII + kind 色表(种类色由父组件按 kinds 提供) */
const RADII: Record<string, number> = { class: 22, rule: 18, action: 16, rel: 12 };

const CSS_TEXT = `
.tgd-graph { width: 100%; height: 100%; display: block; }
.tgd-graph .nodeText { font-size: 11px; fill: #11294e; pointer-events: none; font-weight: 600; }
.tgd-graph .nodeSub { font-size: 9px; fill: #6780a5; pointer-events: none; }
.tgd-graph .edgeLabel { font-size: 9.5px; fill: #8296b8; pointer-events: none; }
`;

interface SimNode extends SimulationNodeDatum {
  id: string;
  kind: string;
  r: number;
  label: string;
  color: string;
}
interface SimLink {
  source: SimNode | string;
  target: SimNode | string;
  rel: string;
}

export function TermsGraphD3({
  terms, kindColorOf, selectedId, onSelect, onBlankClick,
}: {
  terms: GraphTerm[];
  /** kind 代号 → 种类色(rel 等非 class 词条用) */
  kindColorOf: (kind: string) => string;
  selectedId: string | null;
  onSelect: (name: string) => void;
  onBlankClick: () => void;
}) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const simRef = useRef<Simulation<SimNode, SimLink> | null>(null);
  const zoomRef = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const selectedRef = useRef<string | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;
  const onBlankRef = useRef(onBlankClick);
  onBlankRef.current = onBlankClick;
  const nodesRef = useRef<SimNode[]>([]);

  // demo applyHighlight:hot=选中词条;触及链路变蓝,其余淡化
  const applyHighlight = (): void => {
    const svg = svgRef.current;
    if (!svg) return;
    const svgSel = select(svg);
    const hot = selectedRef.current;
    svgSel.selectAll<SVGLineElement, SimLink>("line")
      .attr("stroke", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        if (hot && (s === hot || t === hot)) return "#0672ff";
        return d.rel === "触发" ? "#63d5b0" : "#a9bcd9";
      })
      .attr("stroke-width", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        if (hot && (s === hot || t === hot)) return 2.6;
        return d.rel === "触发" ? 2.2 : 1.5;
      })
      .attr("opacity", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        return !hot || s === hot || t === hot ? 0.9 : 0.13;
      })
      .attr("marker-end", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        return hot && (s === hot || t === hot) ? "url(#tgd-arrHot)" : "url(#tgd-arr)";
      });
    svgSel.selectAll<SVGTextElement, SimLink>("text.edgeLabel")
      .attr("opacity", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        return hot && (s === hot || t === hot) ? 1 : 0;
      });
    svgSel.selectAll<SVGCircleElement, SimNode>("circle.halo")
      .attr("opacity", (d) => (hot && d.id === hot ? 1 : 0));
    svgSel.selectAll<SVGGElement, SimNode>("g.node")
      .style("opacity", (d) => (!hot ? 1 : d.id === hot ? 1 : 0.16));
  };

  // demo fitView:布局稳定后自动缩放适配
  const fitView = (): void => {
    const svg = svgRef.current;
    const wrap = wrapRef.current;
    if (!svg || !wrap || !zoomRef.current || !nodesRef.current.length) return;
    const W = wrap.clientWidth; const H = wrap.clientHeight;
    const xs = nodesRef.current.map((n) => n.x ?? 0);
    const ys = nodesRef.current.map((n) => n.y ?? 0);
    const x0 = Math.min(...xs); const x1 = Math.max(...xs);
    const y0 = Math.min(...ys); const y1 = Math.max(...ys);
    const k = Math.max(0.3, Math.min(1.4, Math.min((W - 120) / Math.max(1, x1 - x0), (H - 110) / Math.max(1, y1 - y0))));
    if (!Number.isFinite(k)) return;
    select(svg).transition().duration(650).call(
      zoomRef.current.transform,
      zoomIdentity.translate(W / 2 - (k * (x0 + x1)) / 2, H / 2 - (k * (y0 + y1)) / 2).scale(k) as never,
    );
  };

  // R 修复:窗口尺寸变化后重排 d3 布局(此前无 resize 监听,缩放窗口后画布坐标不重算)
  const [resizeTick, setResizeTick] = useState(0);
  useEffect(() => {
    let timer: number | undefined;
    const onResize = () => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setResizeTick((v) => v + 1), 220);
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    const svgEl = svgRef.current;
    const wrap = wrapRef.current;
    if (!svgEl || !wrap || terms.length === 0) return;
    const W = () => wrap.clientWidth;
    const H = () => wrap.clientHeight;

    if (simRef.current) simRef.current.stop();
    const svg = select(svgEl);
    svg.selectAll("*").remove();

    // ── defs:箭头 marker(demo 原样)──
    const defs = svg.append("defs");
    defs.append("marker").attr("id", "tgd-arr").attr("viewBox", "0 -5 10 10").attr("refX", 15).attr("refY", 0)
      .attr("markerWidth", 6.5).attr("markerHeight", 6.5).attr("orient", "auto")
      .append("path").attr("d", "M0,-4.5L9,0L0,4.5").attr("fill", "#6780a5");
    defs.append("marker").attr("id", "tgd-arrHot").attr("viewBox", "0 -5 10 10").attr("refX", 15).attr("refY", 0)
      .attr("markerWidth", 6.5).attr("markerHeight", 6.5).attr("orient", "auto")
      .append("path").attr("d", "M0,-4.5L9,0L0,4.5").attr("fill", "#0672ff");

    const g = svg.append("g");
    zoomRef.current = zoom<SVGSVGElement, unknown>().scaleExtent([0.25, 2.6])
      .on("zoom", (e) => { g.attr("transform", e.transform); });
    svg.call(zoomRef.current);

    // ── demo termGraph():节点与线段 ──
    const nodes: SimNode[] = terms.map((t) => {
      const kind = t.kind;
      return {
        id: t.name, kind, r: RADII[kind] || 14,
        label: clsShort(t.label) || t.name,
        color: graphTermColor(t.name, kind, kindColorOf(kind)),
      };
    });
    const byName = new Map(nodes.map((n) => [n.id, n]));
    const links: SimLink[] = [];
    for (const t of terms) {
      if (t.kind === "rel" && byName.has(t.domain ?? "") && byName.has(t.range ?? "")) {
        links.push({ source: t.domain!, target: t.name, rel: "domain" });
        links.push({ source: t.name, target: t.range!, rel: "range" });
      }
    }
    nodesRef.current = nodes;

    // ── 边 + 边标签(demo 原样)──
    const edge = g.append("g").selectAll("line").data(links).join("line")
      .attr("stroke", (d) => (d.rel === "触发" ? "#63d5b0" : "#a9bcd9"))
      .attr("stroke-width", (d) => (d.rel === "触发" ? 2.2 : 1.5))
      .attr("opacity", 0.8)
      .attr("marker-end", "url(#tgd-arr)");
    const elabel = g.append("g").selectAll("text").data(links).join("text")
      .attr("class", "edgeLabel").attr("opacity", 0)
      .text((d) => (d.rel === "domain" ? "起点" : d.rel === "range" ? "终点" : d.rel));

    // ── 节点三层:halo / 浅盘+外环 / 中心实点 + 双文本 ──
    const ng = g.append("g").selectAll<SVGGElement, SimNode>("g").data(nodes).join("g")
      .attr("class", "node")
      .style("cursor", "grab")
      .on("click", (e, d) => { e.stopPropagation(); onSelectRef.current(d.id); })
      .on("contextmenu", (e, d) => { e.preventDefault(); e.stopPropagation(); onSelectRef.current(d.id); });
    ng.append("title").text((d) => `${d.label} · ${d.id}`);
    ng.append("circle").attr("class", "halo").attr("r", (d) => d.r + 6).attr("fill", "none")
      .attr("stroke", "#0672ff").attr("stroke-width", 2.5).attr("opacity", 0);
    ng.append("circle").attr("r", (d) => d.r).attr("fill", (d) => d.color).attr("fill-opacity", 0.17)
      .attr("stroke", (d) => d.color).attr("stroke-width", 2);
    ng.append("circle").attr("r", (d) => Math.max(3, d.r * 0.15)).attr("fill", (d) => d.color).attr("opacity", 0.9);
    ng.append("text").attr("class", "nodeText").attr("text-anchor", "middle")
      .attr("dy", (d) => d.r + 14).text((d) => trunc14(d.label));

    // ── d3.drag(demo 同款:fx/fy 固定 + alphaTarget(.25) 全图松弛)──
    ng.call(drag<SVGGElement, SimNode>()
      .on("start", (e, d) => { if (!e.active) simRef.current?.alphaTarget(0.25).restart(); d.fx = d.x; d.fy = d.y; })
      .on("drag", (e, d) => { d.fx = e.x; d.fy = e.y; })
      .on("end", (e, d) => { if (!e.active) simRef.current?.alphaTarget(0); d.fx = null; d.fy = null; }));

    // ── d3.forceSimulation(demo 类型层参数 1:1)──
    const sim = forceSimulation<SimNode, SimLink>(nodes)
      .force("link", forceLink<SimNode, SimLink>(links).id((d) => d.id).distance(105).strength(0.6))
      .force("charge", forceManyBody().strength(-430))
      .force("center", forceCenter(W() / 2, H() / 2))
      .force("collision", forceCollide<SimNode>().radius((d) => d.r + 20));
    simRef.current = sim;
    sim.on("tick", () => {
      edge.attr("x1", (d) => (d.source as SimNode).x ?? 0).attr("y1", (d) => (d.source as SimNode).y ?? 0)
        .attr("x2", (d) => (d.target as SimNode).x ?? 0).attr("y2", (d) => (d.target as SimNode).y ?? 0);
      elabel.attr("x", (d) => ((d.source as SimNode).x ?? 0) / 2 + ((d.target as SimNode).x ?? 0) / 2)
        .attr("y", (d) => ((d.source as SimNode).y ?? 0) / 2 + ((d.target as SimNode).y ?? 0) / 2 - 4);
      ng.attr("transform", (d) => `translate(${d.x || 0},${d.y || 0})`);
      applyHighlight();
    });
    svg.on("click", () => { selectedRef.current = null; applyHighlight(); onBlankRef.current(); });
    const fitT = setTimeout(fitView, 1500);
    applyHighlight();

    return () => {
      clearTimeout(fitT);
      sim.stop();
      svg.on(".zoom", null);
      svg.selectAll("*").remove();
      simRef.current = null;
      zoomRef.current = null;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [terms, kindColorOf, resizeTick]);

  // 外部选中(清单点击)→ selected 同步 + 高亮(demo applyHighlight 调用点)
  useEffect(() => {
    selectedRef.current = selectedId;
    applyHighlight();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, terms]);

  return (
    <div ref={wrapRef} style={{ width: "100%", height: "100%", position: "relative" }}>
      <style>{CSS_TEXT}</style>
      <svg ref={svgRef} className="tgd-graph" />
    </div>
  );
}
