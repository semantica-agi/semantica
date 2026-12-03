import { useCallback, useEffect, useState } from "react";
import {
  BookMarked,
  GitMerge,
  HeartPulse,
  Layers,
  Shield,
  Sliders,
  Wrench,
} from "lucide-react";
import { AlignmentsTab } from "./AlignmentsTab";
import { MetaConstraintsTab } from "./MetaConstraintsTab";
import { HealthTab } from "./HealthTab";
import { OntologyManager } from "./OntologyManager";
import { OntologyEditor } from "./OntologyEditor";
import { ShaclStudio } from "./ShaclStudio";
import { TermsTab } from "./TermsTab";
import { VersionsTab } from "./VersionsTab";
import { parseFocusState, consumeFocusParam, readOntologyUrlState, writeEntitySelection, writeTab } from "./ontologyUrlState";
import { StoryBar } from "../demoTheme";

export type OntologyHubTab =
  | "terms"
  | "registry"
  | "editor"
  | "versions"
  | "alignments"
  | "health"
  | "shacl"
  | "meta";

const TABS: { id: OntologyHubTab; label: string; icon: typeof GitMerge }[] = [
  { id: "terms", label: "本体词条", icon: Layers },
  { id: "registry", label: "注册表", icon: BookMarked },
  { id: "editor", label: "编辑器", icon: Sliders },
  { id: "versions", label: "版本", icon: Layers },
  { id: "alignments", label: "对齐", icon: GitMerge },
  { id: "health", label: "健康度", icon: HeartPulse },
  { id: "shacl", label: "SHACL", icon: Shield },
  { id: "meta", label: "约束模具", icon: Wrench },
];

function readInitialTab(): OntologyHubTab {
  const { tab, entityUri } = readOntologyUrlState();
  const requested = TABS.find((candidate) => candidate.id === tab);
  if (requested) return requested.id;
  if (entityUri) return "editor";
  return "terms";
}

interface OntologyWorkspaceProps {
  onJumpToGraphNode?: (nodeId: string) => void;
  onJumpToInstances?: (typeUri: string) => void;
}

export function OntologyWorkspace({ onJumpToGraphNode, onJumpToInstances }: OntologyWorkspaceProps) {
  const [activeTab, setActiveTab] = useState<OntologyHubTab>(readInitialTab);
  // F2: 元层种类卡片跳转带入的 focusKind——挂载读一次传 TermsTab,随后从 URL 消费(刷新不复活)
  const [focusKind] = useState<string | undefined>(() => {
    try { return parseFocusState(window.location.search).focusKind; } catch { return undefined; }
  });

  useEffect(() => {
    if (focusKind !== undefined) consumeFocusParam("focusKind");
  }, [focusKind]);

  useEffect(() => {
    writeTab(activeTab);
  }, [activeTab]);

  const handleTabChange = useCallback((tab: OntologyHubTab) => {
    setActiveTab(tab);
  }, []);

  const handleFixInEditor = useCallback((entityUri: string) => {
    writeEntitySelection(entityUri);
    setActiveTab("editor");
  }, []);

  const renderTab = () => {
    switch (activeTab) {
      case "terms":
        return <TermsTab initialKind={focusKind} onJumpToInstances={onJumpToInstances} />;
      case "registry":
        return <OntologyManager />;
      case "editor":
        return <OntologyEditor />;
      case "versions":
        return <VersionsTab />;
      case "alignments":
        return <AlignmentsTab />;
      case "health":
        return <HealthTab onFixInEditor={handleFixInEditor} />;
      case "shacl":
        return <ShaclStudio onJumpToNode={onJumpToGraphNode} />;
      case "meta":
        return <MetaConstraintsTab />;
    }
  };

  return (
    <div className="ws-page demo-skin">
      <StoryBar current="types" />
      {/* Internal sub-tab bar */}
      <div style={{ display: "flex", gap: 4, padding: "8px 16px", borderBottom: "1px solid var(--ws-border)", background: "#ffffff", flexShrink: 0, flexWrap: "wrap" }}>
        {TABS.map(({ id, label, icon: Icon }) => {
          const active = activeTab === id;
          return (
            <button
              key={id}
              onClick={() => handleTabChange(id)}
              style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "6px 13px", borderRadius: 999, border: `1px solid ${active ? "var(--ws-border-strong)" : "transparent"}`, background: active ? "var(--ws-accent-soft)" : "transparent", color: active ? "var(--ws-text)" : "var(--ws-text-muted)", fontSize: 12, fontWeight: 600, cursor: "pointer", transition: "160ms ease" }}
            >
              <Icon size={13} />
              {label}
            </button>
          );
        })}
      </div>
      {/* column 方向:子 tab 经交叉轴 stretch 自动占满宽度(row 方向会让无 flex:1 的
          tab 按内容收缩,编辑器画布右侧留大片底色空白) */}
      <div style={{ flex: 1, minHeight: 0, overflow: "hidden", display: "flex", flexDirection: "column" }}>{renderTab()}</div>
    </div>
  );
}
