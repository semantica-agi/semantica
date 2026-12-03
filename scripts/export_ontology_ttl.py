# -*- coding: utf-8 -*-
"""Export the in-graph MES ontology to a project-local Turtle artifact.

Single source of truth = mes_investigation_graph.json (auto-saved by the
explorer). The graph carries the live ontology nodes (owl:Ontology /
owl:Class / owl:ObjectProperty + rdfs:domain / rdfs:range edges); this
script materializes them back into mes_investigation_ontology.ttl so the
project owns its ontology definition and no external file is required.

Run after any ontology edit (editor / proposal publish):

    ./.venv/Scripts/python.exe scripts/export_ontology_ttl.py

The script is self-verifying: it parses the generated TTL back and asserts
that class / property / domain / range sets match the graph exactly before
reporting success.

NOTE: do NOT re-register this file via POST /api/ontology/load today — the
ingest path replaces node properties wholesale (context_graph.add_nodes
upserts), which would strip meta_domain stamps consumed by the meta layer
(explorer/routes/meta.py). The file is the recovery/interop artifact; the
graph remains the live carrier.
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

from rdflib import Graph as RDFGraph
from rdflib import OWL, RDF, RDFS, Literal, URIRef

ROOT = Path(__file__).resolve().parents[1]
GRAPH_PATH = ROOT / "mes_investigation_graph.json"
OUT_PATH = ROOT / "mes_investigation_ontology.ttl"

MES = "http://cowintech.cn/ontologies/mes-investigation#ontology"


def _props(node):
    return node.get("properties") or {}


def main() -> int:
    data = json.loads(GRAPH_PATH.read_text(encoding="utf-8"))
    nodes = data.get("nodes", [])
    edges = data.get("edges", [])

    ontology_nodes = [n for n in nodes if n.get("type") == "owl:Ontology"]
    classes = [n for n in nodes if n.get("type") == "owl:Class"]
    obj_props = [n for n in nodes if n.get("type") == "owl:ObjectProperty"]

    if len(ontology_nodes) != 1:
        print(f"FAIL: expected exactly 1 owl:Ontology node, found {len(ontology_nodes)}")
        return 1

    # Domain / range from graph edges, cross-checked against node properties.
    domains = defaultdict(set)
    ranges = defaultdict(set)
    for e in edges:
        etype = e.get("type")
        if etype == "rdfs:domain":
            domains[e["source_id"]].add(e["target_id"])
        elif etype == "rdfs:range":
            ranges[e["source_id"]].add(e["target_id"])

    for prop in obj_props:
        pid = prop["id"]
        p = _props(prop)
        for key, edge_map in (("rdfs:domain", domains), ("rdfs:range", ranges)):
            declared = p.get(key)
            if declared and declared not in edge_map[pid]:
                print(f"FAIL: {pid} {key} prop {declared!r} has no matching graph edge {edge_map[pid]}")
                return 1

    g = RDFGraph()
    g.bind("mes", MES + "/")
    g.bind("onto", MES)

    ont = ontology_nodes[0]
    ont_ref = URIRef(ont["id"])
    g.add((ont_ref, RDF.type, OWL.Ontology))
    ont_label = _props(ont).get("content") or _props(ont).get("rdfs:label")
    if ont_label:
        g.add((ont_ref, RDFS.label, Literal(ont_label)))
    g.add((ont_ref, OWL.versionInfo, Literal("1.0")))

    for cls in classes:
        s = URIRef(cls["id"])
        p = _props(cls)
        g.add((s, RDF.type, OWL.Class))
        if p.get("rdfs:label"):
            g.add((s, RDFS.label, Literal(p["rdfs:label"])))
        if p.get("rdfs:comment"):
            g.add((s, RDFS.comment, Literal(p["rdfs:comment"])))

    for prop in obj_props:
        s = URIRef(prop["id"])
        p = _props(prop)
        g.add((s, RDF.type, OWL.ObjectProperty))
        if p.get("rdfs:label"):
            g.add((s, RDFS.label, Literal(p["rdfs:label"])))
        if p.get("rdfs:comment"):
            g.add((s, RDFS.comment, Literal(p["rdfs:comment"])))
        for target in domains[prop["id"]]:
            g.add((s, RDFS.domain, URIRef(target)))
        for target in ranges[prop["id"]]:
            g.add((s, RDFS.range, URIRef(target)))

    ttl = g.serialize(format="turtle")

    # Round-trip self-check: parse back and compare against the graph.
    back = RDFGraph().parse(data=ttl, format="turtle")
    back_classes = set(back.subjects(RDF.type, OWL.Class))
    back_props = set(back.subjects(RDF.type, OWL.ObjectProperty))
    expected_classes = {URIRef(c["id"]) for c in classes}
    expected_props = {URIRef(p["id"]) for p in obj_props}
    if back_classes != expected_classes:
        print(f"FAIL: class round-trip mismatch: {back_classes ^ expected_classes}")
        return 1
    if back_props != expected_props:
        print(f"FAIL: property round-trip mismatch: {back_props ^ expected_props}")
        return 1
    back_domains = defaultdict(set)
    back_ranges = defaultdict(set)
    for s, _, o in back.triples((None, RDFS.domain, None)):
        back_domains[str(s)].add(str(o))
    for s, _, o in back.triples((None, RDFS.range, None)):
        back_ranges[str(s)].add(str(o))
    if {str(k): v for k, v in domains.items()} != {str(k): v for k, v in back_domains.items()}:
        print("FAIL: domain round-trip mismatch")
        return 1
    if {str(k): v for k, v in ranges.items()} != {str(k): v for k, v in back_ranges.items()}:
        print("FAIL: range round-trip mismatch")
        return 1

    OUT_PATH.write_text(ttl, encoding="utf-8")
    print(
        f"OK: wrote {OUT_PATH.name} — "
        f"{len(ontology_nodes)} ontology header, {len(classes)} classes, "
        f"{len(obj_props)} object properties, "
        f"{sum(len(v) for v in domains.values())} domains, "
        f"{sum(len(v) for v in ranges.values())} ranges; round-trip verified"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
