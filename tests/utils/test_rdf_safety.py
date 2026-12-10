"""Tests for semantica/utils/rdf_safety.py and its library call sites.

rdflib fetches string JSON-LD ``@context``/``@import`` references and
SPARQL ``SERVICE`` endpoints by itself, with no SSRF filtering. The helpers
reject such input before rdflib sees it; these tests cover the helpers and
the library entry points that use them (OntologyIngestor, SPARQLReasoner's
in-memory fallback, JenaStore's local graph), asserting with a local
listener that no outbound request is made.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import rdflib

from semantica.ingest import OntologyIngestor
from semantica.utils.exceptions import ProcessingError, ValidationError
from semantica.utils.rdf_safety import (
    is_jsonld_format,
    reject_remote_jsonld_contexts,
    reject_sparql_service,
)


class _Listener:
    def __init__(self):
        self.requests = []
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                listener.requests.append(self.path)
                body = json.dumps(
                    {"@context": {"name": "http://schema.org/name"}}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/ld+json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = _serve
            do_POST = _serve

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def listener():
    srv = _Listener()
    try:
        yield srv
    finally:
        srv.close()


# ---------------------------------------------------------------------------
# is_jsonld_format
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt", ["json-ld", "application/ld+json"])
def test_is_jsonld_format_recognises_aliases(fmt):
    assert is_jsonld_format(fmt) is True


@pytest.mark.parametrize("fmt", ["turtle", "xml", "nt", None, "", "no-such-format"])
def test_is_jsonld_format_rejects_other_formats(fmt):
    assert is_jsonld_format(fmt) is False


# ---------------------------------------------------------------------------
# reject_remote_jsonld_contexts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "doc",
    [
        {"@context": "http://example.org/ctx"},
        {"@context": "ctx.jsonld"},
        {"@context": "file:///etc/passwd"},
        {"@context": ""},
        {"@context": [{"ex": "http://example.org/"}, "http://example.org/ctx"]},
        {
            "@context": {
                "t": {
                    "@id": "http://example.org/t",
                    "@context": "http://example.org/ctx",
                }
            }
        },
        {
            "@context": {
                "t": {
                    "@id": "http://example.org/t",
                    "@context": ["http://example.org/ctx"],
                }
            }
        },
        {"@context": {"@import": "http://example.org/ctx"}},
        {
            "@graph": [
                {"@id": "http://example.org/a", "@context": "http://example.org/ctx"}
            ]
        },
        [{"@context": "http://example.org/ctx"}],
    ],
)
def test_remote_contexts_rejected(doc):
    with pytest.raises(ValueError):
        reject_remote_jsonld_contexts(json.dumps(doc))
    with pytest.raises(ValueError):
        reject_remote_jsonld_contexts(json.dumps(doc).encode("utf-8"))
    with pytest.raises(ValueError):
        reject_remote_jsonld_contexts(doc)


def test_duplicate_context_key_cannot_mask_remote_reference():
    raw = '{"@context": "http://example.org/ctx", "@context": {}}'
    with pytest.raises(ValueError):
        reject_remote_jsonld_contexts(raw)


@pytest.mark.parametrize(
    "doc",
    [
        {"@context": {"ex": "http://example.org/"}, "@id": "ex:a"},
        {
            "@context": [
                {"ex": "http://example.org/"},
                {"name": "http://schema.org/name"},
            ]
        },
        {
            "@context": {
                "t": {
                    "@id": "http://example.org/t",
                    "@context": {"x": "http://example.org/x"},
                }
            }
        },
        {"@context": None},
        {
            "@id": "http://example.org/a",
            "http://example.org/p": "http://example.org/context",
        },
    ],
)
def test_inline_contexts_allowed(doc):
    reject_remote_jsonld_contexts(json.dumps(doc))
    reject_remote_jsonld_contexts(doc)


def test_invalid_json_fails_closed():
    with pytest.raises(ValueError, match="Invalid JSON-LD"):
        reject_remote_jsonld_contexts(b"{not json")


# ---------------------------------------------------------------------------
# reject_sparql_service
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * WHERE { SERVICE <http://example.org/sparql> { ?s ?p ?o } }",
        "SELECT * WHERE { SERVICE SILENT ?endpoint { ?s ?p ?o } }",
        "ASK { ?a ?b ?c FILTER NOT EXISTS "
        "{ SERVICE <http://example.org/sparql> { ?s ?p ?o } } }",
        "SELECT * WHERE { { SELECT ?s WHERE "
        "{ SERVICE <http://example.org/sparql> { ?s ?p ?o } } } }",
        "INSERT { ?s ?p ?o } WHERE "
        "{ SERVICE <http://example.org/sparql> { ?s ?p ?o } }",
    ],
)
def test_service_rejected(query):
    with pytest.raises(ValueError, match="SERVICE"):
        reject_sparql_service(query)


def test_service_rejected_in_prepared_query():
    from rdflib.plugins.sparql import prepareQuery

    prepared = prepareQuery(
        "SELECT * WHERE { SERVICE <http://example.org/sparql> { ?s ?p ?o } }"
    )
    with pytest.raises(ValueError, match="SERVICE"):
        reject_sparql_service(prepared)


@pytest.mark.parametrize(
    "query",
    [
        "PREFIX ex: <http://example.org/> SELECT * WHERE { ?s ex:service ?o }",
        "SELECT * WHERE { ?s <http://example.org/SERVICE> ?o }",
        'SELECT * WHERE { ?s ?p "SERVICE <http://example.org/> { }" }',
        "SELECT * WHERE { ?s ent:unbound ?o }",
        "DELETE DATA { <http://example.org/a> <http://example.org/b> "
        "<http://example.org/c> }",
        "this is not SPARQL",
    ],
)
def test_non_service_queries_pass(query):
    reject_sparql_service(query)


# ---------------------------------------------------------------------------
# OntologyIngestor
# ---------------------------------------------------------------------------

INLINE_ONTOLOGY = {
    "@context": {
        "owl": "http://www.w3.org/2002/07/owl#",
        "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    },
    "@graph": [
        {
            "@id": "http://example.org/onto",
            "@type": "owl:Ontology",
            "rdfs:label": "Inline",
        },
        {
            "@id": "http://example.org/onto#Thing",
            "@type": "owl:Class",
            "rdfs:label": "Thing",
        },
    ],
}


def _remote_docs(base):
    return [
        {"@context": f"{base}/ctx", "@id": "http://example.org/a", "name": "x"},
        {
            "@context": {
                "ex": "http://example.org/",
                "knows": {"@id": "ex:knows", "@context": f"{base}/scoped"},
            },
            "@id": "http://example.org/a",
            "knows": {"@id": "http://example.org/b", "name": "n"},
        },
        {
            "@context": {"@version": 1.1, "@import": f"{base}/imp"},
            "@id": "http://example.org/a",
            "name": "x",
        },
    ]


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize(
    "suffix,fmt",
    [
        (".jsonld", None),
        (".json", None),
        (".jsonld", "json-ld"),
        (".txt", "json-ld"),
        (".ttl", "application/ld+json"),
        (".jsonld", "not-a-real-format"),
    ],
)
def test_ontology_ingestor_rejects_remote_context(
    tmp_path, listener, index, suffix, fmt
):
    path = tmp_path / f"onto{suffix}"
    path.write_text(json.dumps(_remote_docs(listener.base)[index]), encoding="utf-8")
    with pytest.raises(ProcessingError, match="context|@import"):
        OntologyIngestor().ingest_ontology(path, format=fmt)
    assert listener.requests == []


@pytest.mark.parametrize("suffix,fmt", [(".jsonld", None), (".json", "json-ld")])
def test_ontology_ingestor_accepts_inline_context(tmp_path, listener, suffix, fmt):
    path = tmp_path / f"onto{suffix}"
    path.write_text(json.dumps(INLINE_ONTOLOGY), encoding="utf-8")
    result = OntologyIngestor().ingest_ontology(path, format=fmt)
    assert any(cls["name"] == "Thing" for cls in result.data["classes"])
    assert listener.requests == []


def test_ontology_ingestor_turtle_unaffected(tmp_path):
    path = tmp_path / "onto.ttl"
    path.write_text(
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "<http://example.org/onto#Thing> a owl:Class .\n",
        encoding="utf-8",
    )
    result = OntologyIngestor().ingest_ontology(path)
    assert result.data["classes"]


# ---------------------------------------------------------------------------
# SPARQLReasoner in-memory fallback and JenaStore local graph
# ---------------------------------------------------------------------------


class _TripletOnlyStore:
    def get_triplets(self):
        return [
            SimpleNamespace(subject="urn:alice", predicate="urn:worksAt", object="ACME")
        ]


def test_sparql_reasoner_fallback_rejects_service(listener):
    from semantica.reasoning.sparql_reasoner import SPARQLReasoner

    reasoner = SPARQLReasoner(triplet_store=_TripletOnlyStore(), enable_inference=False)
    with pytest.raises(ValidationError, match="SERVICE"):
        reasoner.execute_query(
            f"SELECT * WHERE {{ SERVICE <{listener.base}/sparql> {{ ?s ?p ?o }} }}"
        )
    assert listener.requests == []


def test_sparql_reasoner_fallback_allows_service_named_iri():
    from semantica.reasoning.sparql_reasoner import SPARQLReasoner

    reasoner = SPARQLReasoner(triplet_store=_TripletOnlyStore(), enable_inference=False)
    result = reasoner.execute_query("SELECT ?s WHERE { ?s <urn:service> ?o }")
    assert result.bindings == []


def test_jena_store_local_graph_rejects_service(listener):
    from semantica.triplet_store.jena_store import JenaStore

    store = JenaStore()
    store.graph = rdflib.Graph()
    with pytest.raises(ValidationError, match="SERVICE"):
        store.execute_sparql(
            f"SELECT * WHERE {{ SERVICE <{listener.base}/sparql> {{ ?s ?p ?o }} }}"
        )
    assert listener.requests == []


def test_jena_store_local_graph_allows_service_named_iri():
    from semantica.triplet_store.jena_store import JenaStore

    store = JenaStore()
    store.graph = rdflib.Graph()
    store.graph.add(
        (
            rdflib.URIRef("http://example.org/a"),
            rdflib.URIRef("http://example.org/service"),
            rdflib.URIRef("http://example.org/b"),
        )
    )
    result = store.execute_sparql(
        "PREFIX ex: <http://example.org/> SELECT ?s WHERE { ?s ex:service ?o }"
    )
    assert result["success"] is True
    assert result["bindings"][0]["s"]["value"] == "http://example.org/a"
