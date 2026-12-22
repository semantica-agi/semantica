"""Regression tests: Explorer routes must not let rdflib fetch remote resources.

rdflib's JSON-LD parser dereferences string ``@context`` values (top-level,
inside lists and inside scoped term definitions) and ``@import`` by itself,
and its SPARQL engine evaluates ``SERVICE <iri>`` by sending a request to
that IRI. Neither goes through the Explorer's SSRF-checked fetcher. These
tests run a local HTTP listener, point every such reference at it, and assert
that the routes reject the input *and* that the listener never sees a request.
"""

import json
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

# fastapi ships in the optional `explorer` extra, not in `dev`, so this module
# must skip rather than fail collection when it is absent.
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from semantica.context.context_graph import ContextGraph  # noqa: E402
from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402


class _Listener:
    def __init__(self):
        self.requests = []
        listener = self

        class Handler(BaseHTTPRequestHandler):
            def _serve(self):
                listener.requests.append(self.path)
                if self.path.startswith("/sparql"):
                    body = json.dumps(
                        {"head": {"vars": ["s"]}, "results": {"bindings": []}}
                    ).encode()
                    ctype = "application/sparql-results+json"
                else:
                    body = json.dumps(
                        {"@context": {"name": "http://schema.org/name"}}
                    ).encode()
                    ctype = "application/ld+json"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = _serve
            do_POST = _serve

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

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


def test_listener_records_requests(listener):
    """Sanity check: the listener does see requests, so the 'no request'
    assertions below are meaningful."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    opener.open(f"{listener.base}/probe", timeout=5).read()
    assert listener.requests == ["/probe"]


def _remote_context_docs(base):
    return {
        "string": {
            "@context": f"{base}/ctx",
            "@id": "http://example.org/a",
            "name": "x",
        },
        "list": {
            "@context": [{"ex": "http://example.org/"}, f"{base}/ctx"],
            "@id": "http://example.org/a",
            "name": "x",
        },
        "relative": {
            "@context": "ctx.jsonld",
            "@id": "http://example.org/a",
            "name": "x",
        },
        "nested_term_definition": {
            "@context": {
                "ex": "http://example.org/",
                "knows": {"@id": "ex:knows", "@context": f"{base}/scoped"},
            },
            "@id": "http://example.org/a",
            "knows": {"@id": "http://example.org/b", "name": "n"},
        },
        "embedded_node": {
            "@context": {"ex": "http://example.org/"},
            "@graph": [{"@id": "ex:a", "@context": f"{base}/ctx", "name": "x"}],
        },
        "import": {
            "@context": {"@version": 1.1, "@import": f"{base}/imp"},
            "@id": "http://example.org/a",
            "name": "x",
        },
    }


_CASES = [
    "string",
    "list",
    "relative",
    "nested_term_definition",
    "embedded_node",
    "import",
]

INLINE_ONTOLOGY = json.dumps(
    {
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
)

INLINE_SKOS = json.dumps(
    {
        "@context": {"skos": "http://www.w3.org/2004/02/skos/core#"},
        "@graph": [
            {
                "@id": "http://example.org/S",
                "@type": "skos:ConceptScheme",
                "skos:prefLabel": "Scheme",
            },
            {
                "@id": "http://example.org/A",
                "@type": "skos:Concept",
                "skos:prefLabel": "Alpha",
                "skos:inScheme": {"@id": "http://example.org/S"},
            },
        ],
    }
)


@pytest.fixture
def client():
    app = create_app(session=GraphSession(ContextGraph(advanced_analytics=False)))
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# /api/ontology/preview and /api/ontology/load
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", _CASES)
@pytest.mark.parametrize("fmt", [None, "json-ld", "application/ld+json"])
def test_preview_rejects_remote_jsonld_context(client, listener, case, fmt):
    doc = json.dumps(_remote_context_docs(listener.base)[case])
    body = {"content": doc}
    if fmt:
        body["format"] = fmt
    resp = client.post("/api/ontology/preview", json=body)
    assert resp.status_code == 422, resp.text
    assert "context" in resp.text.lower() or "@import" in resp.text
    assert listener.requests == []


@pytest.mark.parametrize("case", _CASES)
def test_load_rejects_remote_jsonld_context(client, listener, case):
    doc = json.dumps(_remote_context_docs(listener.base)[case])
    resp = client.post("/api/ontology/load", json={"content": doc})
    assert resp.status_code == 422, resp.text
    assert listener.requests == []
    assert client.get("/api/ontology/registry").json() == []


def test_preview_accepts_inline_jsonld_context(client, listener):
    resp = client.post("/api/ontology/preview", json={"content": INLINE_ONTOLOGY})
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["format"] == "json-ld"
    assert payload["estimated_triples"] > 0
    assert listener.requests == []


def test_load_accepts_inline_jsonld_context(client, listener):
    resp = client.post("/api/ontology/load", json={"content": INLINE_ONTOLOGY})
    assert resp.status_code == 200, resp.text
    assert resp.json()["nodes_added"] > 0
    assert listener.requests == []


# ---------------------------------------------------------------------------
# /api/vocabulary/import
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", _CASES)
def test_vocabulary_import_file_rejects_remote_jsonld_context(client, listener, case):
    doc = json.dumps(_remote_context_docs(listener.base)[case]).encode()
    resp = client.post(
        "/api/vocabulary/import",
        files={"file": ("vocab.jsonld", doc, "application/ld+json")},
    )
    assert resp.status_code == 422, resp.text
    assert listener.requests == []


@pytest.mark.parametrize("fmt", ["json-ld", "application/ld+json"])
def test_vocabulary_import_text_rejects_remote_jsonld_context(client, listener, fmt):
    doc = json.dumps(_remote_context_docs(listener.base)["string"])
    resp = client.post("/api/vocabulary/import", data={"text": doc, "format": fmt})
    assert resp.status_code == 422, resp.text
    assert listener.requests == []


def test_vocabulary_import_accepts_inline_jsonld_context(client, listener):
    resp = client.post(
        "/api/vocabulary/import",
        files={"file": ("vocab.jsonld", INLINE_SKOS.encode(), "application/ld+json")},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["nodes_added"] == 2
    assert listener.requests == []


# ---------------------------------------------------------------------------
# /api/sparql
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "template",
    [
        "SELECT * WHERE {{ SERVICE <{base}/sparql> {{ ?s ?p ?o }} }}",
        "SELECT * WHERE {{ SERVICE SILENT <{base}/sparql> {{ ?s ?p ?o }} }}",
        "select * where {{ service <{base}/sparql> {{ ?s ?p ?o }} }}",
        "SELECT * WHERE {{ ?x ?y ?z FILTER EXISTS "
        "{{ SERVICE <{base}/sparql> {{ ?s ?p ?o }} }} }}",
        "SELECT * WHERE {{ {{ SELECT ?s WHERE "
        "{{ SERVICE <{base}/sparql> {{ ?s ?p ?o }} }} }} }}",
        "PREFIX r: <{base}/> ASK {{ SERVICE r:sparql {{ ?s ?p ?o }} }}",
        "CONSTRUCT {{ ?s ?p ?o }} WHERE {{ SERVICE <{base}/sparql> {{ ?s ?p ?o }} }}",
    ],
)
def test_sparql_service_is_rejected_without_outbound_request(
    client, listener, template
):
    query = template.format(base=listener.base)
    resp = client.post("/api/sparql", json={"query": query})
    assert (
        resp.status_code == 200
    ), "rejection is a normal 200 response with an error field"
    payload = resp.json()
    assert payload["error"] is not None
    assert "SERVICE" in payload["error"]
    assert payload["rows"] == []
    assert listener.requests == []


def test_sparql_iri_named_service_still_works(client, listener):
    query = (
        "PREFIX ex: <http://example.org/> "
        "SELECT ?s WHERE { ?s ex:service ?o . "
        "OPTIONAL { ?s <http://example.org/SERVICE> ?x } }"
    )
    resp = client.post("/api/sparql", json={"query": query})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["error"] is None
    assert payload["columns"] == ["s"]
    assert listener.requests == []


def test_sparql_service_in_string_literal_still_works(client, listener):
    query = 'SELECT ?s WHERE { ?s ?p "SERVICE <http://127.0.0.1/> { }" }'
    resp = client.post("/api/sparql", json={"query": query})
    assert resp.status_code == 200
    assert resp.json()["error"] is None
    assert listener.requests == []
