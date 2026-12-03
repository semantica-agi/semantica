/**
 * src/workspaces/VocabularyWorkspace/Sidebar.tsx
 *
 * Left sidebar for the Vocabulary workspace.
 * - Lists available SKOS ConceptSchemes
 * - Shows the concept hierarchy tree for the active scheme
 * - Includes the import dropzone
 */
import { useEffect, useState } from 'react';
import { useVocabularies, useConceptHierarchy, useImportFromOntology } from './queries';
import { ConceptTree } from './ConceptTree';
import { ImportDropzone } from './ImportDropzone';
import type { ConceptNode, VocabularyScheme } from './types';

interface SidebarProps {
  selectedConcept: ConceptNode | null;
  onSelectConcept: (concept: ConceptNode) => void;
}

export function Sidebar({ selectedConcept, onSelectConcept }: SidebarProps) {
  const { data: schemes = [], isLoading: schemesLoading } = useVocabularies();
  const importFromOntology = useImportFromOntology();
  const [activeScheme, setActiveScheme] = useState<string | undefined>();

  // Auto-select first scheme
  const selectedSchemeUri = activeScheme ?? schemes[0]?.uri;

  const {
    data: hierarchy = [],
    isLoading: treeLoading,
  } = useConceptHierarchy(selectedSchemeUri);

  // Default-select the first concept so the detail panel is never empty.
  useEffect(() => {
    if (!treeLoading && hierarchy.length > 0 && !selectedConcept) {
      onSelectConcept(hierarchy[0]);
    }
  }, [treeLoading, hierarchy, selectedConcept, onSelectConcept]);

  return (
    <div style={{
      width: 340, display: 'flex', flexDirection: 'column',
      borderRight: '1px solid rgba(0, 82, 217,0.15)',
      backgroundColor: '#ffffff', overflow: 'hidden',
    }}>
      {/* Header */}
      <div style={{
        padding: '16px 20px 14px',
        borderBottom: '1px solid rgba(0, 82, 217,0.15)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <h2 style={{
            fontSize: 15, color: 'rgba(0, 0, 0, 0.9)', margin: 0,
            fontWeight: 700, letterSpacing: '-0.01em',
          }}>
            本体与词汇表
          </h2>
          {schemes.length > 0 && (
            <span style={{
              background: 'rgba(0, 82, 217, 0.08)', color: '#0052d9',
              fontSize: 11, fontWeight: 600, padding: '2px 9px', borderRadius: 999,
              whiteSpace: 'nowrap',
            }}>
              {schemes.length} 方案
            </span>
          )}
        </div>
      </div>

      {/* Scheme selector */}
      <div style={{ padding: '12px 16px', borderBottom: '1px solid rgba(0, 82, 217,0.1)' }}>
        {schemesLoading ? (
          <div style={{ color: 'rgba(0, 0, 0, 0.6)', fontSize: 13 }}>正在加载方案…</div>
        ) : schemes.length === 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ color: 'rgba(0, 0, 0, 0.26)', fontSize: 13, fontStyle: 'italic' }}>
              未找到方案。可导入 .ttl/.rdf,或一键导入本地图谱:
            </div>
            <button
              disabled={importFromOntology.isPending}
              onClick={() => importFromOntology.mutate()}
              style={{
                padding: '8px 12px', borderRadius: 6, cursor: 'pointer', fontSize: 12,
                border: '1px solid rgba(0, 82, 217,0.3)', background: 'rgba(0, 82, 217,0.08)',
                color: '#0052d9', fontWeight: 600,
              }}
            >
              {importFromOntology.isPending ? '导入中…' : '⟳ 导入本地图谱为词汇表'}
            </button>
          </div>
        ) : (
          <select
            value={selectedSchemeUri || ''}
            onChange={(e) => setActiveScheme(e.target.value)}
            style={{
              width: '100%', appearance: 'none',
              background: '#ffffff',
              border: '1px solid rgba(0, 82, 217,0.2)',
              color: 'rgba(0, 0, 0, 0.85)', padding: '8px 12px',
              borderRadius: 6, fontSize: 13, cursor: 'pointer',
              outline: 'none',
            }}
          >
            {schemes.map((s: VocabularyScheme) => (
              <option key={s.uri} value={s.uri} style={{ background: '#eeeeee' }}>
                {s.label}
              </option>
            ))}
          </select>
        )}
      </div>

      {/* Concept Tree */}
      <div style={{
        flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column',
      }}>
        {treeLoading ? (
          <div style={{ padding: 20, color: 'rgba(0, 0, 0, 0.6)', fontSize: 13, textAlign: 'center' }}>
            正在加载层级…
          </div>
        ) : hierarchy.length === 0 ? (
          <div style={{ padding: 20, color: 'rgba(0, 0, 0, 0.26)', fontSize: 13, textAlign: 'center', fontStyle: 'italic' }}>
            {selectedSchemeUri
              ? '此方案中没有概念。'
              : '请选择一个方案以浏览概念。'}
          </div>
        ) : (
          <div style={{ flex: 1, overflow: 'hidden', margin: '8px 12px' }}>
            <ConceptTree
              data={hierarchy}
              selection={selectedConcept?.uri}
              onSelectConcept={onSelectConcept}
            />
          </div>
        )}
      </div>

      {/* Import area */}
      <div style={{
        padding: '12px 16px',
        borderTop: '1px solid rgba(0, 82, 217,0.15)',
      }}>
        <ImportDropzone />
      </div>
    </div>
  );
}
