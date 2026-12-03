/**
 * ConceptTree.tsx — react-arborist SKOS hierarchy viewer.
 *
 * Styled for the Palantir/Glassmorphism dark theme rather than
 * the default light-mode colours.
 */
import React from 'react';
import { Tree } from 'react-arborist';
import type { NodeRendererProps } from 'react-arborist';
import { ChevronRight, ChevronDown, Folder, FileText } from 'lucide-react';
import type { ConceptNode } from './types';

interface ConceptTreeProps {
  data: ConceptNode[];
  selection?: string;
  onSelectConcept: (concept: ConceptNode) => void;
}

export const ConceptTree: React.FC<ConceptTreeProps> = ({ data, selection, onSelectConcept }) => {
  // 自适应高度:树视口实时跟随容器(写死高度会在矮视口裁掉行且滚动条不可见)
  const wrapRef = React.useRef<HTMLDivElement>(null);
  const [treeHeight, setTreeHeight] = React.useState(0);

  React.useEffect(() => {
    const el = wrapRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => {
      for (const entry of entries) setTreeHeight(Math.round(entry.contentRect.height));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  return (
    <div
      ref={wrapRef}
      style={{
        height: '100%', width: '100%',
        backgroundColor: 'transparent',
        overflow: 'hidden',
      }}
    >
      {treeHeight > 0 && (
        <Tree
          data={data}
          idAccessor="uri"
          selection={selection}
          width="100%"
          height={treeHeight}
          indent={16}
          rowHeight={52}
          childrenAccessor="children"
        >
        {(nodeProps: NodeRendererProps<ConceptNode>) => {
          const { node, style, dragHandle } = nodeProps;
          const isFolder = node.children && node.children.length > 0;
          // 约束模具列表同款选中语法:1px 描边 + accent-soft 底(不靠色觉单一通道)
          const selected = node.isSelected;

          return (
            <div
              ref={dragHandle}
              role="button"
              tabIndex={0}
              onClick={() => {
                node.toggle();
                onSelectConcept(node.data);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  onSelectConcept(node.data);
                }
              }}
              style={{
                ...style,
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '6px 10px',
                // 保留 arborist 注入的层级缩进(paddingLeft),再叠加行内边距
                paddingLeft: `calc(${style.paddingLeft ?? '0px'} + 10px)`,
                cursor: 'pointer',
                borderRadius: 8,
                border: `1px solid ${selected ? 'rgba(54, 110, 244, 0.26)' : 'transparent'}`,
                background: selected ? 'var(--ws-accent-soft, #eef3fb)' : 'transparent',
                outline: 'none',
                userSelect: 'none',
                transition: 'background 0.15s ease, border-color 0.15s ease',
              }}
              onMouseEnter={(e) => {
                if (!selected) {
                  (e.currentTarget as HTMLDivElement).style.background = 'rgba(0, 82, 217, 0.04)';
                }
              }}
              onMouseLeave={(e) => {
                if (!selected) {
                  (e.currentTarget as HTMLDivElement).style.background = 'transparent';
                }
              }}
            >
              <span style={{ width: 14, display: 'flex', justifyContent: 'center', flexShrink: 0 }}>
                {isFolder ? (
                  node.isOpen
                    ? <ChevronDown size={13} color="rgba(0, 0, 0, 0.5)" />
                    : <ChevronRight size={13} color="rgba(0, 0, 0, 0.5)" />
                ) : null}
              </span>

              <span style={{ display: 'flex', alignItems: 'center', flexShrink: 0 }}>
                {isFolder
                  ? <Folder size={14} color="#5e3ab8" />
                  : <FileText size={14} color={selected ? '#0052d9' : 'rgba(0, 0, 0, 0.3)'} />
                }
              </span>

              <span style={{ minWidth: 0, display: 'flex', flexDirection: 'column', gap: 1, flex: 1 }}>
                <span style={{
                  fontSize: 13,
                  fontWeight: selected ? 600 : 500,
                  color: selected ? '#0052d9' : 'rgba(0, 0, 0, 0.9)',
                  whiteSpace: 'nowrap', overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}>
                  {node.data.pref_label}
                </span>
                <span style={{
                  fontSize: 10.5,
                  color: 'var(--ws-text-muted, #7a8aa6)',
                  whiteSpace: 'nowrap', overflow: 'hidden',
                  textOverflow: 'ellipsis',
                }}>
                  skos:Concept{isFolder ? ` · ${node.children!.length} 下位` : ''}
                </span>
              </span>
            </div>
          );
        }}
        </Tree>
      )}
    </div>
  );
};