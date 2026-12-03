// Sole owner of the Ontology Hub deep-link query parameters: the names below must not be
// spelled out anywhere else, so that the protocol can change in one place.
const TAB_PARAM = "ontologyTab";
const ENTITY_PARAM = "ontologyEntity";
const EDITOR_TAB = "editor";

export interface OntologyUrlState {
  /** Raw parameter value; the set of legal tab ids belongs to the workspace, not this module. */
  tab?: string;
  entityUri?: string;
}

/** `undefined` means the parameter is absent; an empty string means it is present but blank. */
export function parseOntologyUrlState(search: string): OntologyUrlState {
  const params = new URLSearchParams(search);
  return {
    tab: params.get(TAB_PARAM) ?? undefined,
    entityUri: params.get(ENTITY_PARAM) ?? undefined,
  };
}

export function applyTab(search: string, tab: string): string {
  const params = new URLSearchParams(search);
  params.set(TAB_PARAM, tab);
  return `?${params.toString()}`;
}

// A selected entity is only addressable from the editor, so the tab moves with it.
export function applyEntitySelection(search: string, entityUri: string): string {
  const params = new URLSearchParams(search);
  params.set(TAB_PARAM, EDITOR_TAB);
  params.set(ENTITY_PARAM, entityUri);
  return `?${params.toString()}`;
}

// Pairs with applyEntitySelection: an entity URI is resolved back to its owning ontology on
// load, so leaving a stale one behind when the active ontology changes reopens the old ontology.
export function removeEntitySelection(search: string): string {
  const params = new URLSearchParams(search);
  params.delete(ENTITY_PARAM);
  return `?${params.toString()}`;
}

/**
 * Deliberately dual-role, and the argument is what selects the role: given a
 * `search` string this is pure and total, delegating straight to
 * `parseOntologyUrlState`; called with no argument it reads live `window`
 * state and yields empty state if the URL is unreadable. Callers in render or
 * effect paths use the no-argument form; tests and any caller that already
 * holds a search string pass it, which is the only form that is testable.
 */
export function readOntologyUrlState(search?: string): OntologyUrlState {
  if (search !== undefined) {
    return parseOntologyUrlState(search);
  }
  try {
    return parseOntologyUrlState(window.location.search);
  } catch {
    return {};
  }
}

/** True when the URL addresses the Ontology Hub at all, even with blank parameter values. */
export function hasOntologyUrlState(search?: string): boolean {
  const { tab, entityUri } = readOntologyUrlState(search);
  return tab !== undefined || entityUri !== undefined;
}

// The transform returns a query string only, so the fragment has to be carried
// across explicitly: replaceState with a bare "?..." drops it. This is the one
// place that knows how the URL is written, so it is the only place that can.
function updateSearch(transform: (search: string) => string): void {
  try {
    window.history.replaceState(
      null,
      "",
      `${transform(window.location.search)}${window.location.hash}`,
    );
  } catch {
    // Deep-link state is a convenience; every caller stays correct without it.
  }
}

export function writeTab(tab: string): void {
  updateSearch((search) => applyTab(search, tab));
}

export function writeEntitySelection(entityUri: string): void {
  updateSearch((search) => applyEntitySelection(search, entityUri));
}

export function clearEntitySelection(): void {
  updateSearch(removeEntitySelection);
}

// ── F2 跨层聚焦参数:元层种类卡片→类型层(focusKind)、类型层词条→实例层(focusType)。
// 与 ontologyTab/ontologyEntity 同归本文件单点所有,其他文件不得字面拼写参数名。
const FOCUS_KIND_PARAM = "focusKind";
const FOCUS_TYPE_PARAM = "focusType";

export interface FocusState {
  focusKind?: string;
  focusType?: string;
}

export function parseFocusState(search: string): FocusState {
  const params = new URLSearchParams(search);
  const state: FocusState = {};
  const kind = params.get(FOCUS_KIND_PARAM);
  const type = params.get(FOCUS_TYPE_PARAM);
  if (kind !== null) state.focusKind = kind;
  if (type !== null) state.focusType = type;
  return state;
}

// 两参数互斥:后写优先,写一个清另一个(同屏只会存在一个聚焦方向)。
export function applyFocusKind(search: string, kind: string): string {
  const params = new URLSearchParams(search);
  params.set(FOCUS_KIND_PARAM, kind);
  params.delete(FOCUS_TYPE_PARAM);
  return `?${params.toString()}`;
}

export function applyFocusType(search: string, typeUri: string): string {
  const params = new URLSearchParams(search);
  params.set(FOCUS_TYPE_PARAM, typeUri);
  params.delete(FOCUS_KIND_PARAM);
  return `?${params.toString()}`;
}

export function consumeFocus(search: string, key: "focusKind" | "focusType"): string {
  const params = new URLSearchParams(search);
  params.delete(key);
  return `?${params.toString()}`;
}

export function writeFocusKind(kind: string): void {
  updateSearch((search) => applyFocusKind(search, kind));
}

export function writeFocusType(typeUri: string): void {
  updateSearch((search) => applyFocusType(search, typeUri));
}

export function consumeFocusParam(key: "focusKind" | "focusType"): void {
  updateSearch((search) => consumeFocus(search, key));
}
