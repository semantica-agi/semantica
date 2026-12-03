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
 * 实例层图谱画布 —— demo instGraph/drawGraph(inst 模式)的 d3 移植:
 * charge -260 / link 95 / r=Lot?20:14 / nodeSub=类型 / 边标签=关系名(聚焦显示)。
 * 数据由父组件转换;React 只持有容器,SVG 子树由 d3 全权管理。
 */

export interface GraphInst {
  id: string;
  type: string;
  content: string;
  retracted?: boolean;
}
export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
}

/** demo CLS_COLOR 同表(实例按类型着色) */
export const INST_COLOR: Record<string, string> = {
  Lot: "#6aa5fc", Flow: "#5b6fab", Operation: "#89ddff", Equipment: "#b78cff",
  QTimeRule: "#ffb454", HoldEvent: "#ff6f91", TrackRecord: "#63d5b0", PatrolEvent: "#e8a87c",
};
export const instColor = (type: string): string => INST_COLOR[type] || "#8ea7d9";

/** demo CL_CN 同款类型中文名(图例「中文名 英文名」) */
export const INST_CN: Record<string, string> = {
  Lot: "批次", Flow: "流程", Operation: "工序", Equipment: "设备",
  QTimeRule: "Q-Time 规则", HoldEvent: "HOLD 事件", TrackRecord: "进出站留痕", PatrolEvent: "巡检事件", QualityResult: "质量结果",
};

const CSS_TEXT = `
.inst-graph { width: 100%; height: 100%; display: block; }
.inst-graph .nodeText { font-size: 11px; fill: #11294e; pointer-events: none; font-weight: 600; }
.inst-graph .nodeSub { font-size: 9px; fill: #6780a5; pointer-events: none; }
.inst-graph .edgeLabel { font-size: 9.5px; fill: #8296b8; pointer-events: none; }
`;

interface SimNode extends SimulationNodeDatum {
  id: string;
  r: number;
  label: string;
  sub: string;
  color: string;
}
interface SimLink {
  source: SimNode | string;
  target: SimNode | string;
  rel: string;
}

export function InstGraphD3({
  instances, edges, hiddenTypes, selectedId, selectedEdgeId,
  onSelect, onSelectEdge, onBlankClick,
}: {
  instances: GraphInst[];
  edges: GraphEdge[];
  hiddenTypes: Set<string>;
  selectedId: string | null;
  selectedEdgeId: string | null;
  onSelect: (id: string) => void;
  onSelectEdge: (edgeId: string) => void;
  onBlankClick: () => void;
}) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const simRef = useRef<Simulation<SimNode, SimLink> | null>(null);
  const zoomRef = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const refs = useRef({ selectedId, selectedEdgeId, hiddenTypes, edges, onSelect, onSelectEdge, onBlankClick });
  refs.current = { selectedId, selectedEdgeId, hiddenTypes, edges, onSelect, onSelectEdge, onBlankClick };
  const nodesRef = useRef<SimNode[]>([]);

  const applyHighlight = (): void => {
    const svg = svgRef.current;
    if (!svg) return;
    const { selectedId: hot, selectedEdgeId: hotEdge, hiddenTypes: off } = refs.current;
    const svgSel = select(svg);
    svgSel.selectAll<SVGLineElement, SimLink>("line")
      .attr("stroke", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        if (hotEdge) return keyOf(d) === hotEdge ? "#0672ff" : "#d9e2f2";
        if (hot && (s === hot || t === hot)) return "#0672ff";
        return "#a9bcd9";
      })
      .attr("stroke-width", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        if (hotEdge) return keyOf(d) === hotEdge ? 2.6 : 1.2;
        if (hot && (s === hot || t === hot)) return 2.6;
        return 1.5;
      })
      .attr("opacity", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        if (hotEdge) return keyOf(d) === hotEdge ? 0.95 : 0.25;
        return !hot || s === hot || t === hot ? 0.9 : 0.13;
      })
      .attr("marker-end", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        return (hotEdge && keyOf(d) === hotEdge) || (hot && (s === hot || t === hot)) ? "url(#igd-arrHot)" : "url(#igd-arr)";
      });
    svgSel.selectAll<SVGTextElement, SimLink>("text.edgeLabel")
      .attr("opacity", (d) => {
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        if (hotEdge) return keyOf(d) === hotEdge ? 1 : 0;
        return hot && (s === hot || t === hot) ? 1 : 0;
      });
    svgSel.selectAll<SVGCircleElement, SimNode>("circle.halo")
      .attr("opacity", (d) => (!hotEdge && hot && d.id === hot ? 1 : 0));
    svgSel.selectAll<SVGGElement, SimNode>("g.node")
      .style("opacity", (d) => {
        if (off.has(d.sub)) return 0.1;
        if (!hot && !hotEdge) return 1;
        if (hotEdge) return gTouches(d.id, hotEdge) ? 1 : 0.16;
        const neighbors = new Set<string>();
        svgSel.selectAll<SVGLineElement, SimLink>("line").each((ld) => {
          const s = typeof ld.source === "string" ? ld.source : ld.source.id;
          const t = typeof ld.target === "string" ? ld.target : ld.target.id;
          if (s === hot) neighbors.add(t);
          if (t === hot) neighbors.add(s);
        });
        return d.id === hot || neighbors.has(d.id) ? 1 : 0.16;
      });
  };

  const keyOf = (d: SimLink): string => {
    const s = typeof d.source === "string" ? d.source : d.source.id;
    const t = typeof d.target === "string" ? d.target : d.target.id;
    return refs.current.edges.find((e) => e.source === s && e.target === t && e.type === d.rel)?.id ?? `${s}->${t}`;
  };
  const gTouches = (id: string, edgeId: string): boolean => {
    const e = refs.current.edges.find((x) => x.id === edgeId);
    return !!e && (e.source === id || e.target === id);
  };

  const fitView = (): void => {
    const svg = svgRef.current;
    const wrap = wrapRef.current;
    if (!svg || !wrap || !zoomRef.current || !nodesRef.current.length) return;
    const W = wrap.clientWidth; const H = wrap.clientHeight;
    if (W <= 0 || H <= 0) return; // 容器未布局完成时不做视口变换(否则 zoom 被平移出屏,首次进入挤在角落)
    const xs = nodesRef.current.map((n) => n.x ?? 0);
    const ys = nodesRef.current.map((n) => n.y ?? 0);
    const x0 = Math.min(...xs); const x1 = Math.max(...xs);
    const y0 = Math.min(...ys); const y1 = Math.max(...ys);
    const k = Math.max(0.3, Math.min(1.9, Math.min((W - 120) / Math.max(1, x1 - x0), (H - 110) / Math.max(1, y1 - y0))));
    if (!Number.isFinite(k)) return;
    select(svg).transition().duration(650).call(
      zoomRef.current.transform,
      zoomIdentity.translate(W / 2 - (k * (x0 + x1)) / 2, H / 2 - (k * (y0 + y1)) / 2).scale(k) as never,
    );
  };

  // 修复:窗口尺寸变化后重排 d3 布局(此前无 resize 监听,缩放窗口后画布坐标不重算)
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
    const wrap = wrapRef.current;
    const svgEl = svgRef.current;
    if (!svgEl || !wrap) return;
    const W = () => wrap.clientWidth;
    const H = () => wrap.clientHeight;
    if (simRef.current) simRef.current.stop();
    const svg = select(svgEl);
    svg.selectAll("*").remove();

    const defs = svg.append("defs");
    defs.append("marker").attr("id", "igd-arr").attr("viewBox", "0 -5 10 10").attr("refX", 15).attr("refY", 0)
      .attr("markerWidth", 6.5).attr("markerHeight", 6.5).attr("orient", "auto")
      .append("path").attr("d", "M0,-4.5L9,0L0,4.5").attr("fill", "#6780a5");
    defs.append("marker").attr("id", "igd-arrHot").attr("viewBox", "0 -5 10 10").attr("refX", 15).attr("refY", 0)
      .attr("markerWidth", 6.5).attr("markerHeight", 6.5).attr("orient", "auto")
      .append("path").attr("d", "M0,-4.5L9,0L0,4.5").attr("fill", "#0672ff");

    const g = svg.append("g");
    zoomRef.current = zoom<SVGSVGElement, unknown>().scaleExtent([0.25, 2.6])
      .on("zoom", (e) => { g.attr("transform", e.transform); });
    svg.call(zoomRef.current);

    // demo instGraph:节点(Lot r20 其他14)+ 直连边
    // 显式初始化坐标(d3 v7 惰性初始化在 stop 后手动 tick 时不会执行 → 必须自带)
    const CW0 = Math.max(W(), 800); const CH0 = Math.max(H(), 560);
    const nodes: SimNode[] = instances
      .filter((i) => !refs.current.hiddenTypes.has(i.type))
      .map((i, idx) => {
        const ang = idx * 2.399963; const rr = 10 * Math.sqrt(0.5 + idx);
        return {
          id: i.id, kind: "inst", r: i.type === "Lot" ? 20 : 14,
          label: i.content || i.id, sub: i.type, color: instColor(i.type),
          x: CW0 / 2 + rr * Math.cos(ang), y: CH0 / 2 + rr * Math.sin(ang),
        };
      });
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const links: SimLink[] = edges
      .filter((e) => byId.has(e.source) && byId.has(e.target))
      .map((e) => ({ source: e.source, target: e.target, rel: e.type }));
    nodesRef.current = nodes;

    const edge = g.append("g").selectAll("line").data(links).join("line")
      .attr("stroke", "#a9bcd9").attr("stroke-width", 1.5).attr("opacity", 0.8)
      .attr("marker-end", "url(#igd-arr)")
      .on("click", (e, d) => {
        e.stopPropagation();
        const s = typeof d.source === "string" ? d.source : d.source.id;
        const t = typeof d.target === "string" ? d.target : d.target.id;
        const hit = refs.current.edges.find((x) => x.source === s && x.target === t && x.type === d.rel);
        if (hit) refs.current.onSelectEdge(hit.id);
      });
    const elabel = g.append("g").selectAll("text").data(links).join("text")
      .attr("class", "edgeLabel").attr("opacity", 0)
      .text((d) => d.rel);
    const ng = g.append("g").selectAll<SVGGElement, SimNode>("g").data(nodes).join("g")
      .attr("class", "node")
      .style("cursor", "grab")
      .on("click", (e, d) => { e.stopPropagation(); refs.current.onSelect(d.id); })
      .on("contextmenu", (e, d) => { e.preventDefault(); e.stopPropagation(); refs.current.onSelect(d.id); });
    ng.append("title").text((d) => `${d.label} · ${d.id}`);
    ng.append("circle").attr("class", "halo").attr("r", (d) => d.r + 6).attr("fill", "none")
      .attr("stroke", "#0672ff").attr("stroke-width", 2.5).attr("opacity", 0);
    ng.append("circle").attr("r", (d) => d.r).attr("fill", (d) => d.color).attr("fill-opacity", 0.17)
      .attr("stroke", (d) => d.color).attr("stroke-width", 2);
    ng.append("circle").attr("r", (d) => Math.max(3, d.r * 0.15)).attr("fill", (d) => d.color).attr("opacity", 0.9);
    ng.append("text").attr("class", "nodeText").attr("text-anchor", "middle")
      .attr("dy", (d) => d.r + 14).text((d) => (String(d.label ?? "").length > 14 ? String(d.label).slice(0, 14) + "…" : String(d.label ?? "")));
    ng.append("text").attr("class", "nodeSub").attr("text-anchor", "middle")
      .attr("dy", (d) => d.r + 27).text((d) => d.sub);
    ng.call(drag<SVGGElement, SimNode>()
      .on("start", (e, d) => { if (!e.active) simRef.current?.alphaTarget(0.25).restart(); d.fx = d.x; d.fy = d.y; })
      .on("drag", (e, d) => { d.fx = e.x; d.fy = e.y; })
      .on("end", (e, d) => { if (!e.active) simRef.current?.alphaTarget(0); d.fx = null; d.fy = null; }));

    const sim = forceSimulation<SimNode, SimLink>(nodes)
      .force("link", forceLink<SimNode, SimLink>(links).id((d) => d.id).distance(180).strength(0.4))
      .force("charge", forceManyBody().strength(-750))
      .force("center", forceCenter(W() / 2, H() / 2))
      .force("collision", forceCollide<SimNode>().radius((d) => d.r + 44));
    simRef.current = sim;
    // 初始布局:同步收敛 300 tick(explicit init 坐标已就绪)+ 安全区重映射
    sim.stop();
    for (let i = 0; i < 300; i += 1) sim.tick();
    {
      let mnX = Infinity, mnY = Infinity, mxX = -Infinity, mxY = -Infinity;
      for (const nd of nodes) {
        if ((nd.x ?? 0) < mnX) mnX = nd.x ?? 0;
        if ((nd.x ?? 0) > mxX) mxX = nd.x ?? 0;
        if ((nd.y ?? 0) < mnY) mnY = nd.y ?? 0;
        if ((nd.y ?? 0) > mxY) mxY = nd.y ?? 0;
      }
      const spX = Math.max(mxX - mnX, 1e-6); const spY = Math.max(mxY - mnY, 1e-6);
      const RW = Math.max(W(), 800); const RH = Math.max(H(), 560);
      const padX = RW * 0.04; const padY = RH * 0.05;
      for (const nd of nodes) {
        nd.x = padX + (((nd.x ?? 0) - mnX) / spX) * (RW - 2 * padX);
        nd.y = padY + (((nd.y ?? 0) - mnY) / spY) * (RH - 2 * padY);
      }
    }
    const renderFrame = (): void => {
      edge.attr("x1", (d) => (d.source as SimNode).x ?? 0).attr("y1", (d) => (d.source as SimNode).y ?? 0)
        .attr("x2", (d) => (d.target as SimNode).x ?? 0).attr("y2", (d) => (d.target as SimNode).y ?? 0);
      elabel.attr("x", (d) => ((d.source as SimNode).x ?? 0) / 2 + ((d.target as SimNode).x ?? 0) / 2)
        .attr("y", (d) => ((d.source as SimNode).y ?? 0) / 2 + ((d.target as SimNode).y ?? 0) / 2 - 4);
      ng.attr("transform", (d) => `translate(${d.x || 0},${d.y || 0})`);
      applyHighlight();
    };
    sim.on("tick", renderFrame);
    try { renderFrame(); } catch (err) { console.error("[InstGraphD3] first frame failed:", err, (err as Error)?.stack); } // 静态布局首帧
    svg.on("click", () => { refs.current.onBlankClick(); applyHighlight(); });
    const fitT = setTimeout(fitView, 1500); // demo 同款:布局稳定后自动适配
    const fitT2 = setTimeout(fitView, 4000); // 布局完全收敛后的二次适配
    // 挂载时序竞态兜底:容器尺寸从无效变为有效时自动适配一次(tab 首切/父级布局延迟)
    const sizeRo = new ResizeObserver(() => {
      if (wrap.clientWidth > 50 && wrap.clientHeight > 50) fitView();
    });
    sizeRo.observe(wrap);
    applyHighlight();

    return () => {
      sizeRo.disconnect();
      clearTimeout(fitT); clearTimeout(fitT2);
      sim.stop();
      svg.on(".zoom", null);
      svg.selectAll("*").remove();
      simRef.current = null;
      zoomRef.current = null;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [instances, edges, hiddenTypes, resizeTick]);

  // 选中变化 → 高亮;选中实例 → 镜头聚焦(demo focusCamera 语义)
  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    applyHighlight();
    const hot = selectedId;
    const wrap = wrapRef.current;
    if (hot && svgRef.current && wrap) {
      const g = (svgRef.current as SVGSVGElement & { __graphBounds?: unknown }) && svg;
      void g;
      const sim = simRef.current;
      void sim;
      const nodes = nodesRef.current;
      const tgt = nodes.find((n) => n.id === hot);
      const neigh = new Set<string>([hot]);
      for (const e of refs.current.edges) {
        if (e.source === hot) neigh.add(e.target);
        if (e.target === hot) neigh.add(e.source);
      }
      const xs: number[] = []; const ys: number[] = [];
      for (const n of nodes) {
        if (!neigh.has(n.id)) continue;
        xs.push(n.x ?? 0); ys.push(n.y ?? 0);
      }
      if (xs.length) {
        const x0 = Math.min(...xs); const x1 = Math.max(...xs);
        const y0 = Math.min(...ys); const y1 = Math.max(...ys);
        const W = wrap.clientWidth; const H = wrap.clientHeight;
        const k = Math.max(0.3, Math.min(0.8, Math.min((W - 170) / Math.max(1, x1 - x0), (H - 190) / Math.max(1, y1 - y0))));
        select(svg).transition().duration(500).call(
          zoomRef.current!.transform,
          zoomIdentity.translate(W / 2 - (k * (x0 + x1)) / 2, H / 2 - (k * (y0 + y1)) / 2).scale(k) as never,
        );
      }
      void tgt;
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, selectedEdgeId, instances, edges]);

  return (
    <div ref={wrapRef} style={{ width: "100%", height: "100%", position: "relative" }}>
      <style>{CSS_TEXT}</style>
      <svg ref={svgRef} className="inst-graph" />
    </div>
  );
}
