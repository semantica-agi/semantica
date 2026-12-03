import assert from "node:assert/strict";
import test from "node:test";

import {
  applyEntitySelection,
  applyTab,
  clearEntitySelection,
  hasOntologyUrlState,
  parseOntologyUrlState,
  readOntologyUrlState,
  removeEntitySelection,
  writeEntitySelection,
  writeTab,
} from "../src/workspaces/OntologyWorkspace/ontologyUrlState";

function withStubbedLocation(search: string, hash: string, body: () => void): string[] {
  const written: string[] = [];
  const original = (globalThis as { window?: unknown }).window;
  (globalThis as { window?: unknown }).window = {
    location: { search, hash },
    history: { replaceState: (_s: unknown, _t: string, url: string) => written.push(url) },
  };
  try {
    body();
  } finally {
    (globalThis as { window?: unknown }).window = original;
  }
  return written;
}

test("selecting an entity round-trips and pins the editor tab", () => {
  const search = applyEntitySelection("", "https://example.test/foo#Bar");
  assert.deepEqual(parseOntologyUrlState(search), {
    tab: "editor",
    entityUri: "https://example.test/foo#Bar",
  });
});

test("clearing the selection drops only the entity and keeps unrelated params", () => {
  const search = applyEntitySelection("?view=graph&depth=2", "https://example.test/foo#Bar");
  const cleared = parseOntologyUrlState(removeEntitySelection(search));

  assert.equal(cleared.entityUri, undefined);
  assert.equal(cleared.tab, "editor");
  assert.equal(new URLSearchParams(removeEntitySelection(search)).get("depth"), "2");
});

test("writing a tab leaves an existing entity selection alone", () => {
  const search = applyTab(applyEntitySelection("", "urn:x"), "health");
  assert.deepEqual(parseOntologyUrlState(search), { tab: "health", entityUri: "urn:x" });
});

test("absent params read as undefined, blank params as empty strings", () => {
  assert.deepEqual(parseOntologyUrlState(""), { tab: undefined, entityUri: undefined });
  assert.deepEqual(parseOntologyUrlState("?other=1"), { tab: undefined, entityUri: undefined });
  assert.deepEqual(parseOntologyUrlState("?ontologyTab=&ontologyEntity="), {
    tab: "",
    entityUri: "",
  });
});

test("a present but blank param still counts as ontology deep-link state", () => {
  assert.equal(hasOntologyUrlState("?ontologyEntity="), true);
  assert.equal(hasOntologyUrlState("?ontologyTab="), true);
  assert.equal(hasOntologyUrlState("?view=graph"), false);
  assert.equal(hasOntologyUrlState(""), false);
});

test("malformed search strings degrade to plain values instead of throwing", () => {
  assert.deepEqual(parseOntologyUrlState("???"), { tab: undefined, entityUri: undefined });
  assert.deepEqual(parseOntologyUrlState("ontologyEntity=urn%3Ax&&=&"), {
    tab: undefined,
    entityUri: "urn:x",
  });
});

test("entity URIs survive characters that need escaping", () => {
  const entityUri = "https://example.test/vocab#Has Part/&?=";
  const search = applyEntitySelection("?keep=1", entityUri);
  assert.equal(parseOntologyUrlState(search).entityUri, entityUri);
});

test("every writer preserves the URL fragment", () => {
  const written = withStubbedLocation("?view=graph", "#section-3", () => {
    writeTab("health");
    writeEntitySelection("urn:x");
    clearEntitySelection();
  });

  assert.deepEqual(written, [
    "?view=graph&ontologyTab=health#section-3",
    "?view=graph&ontologyTab=editor&ontologyEntity=urn%3Ax#section-3",
    "?view=graph#section-3",
  ]);
});

test("readOntologyUrlState with no argument reads live URL state", () => {
  withStubbedLocation("?ontologyTab=editor&ontologyEntity=urn%3Ax", "", () => {
    assert.deepEqual(readOntologyUrlState(), { tab: "editor", entityUri: "urn:x" });
    assert.equal(hasOntologyUrlState(), true);
  });
});

// ── F2 跨层聚焦参数(focusKind/focusType):互斥、可消费、特殊字符 round-trip ──
import {
  applyFocusKind,
  applyFocusType,
  consumeFocus,
  parseFocusState,
} from "../src/workspaces/OntologyWorkspace/ontologyUrlState";

test("focus params parse individually and stay absent when unset", () => {
  assert.deepEqual(parseFocusState("?focusKind=设备"), { focusKind: "设备" });
  assert.deepEqual(parseFocusState("?focusType=http://x.test#Lot"), { focusType: "http://x.test#Lot" });
  assert.deepEqual(parseFocusState("?other=1"), {});
});

test("applyFocusKind clears a stale focusType (mutual exclusion, last write wins)", () => {
  const seeded = applyFocusType("", "http://x.test#Lot");
  const search = applyFocusKind(seeded, "设备");
  assert.deepEqual(parseFocusState(search), { focusKind: "设备" });
});

test("applyFocusType clears a stale focusKind", () => {
  const seeded = applyFocusKind("", "设备");
  const search = applyFocusType(seeded, "http://x.test#Lot");
  assert.deepEqual(parseFocusState(search), { focusType: "http://x.test#Lot" });
});

test("consumeFocus drops only the focus param and keeps ontologyTab plus unrelated params", () => {
  const seeded = applyFocusKind("?ontologyTab=terms&keep=1", "设备");
  const consumed = consumeFocus(seeded, "focusKind");
  const parsed = new URLSearchParams(consumed);
  assert.equal(parsed.get("focusKind"), null);
  assert.equal(parsed.get("ontologyTab"), "terms");
  assert.equal(parsed.get("keep"), "1");
});

test("focus values containing #, / and CJK round-trip through URLSearchParams", () => {
  const uri = "http://cowintech.cn/ontologies/mes-investigation#ontology/Equipment";
  const search = applyFocusType("", uri);
  assert.equal(parseFocusState(search).focusType, uri);
});

test("consuming an absent focus param leaves the search parseable and empty of it", () => {
  const consumed = consumeFocus("?ontologyTab=terms", "focusType");
  assert.deepEqual(parseFocusState(consumed), {});
});
