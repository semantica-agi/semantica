export type GraphZoomTier = "overview" | "structure" | "inspection";
export type GraphNodeVisualState = "default" | "hovered" | "selected" | "neighbor" | "path" | "inactive" | "muted";
export type GraphEdgeVisualState = "default" | "backbone" | "hovered" | "selected" | "neighbor" | "path" | "inactive" | "muted";
export type GraphNodeShapeVariant = "default" | "temporal" | "inferred" | "provenance" | "selected";
export type GraphEntityShapeVariant = "entity" | "biomolecule" | "condition" | "compound" | "process" | "community";
export type GraphEdgeVariant = "line" | "directional" | "bidirectionalCurve" | "parallelCurve" | "pathSignal";
export type GraphArrowVisibilityPolicy = "hidden" | "contextual" | "always";
export type GraphLabelVisibilityPolicy = "none" | "priority" | "local" | "always";
export type GraphBadgeKind = "inferred" | "temporal" | "provenance";

type GraphNodeColorMode = "base" | "selected" | "hovered" | "path" | "muted";
type GraphEdgeColorMode = "overview" | "backbone" | "structure" | "inspection" | "hover" | "path" | "focus" | "muted";
const IS_DEV = Boolean((import.meta as { env?: { DEV?: boolean } }).env?.DEV);

export interface GraphTheme {
  palette: {
    semantic: string[];
    overview: {
      nodeBase: string;
      nodeCore: string;
      nodeMuted: string;
      nodeBorder: string;
      nodeTintMix: number;
      nodeCoreMix: number;
      nodeShellAlpha: number;
      nodeCoreAlpha: number;
      edgeBackbone: string;
      edgeStructure: string;
      edgeInspection: string;
    };
    accent: {
      selected: string;
      hovered: string;
      path: string;
      temporal: string;
      provenance: string;
      inferred: string;
    };
    muted: {
      fallback: string;
      nodeAlpha: number;
      edgeOverview: string;
      edgeStructure: string;
      edgeInspection: string;
      edgeFocus: string;
    };
    background: {
      canvas: string;
      shell: string;
      shellBorder: string;
      shellGlow: string;
      grid: string;
      vignette: string;
      nodeBorder: string;
    };
  };
  ui: {
    text: {
      strong: string;
      body: string;
      muted: string;
      subtle: string;
      inverse: string;
    };
    surface: {
      app: string;
      stage: string;
      card: string;
      cardSubtle: string;
      cardStrong: string;
      panel: string;
      panelBorder: string;
      divider: string;
      shadow: string;
    };
    scene: {
      background: string;
      radialGlow: string;
      grid: string;
      gridStrong: string;
      vignette: string;
    };
    control: {
      defaultBg: string;
      defaultBorder: string;
      defaultText: string;
      hoverBg: string;
      activeBg: string;
      activeBorder: string;
      activeText: string;
      primaryBg: string;
      primaryBorder: string;
      primaryText: string;
      disabledText: string;
      inputBg: string;
      inputBorder: string;
      focusRing: string;
      dangerText: string;
    };
    timeline: {
      background: string;
      border: string;
      gridMinor: string;
      gridMajor: string;
      text: string;
      textStrong: string;
      playhead: string;
      playheadSoft: string;
    };
  };
  zoomTiers: Record<GraphZoomTier, {
    maxRatio: number;
    nodeScale: number;
    labelThreshold: number;
    labelBudget: number;
    edgePriorityThreshold: number;
    arrowPriorityThreshold: number;
    edgeSizeScale: number;
    showBadges: boolean;
    showCurves: boolean;
    showContextualArrows: boolean;
  }>;
  labels: {
    forceVisibleStates: readonly GraphNodeVisualState[];
    policies: Record<GraphLabelVisibilityPolicy, {
      minZoomTier: GraphZoomTier;
    }>;
    chip: {
      fontFamily: string;
      fontWeight: number;
      fontSize: number;
      maxFontSize: number;
      sizeScale: number;
      paddingX: number;
      paddingY: number;
      radius: number;
      offsetX: number;
      offsetY: number;
      background: string;
      borderColor: string;
      borderAlpha: number;
      textColor: string;
      shadowColor: string;
      shadowAlpha: number;
      shadowBlur: number;
    };
    hoverCard: {
      fontFamily: string;
      titleWeight: number;
      titleSize: number;
      metaWeight: number;
      metaSize: number;
      paddingX: number;
      paddingY: number;
      radius: number;
      offsetX: number;
      offsetY: number;
      metaGap: number;
      background: string;
      borderColor: string;
      borderAlpha: number;
      textColor: string;
      metaColor: string;
      shadowColor: string;
      shadowAlpha: number;
      shadowBlur: number;
    };
  };
  nodes: {
    backgroundScale: number;
    mutedAlpha: number;
    strokeHierarchy: Record<GraphZoomTier, {
      base: number;
      emphasis: number;
      muted: number;
    }>;
    states: Record<GraphNodeVisualState, {
      color: GraphNodeColorMode;
      sizeMultiplier: number;
      minSize: number;
      forceLabel: boolean;
      zIndex: number;
      borderBoost: number;
    }>;
    variants: Record<GraphNodeShapeVariant, {
      sizeMultiplier: number;
      borderBoost: number;
      haloBoost: number;
      badgeKind?: GraphBadgeKind;
      badgeVisibleFrom: GraphZoomTier;
    }>;
    entityShapes: Record<GraphEntityShapeVariant, {
      label: string;
      shapeKind: number;
      aspectRatio: number;
      fillAlpha: number;
      shellAlpha: number;
      coreScale: number;
      borderBoost: number;
      minSize: number;
    }>;
    selectedRing: {
      color: string;
      width: number;
      nativeSize: number;
      glowAlpha: number;
      visibleFrom: GraphZoomTier;
    };
    badges: Record<GraphBadgeKind, {
      color: string;
      label: string;
    }>;
    badge: {
      radius: number;
      offset: number;
      fontSize: number;
      textColor: string;
      background: string;
      stroke: string;
      glowAlpha: number;
    };
  };
  edges: {
    states: Record<GraphEdgeVisualState, {
      color: GraphEdgeColorMode;
      sizeMultiplier: number;
      minSize: number;
      zIndex: number;
      forceArrow: boolean;
      hide: boolean;
    }>;
    variants: Record<GraphEdgeVariant, {
      baseType: "line" | "arrow";
      arrowPolicy: GraphArrowVisibilityPolicy;
      curveStrength: number;
      sizeMultiplier: number;
      glowAlpha: number;
    }>;
    visibility: Record<"full" | "grouped" | "focused", Record<GraphZoomTier, {
      defaultPriorityThreshold: number;
      backgroundSampleRate: number;
      defaultAlpha: number;
      mutedAlpha: number;
      inactiveAlpha: number;
      neighborAlpha: number;
      sizeMultiplier: number;
      hideMuted: boolean;
    }>>;
    contextCaps: Record<"full" | "grouped" | "focused", Record<GraphZoomTier, number>>;
    fullGraphStructure: {
      ambientBackboneAlpha: number;
      backboneAlpha: number;
      bridgeAlpha: number;
      bridgeCurvePriorityThreshold: number;
      bridgeCurveStrength: number;
      backboneMaxSize: number;
      bridgeMaxSize: number;
      structureEdgeAlpha: number;
      inspectionEdgeAlpha: number;
    };
    fullGraphStructureLayer: {
      mode: "off" | "auto" | "always";
      minimumLiteralEdges: number;
      minimumCurves: number;
      maxCurves: number;
      bridgeAlpha: number;
      backboneAlpha: number;
      bridgeLineWidth: number;
      backboneLineWidth: number;
      curveStrength: number;
    };
  };
  interaction: {
    localContextAlpha: number;
    hoverContextAlpha: number;
    selectedEdgeAlpha: number;
    pathEdgeAlpha: number;
    localContextMaxSize: number;
    selectedEdgeMaxSize: number;
    pathEdgeMaxSize: number;
    pathOverlayAlpha: number;
  };
  overlays: {
    hoverGlowAlpha: number;
    pathGlowAlpha: number;
    glowRadiusMultiplier: number;
    minGlowRadius: number;
    pulseRadius: number;
    curveLineWidth: number;
    curveGlowWidth: number;
    badgeGlowRadius: number;
  };
  focus: {
    maxNeighbors: number;
    ringCapacity: number;
    ringGap: number;
    primaryLabels: number;
  };
  motion: {
    cameraMs: number;
  };
  grouped: {
    initialLayout: {
      innerRadius: number;
      ringSpacing: number;
      minNodeSpacing: number;
      nodePadding: number;
      overlapIterations: number;
      primaryLabelCount: number;
    };
    style: {
      nodeSizeScale: number;
      nodeBorderBoost: number;
      fillAlpha: number;
      shellAlpha: number;
      edgeSizeScale: number;
      edgeAlpha: number;
      glowAlpha: number;
      edgeVisibilityRatio: number;
      topIncidentEdges: number;
    };
    layout: {
      iterations: number;
      gravity: number;
      scalingRatio: number;
      edgeWeightInfluence: number;
      slowDown: number;
      settleMs: number;
    };
  };
  effects: {
    pathPulse: {
      minZoomTier: GraphZoomTier;
      maxSegments: number;
      speed: number;
      radius: number;
      glowAlpha: number;
    };
    pathFlow: {
      minZoomTier: GraphZoomTier;
      maxSegments: number;
      speed: number;
      spacing: number;
      opacity: number;
      radius: number;
    };
    lens: {
      minZoomTier: GraphZoomTier;
      radius: number;
      feather: number;
      glowAlpha: number;
      edgeAlpha: number;
      edgeLineWidth: number;
    };
    temporalEmphasis: {
      minZoomTier: GraphZoomTier;
      maxHighlights: number;
      radiusMultiplier: number;
      glowAlpha: number;
    };
    semanticRegions: {
      minZoomTier: GraphZoomTier;
      maxRegions: number;
      minVisibleSamples: number;
      fogResolutionScale: number;
      splatRadius: number;
      blurPasses: number;
      densityThreshold: number;
      contourThreshold: number;
      minMaskPixels: number;
      minOccupancyRatio: number;
      dominantMassRatio: number;
      outerContourMinMaskPixels: number;
      fogAlpha: number;
      innerContourAlpha: number;
      outerContourAlpha: number;
    };
    contours: {
      minZoomTier: GraphZoomTier;
      maxContours: number;
      baseRadius: number;
      glowAlpha: number;
    };
    legend: {
      maxGroups: number;
    };
    diagnostics: {
      enabledInDev: boolean;
    };
  };
}

export const GRAPH_THEME: GraphTheme = {
  palette: {
    semantic: [
      "#3E79F2",
      "#149287",
      "#2F9F61",
      "#555FD6",
      "#8A56D8",
      "#B65473",
      "#A0771D",
    ],
    overview: {
      nodeBase: "#ffffff",
      nodeCore: "#33475c",
      nodeMuted: "#f0f2f5",
      nodeBorder: "#5f6b7a",
      nodeTintMix: 0.1,
      nodeCoreMix: 0.72,
      nodeShellAlpha: 0.97,
      nodeCoreAlpha: 1,
      edgeBackbone: "rgba(0, 0, 0, 0.55)",
      edgeStructure: "rgba(0, 0, 0, 0.40)",
      edgeInspection: "rgba(0, 0, 0, 0.50)",
    },
    accent: {
      selected: "#B7791F",
      hovered: "#0e8aa8",
      path: "#a65e2e",
      temporal: "#0e8fb8",
      provenance: "#7c4dc4",
      inferred: "#b05a2a",
    },
    muted: {
      fallback: "rgba(96, 112, 136, 0.18)",
      nodeAlpha: 0.12,
      edgeOverview: "rgba(0, 0, 0, 0.15)",
      edgeStructure: "rgba(0, 0, 0, 0.30)",
      edgeInspection: "rgba(0, 0, 0, 0.35)",
      edgeFocus: "rgba(0, 0, 0, 0.55)",
    },
    background: {
      canvas: "#f8f9fb",
      shell: "rgba(255, 255, 255, 0.92)",
      shellBorder: "#e8e8e8",
      shellGlow: "rgba(0, 0, 0, 0.10)",
      grid: "rgba(0, 0, 0, 0.04)",
      vignette: "rgba(0, 0, 0, 0)",
      nodeBorder: "#ffffff",
    },
  },
  ui: {
    text: {
      strong: "rgba(0, 0, 0, 0.9)",
      body: "rgba(0, 0, 0, 0.7)",
      muted: "rgba(0, 0, 0, 0.55)",
      subtle: "rgba(0, 0, 0, 0.4)",
      inverse: "#1f2328",
    },
    surface: {
      app: "#eeeeee",
      stage: "#f5f6f8",
      card: "#ffffff",
      cardSubtle: "linear-gradient(180deg, #ffffff, #fafafa)",
      cardStrong: "#ffffff",
      panel: "#ffffff",
      panelBorder: "#e8e8e8",
      divider: "#eeeeee",
      shadow: "0 1px 3px rgba(0, 0, 0, 0.08), 0 8px 24px rgba(0, 0, 0, 0.06)",
    },
    scene: {
      background: "linear-gradient(180deg, #f7f8fa 0%, #f1f2f5 100%)",
      radialGlow: "radial-gradient(circle at 50% 18%, rgba(0, 82, 217, 0.04), transparent 30%), radial-gradient(circle at 78% 0%, rgba(227, 115, 24, 0.03), transparent 26%)",
      grid: "rgba(0, 0, 0, 0.03)",
      gridStrong: "rgba(0, 0, 0, 0.06)",
      vignette: "radial-gradient(ellipse at center, transparent 60%, rgba(0, 0, 0, 0.04) 100%)",
    },
    control: {
      defaultBg: "rgba(0, 0, 0, 0.026)",
      defaultBorder: "#e0e0e0",
      defaultText: "rgba(0, 0, 0, 0.8)",
      hoverBg: "rgba(0, 0, 0, 0.045)",
      activeBg: "linear-gradient(180deg, rgba(0, 82, 217, 0.10), rgba(0, 82, 217, 0.05))",
      activeBorder: "rgba(0, 82, 217, 0.40)",
      activeText: "#0052d9",
      primaryBg: "linear-gradient(180deg, #366ef4, #0052d9)",
      primaryBorder: "rgba(0, 82, 217, 0.5)",
      primaryText: "#ffffff",
      disabledText: "rgba(0, 0, 0, 0.26)",
      inputBg: "#ffffff",
      inputBorder: "#ddd",
      focusRing: "rgba(0, 82, 217, 0.14)",
      dangerText: "#d54941",
    },
    timeline: {
      background: "#ffffff",
      border: "#e8e8e8",
      gridMinor: "rgba(0, 0, 0, 0.05)",
      gridMajor: "rgba(0, 0, 0, 0.10)",
      text: "rgba(0, 0, 0, 0.45)",
      textStrong: "rgba(0, 0, 0, 0.65)",
      playhead: "#0052d9",
      playheadSoft: "rgba(0, 82, 217, 0.10)",
    },
  },
  zoomTiers: {
    overview: {
      maxRatio: Number.POSITIVE_INFINITY,
      nodeScale: 0.72,
      labelThreshold: 0.998,
      labelBudget: 2,
      edgePriorityThreshold: 0.72,
      arrowPriorityThreshold: Number.POSITIVE_INFINITY,
      edgeSizeScale: 0.62,
      showBadges: false,
      showCurves: true,
      showContextualArrows: false,
    },
    structure: {
      maxRatio: 1.2,
      nodeScale: 0.94,
      labelThreshold: 0.95,
      labelBudget: 12,
      edgePriorityThreshold: 0.4,
      arrowPriorityThreshold: 0.75,
      edgeSizeScale: 0.92,
      showBadges: false,
      showCurves: true,
      showContextualArrows: false,
    },
    inspection: {
      maxRatio: 0.5,
      nodeScale: 1,
      labelThreshold: 0.8,
      labelBudget: 40,
      edgePriorityThreshold: 0,
      arrowPriorityThreshold: 0.45,
      edgeSizeScale: 1.18,
      showBadges: true,
      showCurves: true,
      showContextualArrows: true,
    },
  },
  labels: {
    forceVisibleStates: ["hovered", "selected", "path"],
    policies: {
      none: { minZoomTier: "inspection" },
      priority: { minZoomTier: "overview" },
      local: { minZoomTier: "structure" },
      always: { minZoomTier: "overview" },
    },
    chip: {
      fontFamily: "\"IBM Plex Sans\", Inter, system-ui, sans-serif",
      fontWeight: 500,
      fontSize: 10,
      maxFontSize: 11,
      sizeScale: 0.25,
      paddingX: 6,
      paddingY: 3,
      radius: 6,
      offsetX: 12,
      offsetY: 10,
      background: "rgba(255, 255, 255, 0.92)",
      borderColor: "rgba(0, 0, 0, 0.10)",
      borderAlpha: 0.28,
      textColor: "rgba(0, 0, 0, 0.9)",
      shadowColor: "rgba(0, 0, 0, 0.6)",
      shadowAlpha: 0.12,
      shadowBlur: 12,
    },
    hoverCard: {
      fontFamily: "\"IBM Plex Sans\", Inter, system-ui, sans-serif",
      titleWeight: 700,
      titleSize: 13,
      metaWeight: 500,
      metaSize: 10,
      paddingX: 10,
      paddingY: 7,
      radius: 12,
      offsetX: 16,
      offsetY: 16,
      metaGap: 5,
      background: "rgba(255, 255, 255, 0.96)",
      borderColor: "rgba(0, 0, 0, 0.12)",
      borderAlpha: 0.32,
      textColor: "rgba(0, 0, 0, 0.92)",
      metaColor: "rgba(0, 0, 0, 0.55)",
      shadowColor: "rgba(0, 0, 0, 0.62)",
      shadowAlpha: 0.16,
      shadowBlur: 15,
    },
  },
  nodes: {
    backgroundScale: 0.52,
    mutedAlpha: 0.16,
    strokeHierarchy: {
      overview: { base: 0.05, emphasis: 0.34, muted: 0.02 },
      structure: { base: 1.05, emphasis: 1.45, muted: 0.55 },
      inspection: { base: 1.2, emphasis: 1.7, muted: 0.6 },
    },
    states: {
      default: { color: "base", sizeMultiplier: 0.7, minSize: 0.64, forceLabel: false, zIndex: 0, borderBoost: -0.46 },
      hovered: { color: "hovered", sizeMultiplier: 1.08, minSize: 10.4, forceLabel: true, zIndex: 4, borderBoost: 0.2 },
      selected: { color: "selected", sizeMultiplier: 1.02, minSize: 9.2, forceLabel: true, zIndex: 3, borderBoost: 0.22 },
      neighbor: { color: "base", sizeMultiplier: 0.76, minSize: 4, forceLabel: false, zIndex: 2, borderBoost: -0.08 },
      path: { color: "path", sizeMultiplier: 0.96, minSize: 5.6, forceLabel: true, zIndex: 2, borderBoost: 0.08 },
      inactive: { color: "muted", sizeMultiplier: 0.52, minSize: 0.58, forceLabel: false, zIndex: 0, borderBoost: -0.42 },
      muted: { color: "muted", sizeMultiplier: 0.52, minSize: 0.58, forceLabel: false, zIndex: 0, borderBoost: -0.42 },
    },
    variants: {
      default: { sizeMultiplier: 1, borderBoost: 0, haloBoost: 0, badgeVisibleFrom: "inspection" },
      temporal: { sizeMultiplier: 1.02, borderBoost: 0.12, haloBoost: 0.1, badgeKind: "temporal", badgeVisibleFrom: "inspection" },
      inferred: { sizeMultiplier: 1.05, borderBoost: 0.16, haloBoost: 0.14, badgeKind: "inferred", badgeVisibleFrom: "inspection" },
      provenance: { sizeMultiplier: 1.03, borderBoost: 0.14, haloBoost: 0.12, badgeKind: "provenance", badgeVisibleFrom: "inspection" },
      selected: { sizeMultiplier: 1.06, borderBoost: 0.22, haloBoost: 0.16, badgeVisibleFrom: "overview" },
    },
    entityShapes: {
      entity: {
        label: "Entity",
        shapeKind: 0,
        aspectRatio: 1,
        fillAlpha: 0.9,
        shellAlpha: 0.14,
        coreScale: 0,
        borderBoost: 0.08,
        minSize: 0,
      },
      biomolecule: {
        label: "Biomolecule",
        shapeKind: 1,
        aspectRatio: 1,
        fillAlpha: 0.9,
        shellAlpha: 0.16,
        coreScale: 0.18,
        borderBoost: 0.16,
        minSize: 1.2,
      },
      condition: {
        label: "Condition",
        shapeKind: 2,
        aspectRatio: 1.04,
        fillAlpha: 0.88,
        shellAlpha: 0.15,
        coreScale: 0.16,
        borderBoost: 0.18,
        minSize: 1.6,
      },
      compound: {
        label: "Compound",
        shapeKind: 3,
        aspectRatio: 1.48,
        fillAlpha: 0.88,
        shellAlpha: 0.15,
        coreScale: 0.14,
        borderBoost: 0.14,
        minSize: 1.4,
      },
      process: {
        label: "Process",
        shapeKind: 4,
        aspectRatio: 1.1,
        fillAlpha: 0.87,
        shellAlpha: 0.14,
        coreScale: 0.14,
        borderBoost: 0.16,
        minSize: 1.4,
      },
      community: {
        label: "Community",
        shapeKind: 5,
        aspectRatio: 1,
        fillAlpha: 0.68,
        shellAlpha: 0.28,
        coreScale: 0.78,
        borderBoost: 0.34,
        minSize: 2,
      },
    },
    selectedRing: {
      color: "#B7791F",
      width: 1.9,
      nativeSize: 2.2,
      glowAlpha: 0.14,
      visibleFrom: "overview",
    },
    badges: {
      inferred: { color: "#a65e2e", label: "I" },
      temporal: { color: "#0e8fb8", label: "T" },
      provenance: { color: "#7c4dc4", label: "P" },
    },
    badge: {
      radius: 7,
      offset: 3,
      fontSize: 8,
      textColor: "#08111d",
      background: "rgba(255, 255, 255, 0.92)",
      stroke: "rgba(0, 0, 0, 0.12)",
      glowAlpha: 0.14,
    },
  },
  edges: {
    states: {
      default: { color: "structure", sizeMultiplier: 0.48, minSize: 0.2, zIndex: 0, forceArrow: false, hide: false },
      backbone: { color: "backbone", sizeMultiplier: 0.62, minSize: 0.36, zIndex: 1, forceArrow: false, hide: false },
      hovered: { color: "hover", sizeMultiplier: 1.42, minSize: 1.85, zIndex: 5, forceArrow: true, hide: false },
      selected: { color: "hover", sizeMultiplier: 1.42, minSize: 1.85, zIndex: 5, forceArrow: true, hide: false },
      neighbor: { color: "focus", sizeMultiplier: 0.96, minSize: 0.86, zIndex: 1, forceArrow: false, hide: false },
      path: { color: "path", sizeMultiplier: 1.82, minSize: 2.55, zIndex: 6, forceArrow: true, hide: false },
      inactive: { color: "muted", sizeMultiplier: 0.24, minSize: 0.18, zIndex: 0, forceArrow: false, hide: false },
      muted: { color: "muted", sizeMultiplier: 0.24, minSize: 0.18, zIndex: 0, forceArrow: false, hide: false },
    },
    variants: {
      line: { baseType: "line", arrowPolicy: "hidden", curveStrength: 0, sizeMultiplier: 1, glowAlpha: 0 },
      directional: { baseType: "line", arrowPolicy: "contextual", curveStrength: 0, sizeMultiplier: 1.04, glowAlpha: 0.08 },
      bidirectionalCurve: { baseType: "line", arrowPolicy: "contextual", curveStrength: 0.18, sizeMultiplier: 1.08, glowAlpha: 0.1 },
      parallelCurve: { baseType: "line", arrowPolicy: "contextual", curveStrength: 0.24, sizeMultiplier: 1.1, glowAlpha: 0.12 },
      pathSignal: { baseType: "arrow", arrowPolicy: "always", curveStrength: 0.16, sizeMultiplier: 1.18, glowAlpha: 0.2 },
    },
    visibility: {
      full: {
        overview: {
          defaultPriorityThreshold: 0.96,
          backgroundSampleRate: 0.035,
          defaultAlpha: 0.026,
          mutedAlpha: 0.012,
          inactiveAlpha: 0.01,
          neighborAlpha: 0.26,
          sizeMultiplier: 0.5,
          hideMuted: true,
        },
        structure: {
          defaultPriorityThreshold: 0.82,
          backgroundSampleRate: 0.16,
          defaultAlpha: 0.04,
          mutedAlpha: 0.014,
          inactiveAlpha: 0.012,
          neighborAlpha: 0.32,
          sizeMultiplier: 0.62,
          hideMuted: true,
        },
        inspection: {
          defaultPriorityThreshold: 0.72,
          backgroundSampleRate: 0.28,
          defaultAlpha: 0.052,
          mutedAlpha: 0.012,
          inactiveAlpha: 0.01,
          neighborAlpha: 0.38,
          sizeMultiplier: 0.64,
          hideMuted: true,
        },
      },
      grouped: {
        overview: {
          defaultPriorityThreshold: 0.42,
          backgroundSampleRate: 1,
          defaultAlpha: 0.18,
          mutedAlpha: 0.06,
          inactiveAlpha: 0.04,
          neighborAlpha: 0.36,
          sizeMultiplier: 0.72,
          hideMuted: false,
        },
        structure: {
          defaultPriorityThreshold: 0.34,
          backgroundSampleRate: 1,
          defaultAlpha: 0.2,
          mutedAlpha: 0.07,
          inactiveAlpha: 0.05,
          neighborAlpha: 0.42,
          sizeMultiplier: 0.78,
          hideMuted: false,
        },
        inspection: {
          defaultPriorityThreshold: 0.28,
          backgroundSampleRate: 1,
          defaultAlpha: 0.22,
          mutedAlpha: 0.08,
          inactiveAlpha: 0.06,
          neighborAlpha: 0.46,
          sizeMultiplier: 0.82,
          hideMuted: false,
        },
      },
      focused: {
        overview: {
          defaultPriorityThreshold: 0.72,
          backgroundSampleRate: 0.7,
          defaultAlpha: 0.1,
          mutedAlpha: 0.03,
          inactiveAlpha: 0.02,
          neighborAlpha: 0.06,
          sizeMultiplier: 0.72,
          hideMuted: true,
        },
        structure: {
          defaultPriorityThreshold: 0.6,
          backgroundSampleRate: 0.8,
          defaultAlpha: 0.12,
          mutedAlpha: 0.035,
          inactiveAlpha: 0.025,
          neighborAlpha: 0.08,
          sizeMultiplier: 0.8,
          hideMuted: true,
        },
        inspection: {
          defaultPriorityThreshold: 0.52,
          backgroundSampleRate: 0.9,
          defaultAlpha: 0.14,
          mutedAlpha: 0.04,
          inactiveAlpha: 0.03,
          neighborAlpha: 0.1,
          sizeMultiplier: 0.88,
          hideMuted: true,
        },
      },
    },
    contextCaps: {
      full: {
        overview: 0,
        structure: 12,
        inspection: 24,
      },
      grouped: {
        overview: 6,
        structure: 8,
        inspection: 10,
      },
      focused: {
        overview: 24,
        structure: 36,
        inspection: 48,
      },
    },
    fullGraphStructure: {
      ambientBackboneAlpha: 0.12,
      backboneAlpha: 0.08,
      bridgeAlpha: 0.60,
      bridgeCurvePriorityThreshold: 0.78,
      bridgeCurveStrength: 0.1,
      backboneMaxSize: 0.5,
      bridgeMaxSize: 0.7,
      structureEdgeAlpha: 0.12,
      inspectionEdgeAlpha: 0.1,
    },
    // Staged rollout — set mode to "auto" to enable cross-community curve rendering.
    // Currently "off" so the canvas overlay layer is inactive in production.
    fullGraphStructureLayer: {
      mode: "off",
      minimumLiteralEdges: 24,
      minimumCurves: 8,
      maxCurves: 64,
      bridgeAlpha: 0.16,
      backboneAlpha: 0.5,
      bridgeLineWidth: 1.3,
      backboneLineWidth: 1.1,
      curveStrength: 0.12,
    },
  },
  interaction: {
    localContextAlpha: 0.32,
    hoverContextAlpha: 0.32,
    selectedEdgeAlpha: 0.6,
    pathEdgeAlpha: 0.76,
    localContextMaxSize: 0.6,
    selectedEdgeMaxSize: 1.0,
    pathEdgeMaxSize: 1.4,
    pathOverlayAlpha: 0.16,
  },
  overlays: {
    hoverGlowAlpha: 0.18,
    pathGlowAlpha: 0.16,
    glowRadiusMultiplier: 4.8,
    minGlowRadius: 16,
    pulseRadius: 11,
    curveLineWidth: 1.7,
    curveGlowWidth: 6,
    badgeGlowRadius: 14,
  },
  focus: {
    maxNeighbors: 16,
    ringCapacity: 6,
    ringGap: 250,
    primaryLabels: 6,
  },
  motion: {
    cameraMs: 380,
  },
  grouped: {
    initialLayout: {
      innerRadius: 92,
      ringSpacing: 138,
      minNodeSpacing: 112,
      nodePadding: 28,
      overlapIterations: 18,
      primaryLabelCount: 6,
    },
    style: {
      nodeSizeScale: 0.9,
      nodeBorderBoost: 0.42,
      fillAlpha: 0.68,
      shellAlpha: 0.28,
      edgeSizeScale: 0.62,
      edgeAlpha: 0.32,
      glowAlpha: 0.14,
      edgeVisibilityRatio: 0.18,
      topIncidentEdges: 2,
    },
    layout: {
      iterations: 18,
      gravity: 0.06,
      scalingRatio: 18,
      edgeWeightInfluence: 0.08,
      slowDown: 34,
      settleMs: 1500,
    },
  },
  effects: {
    pathPulse: {
      minZoomTier: "structure",
      maxSegments: 18,
      speed: 0.22,
      radius: 11,
      glowAlpha: 0.92,
    },
    pathFlow: {
      minZoomTier: "structure",
      maxSegments: 14,
      speed: 0.36,
      spacing: 0.26,
      opacity: 0.92,
      radius: 3.8,
    },
    lens: {
      minZoomTier: "structure",
      radius: 136,
      feather: 78,
      glowAlpha: 0.18,
      edgeAlpha: 0.42,
      edgeLineWidth: 1.8,
    },
    temporalEmphasis: {
      minZoomTier: "structure",
      maxHighlights: 48,
      radiusMultiplier: 4.2,
      glowAlpha: 0.12,
    },
    semanticRegions: {
      minZoomTier: "overview",
      maxRegions: 3,
      minVisibleSamples: 14,
      fogResolutionScale: 0.22,
      splatRadius: 13,
      blurPasses: 2,
      densityThreshold: 0.16,
      contourThreshold: 0.28,
      minMaskPixels: 170,
      minOccupancyRatio: 0.0022,
      dominantMassRatio: 0.62,
      outerContourMinMaskPixels: 240,
      fogAlpha: 0.11,
      innerContourAlpha: 0.16,
      outerContourAlpha: 0.045,
    },
    contours: {
      minZoomTier: "overview",
      maxContours: 3,
      baseRadius: 88,
      glowAlpha: 0.055,
    },
    legend: {
      maxGroups: 8,
    },
    diagnostics: {
      enabledInDev: IS_DEV,
    },
  },
};

const ZOOM_TIER_ORDER: GraphZoomTier[] = ["overview", "structure", "inspection"];

export function hashString(value: string): number {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = (hash << 5) - hash + value.charCodeAt(index);
    hash |= 0;
  }
  return Math.abs(hash);
}

export function clamp(min: number, value: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function withAlpha(color: string | undefined, alpha: number): string {
  if (!color) {
    return `rgba(130, 145, 165, ${alpha})`;
  }

  if (color.startsWith("#")) {
    const hex = color.slice(1);
    const normalized = hex.length === 3
      ? hex.split("").map((char) => `${char}${char}`).join("")
      : hex;

    if (normalized.length === 6) {
      const red = Number.parseInt(normalized.slice(0, 2), 16);
      const green = Number.parseInt(normalized.slice(2, 4), 16);
      const blue = Number.parseInt(normalized.slice(4, 6), 16);
      return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
    }
  }

  if (color.startsWith("rgba(")) {
    return color.replace(/rgba\((.*?),\s*[\d.]+\)/, `rgba($1, ${alpha})`);
  }

  if (color.startsWith("rgb(")) {
    return color.replace("rgb(", "rgba(").replace(")", `, ${alpha})`);
  }

  return `rgba(130, 145, 165, ${alpha})`;
}

export function darkenHex(hexColor: string, amount: number): string {
  if (!hexColor.startsWith("#")) {
    return hexColor;
  }

  const hex = hexColor.slice(1);
  const normalized = hex.length === 3
    ? hex.split("").map((char) => `${char}${char}`).join("")
    : hex;

  if (normalized.length !== 6) {
    return hexColor;
  }

  const clampChannel = (value: number) => clamp(0, value, 255);
  const red = clampChannel(Number.parseInt(normalized.slice(0, 2), 16) - amount);
  const green = clampChannel(Number.parseInt(normalized.slice(2, 4), 16) - amount);
  const blue = clampChannel(Number.parseInt(normalized.slice(4, 6), 16) - amount);

  return `#${[red, green, blue].map((value) => value.toString(16).padStart(2, "0")).join("")}`;
}

export function blendHex(baseColor: string, tintColor: string, amount: number): string {
  if (!baseColor.startsWith("#") || !tintColor.startsWith("#")) {
    return tintColor || baseColor;
  }

  const normalize = (value: string) => {
    const hex = value.slice(1);
    return hex.length === 3
      ? hex.split("").map((char) => `${char}${char}`).join("")
      : hex;
  };

  const base = normalize(baseColor);
  const tint = normalize(tintColor);
  if (base.length !== 6 || tint.length !== 6) {
    return tintColor || baseColor;
  }

  const mix = clamp(0, amount, 1);
  const mixChannel = (left: number, right: number) => Math.round(left + (right - left) * mix);
  const channels = [0, 2, 4].map((offset) => {
    const left = Number.parseInt(base.slice(offset, offset + 2), 16);
    const right = Number.parseInt(tint.slice(offset, offset + 2), 16);
    return mixChannel(left, right).toString(16).padStart(2, "0");
  });

  return `#${channels.join("")}`;
}

export function getZoomTier(ratio: number): GraphZoomTier {
  if (ratio <= GRAPH_THEME.zoomTiers.inspection.maxRatio) {
    return "inspection";
  }
  if (ratio <= GRAPH_THEME.zoomTiers.structure.maxRatio) {
    return "structure";
  }
  return "overview";
}

export function zoomTierAtLeast(current: GraphZoomTier, minimum: GraphZoomTier): boolean {
  return ZOOM_TIER_ORDER.indexOf(current) >= ZOOM_TIER_ORDER.indexOf(minimum);
}
