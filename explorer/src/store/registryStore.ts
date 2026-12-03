/**
 * src/store/registryStore.ts
 *
 * Lightweight client-side audit log for all KG / Ontology mutations.
 * No backend required — events are dispatched by each workspace after
 * a successful API call or WebSocket mutation.
 *
 * Any component can call logEvent() from anywhere (including non-React code).
 * React components subscribe via the useRegistry() hook.
 */
import { useState, useEffect } from "react";

export type RegistryEntryOp =
  | "import"
  | "export"
  | "merge"
  | "add-node"
  | "update-node"
  | "add-edge"
  | "remove-node"
  | "remove-edge"
  | "delete"
  | "infer"
  | "save"
  | "vocab-import";

export interface RegistryEntry {
  id: string;
  op: RegistryEntryOp;
  timestamp: Date;
  summary: string;
  detail?: Record<string, unknown>;
}

type Listener = (entries: readonly RegistryEntry[]) => void;

let _entries: RegistryEntry[] = [];
const _listeners = new Set<Listener>();
const MAX_ENTRIES = 500;

function _notify(): void {
  _listeners.forEach((fn) => fn(_entries));
}

export function logEvent(
  op: RegistryEntryOp,
  summary: string,
  detail?: Record<string, unknown>,
): void {
  const entry: RegistryEntry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    op,
    timestamp: new Date(),
    summary,
    detail,
  };
  _entries = [entry, ..._entries].slice(0, MAX_ENTRIES);
  _notify();
}

// 数据串联:注册表初始化时从后端 provenance 审计库拉取历史记录(每会话一次),
// 让「文档注册表」开屏即显示持久化的全图变更历史,而非仅本会话事件。
let _seeded = false;

function _revToOp(rt: string): RegistryEntryOp {
  switch (rt) {
    case "create":
    case "restore":
      return "add-node";
    case "delete":
    case "purge":
    case "retract":
      return "remove-node";
    default:
      return "update-node";
  }
}

export async function seedFromHistory(): Promise<void> {
  if (_seeded) return;
  _seeded = true;
  try {
    const res = await fetch("/api/provenance/recent?limit=100");
    const data = await res.json();
    const records = (data.records ?? []) as {
      entity_id: string; revision_type: string; timestamp: string; agent: string;
    }[];
    const mapped: RegistryEntry[] = records
      .filter((r) => r.entity_id)
      .map((r) => ({
        id: `hist-${r.entity_id}-${r.timestamp}`,
        op: _revToOp(r.revision_type),
        timestamp: new Date(r.timestamp),
        summary: `${r.entity_id} · ${r.revision_type || "update"}(历史审计)`,
        detail: { agent: r.agent },
      }));
    if (mapped.length) {
      _entries = [...mapped, ..._entries].slice(0, MAX_ENTRIES);
      _notify();
    }
  } catch {
    // 历史拉取失败不影响会话内日志
    _seeded = false;
  }
}

export function clearRegistry(): void {
  _entries = [];
  _notify();
}

export function getRegistryEntries(): readonly RegistryEntry[] {
  return _entries;
}

export function useRegistry(): readonly RegistryEntry[] {
  const [snapshot, setSnapshot] = useState<readonly RegistryEntry[]>(_entries);
  useEffect(() => {
    // Sync any events that arrived between render and subscribe
    setSnapshot(_entries);
    _listeners.add(setSnapshot);
    return () => {
      _listeners.delete(setSnapshot);
    };
  }, []);
  return snapshot;
}
