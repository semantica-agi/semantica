"""Policy test: outbound HTTP must go through the SSRF guard.

Almost every SSRF report against Semantica has had the same root cause: a
code path that fetched a URL with a raw HTTP client (``requests.get``,
``urlopen``, ``RobotFileParser.read``, rdflib's own loader, ...) instead of
``semantica.ingest.ssrf.request_with_ssrf_guard``, which validates the
scheme and every resolved IP, pins the connection to the validated IPs, and
re-validates each redirect hop.

This test scans ``semantica/`` for raw outbound-HTTP primitives and fails on
any that is not in ``ALLOWED`` below. If it fails on your change:

* Fetching a URL that a user, a document, a crawled page or an API response
  can influence? Use ``request_with_ssrf_guard`` (see ``semantica/ingest/ssrf.py``).
* Talking only to an endpoint the operator configured (a database server,
  a fixed vendor API)? Add the file to ``ALLOWED`` with a one-line reason a
  reviewer can check.

What this cannot see: libraries that fetch on their own while parsing input
(rdflib loading a JSON-LD ``@context`` or evaluating SPARQL ``SERVICE``).
Untrusted RDF and SPARQL must go through ``semantica.utils.rdf_safety``
before reaching rdflib.
"""

import ast
from pathlib import Path

import pytest

PACKAGE_ROOT = Path(__file__).resolve().parent.parent / "semantica"

# path (relative to semantica/) -> why raw HTTP is acceptable there.
ALLOWED = {
    "ingest/ssrf.py": "the SSRF guard itself",
    "explorer/routes/ontology.py": (
        "ontology URL fetch: _validate_fetch_url checks every resolved IP, "
        "the connection is pinned, and each redirect hop is re-validated"
    ),
    "cli.py": "version check against a fixed api.github.com URL",
    "triplet_store/anzo_store.py": "operator-configured triplet store endpoint",
    "triplet_store/blazegraph_store.py": "operator-configured triplet store endpoint",
    "triplet_store/rdf4j_store.py": "operator-configured triplet store endpoint",
}

_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "request", "send"}
_HTTPX_CALLS = _HTTP_METHODS | {"Client", "AsyncClient", "stream"}


def _receiver_text(node: ast.AST) -> str:
    return ast.unparse(node)


def _is_url_literal(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and node.value.lower().startswith(("http://", "https://", "ftp://"))
    )


def _robots_parser_names(tree: ast.AST) -> set:
    """Names bound to ``RobotFileParser(...)`` anywhere in *tree*."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            ctor = node.value.func
            ctor_name = ctor.id if isinstance(ctor, ast.Name) else getattr(ctor, "attr", None)
            if ctor_name == "RobotFileParser":
                names.update(_receiver_text(t) for t in node.targets)
    return names


def _violation(call: ast.Call, robots_parsers: "set | None" = None) -> "str | None":
    """Return a description if *call* is a raw outbound-HTTP primitive."""
    func = call.func
    if isinstance(func, ast.Name):
        if func.id == "urlopen":
            return "urlopen()"
        if func.id == "RobotFileParser" and (call.args or call.keywords):
            return "RobotFileParser(url) (fetches with urllib on .read())"
        return None
    if not isinstance(func, ast.Attribute):
        return None

    attr = func.attr
    receiver = _receiver_text(func.value)

    if attr == "urlopen":
        return f"{receiver}.urlopen()"
    if receiver == "requests" and attr in _HTTP_METHODS:
        return f"requests.{attr}()"
    if receiver == "httpx" and attr in _HTTPX_CALLS:
        return f"httpx.{attr}()"
    if receiver == "aiohttp" and attr == "ClientSession":
        return "aiohttp.ClientSession()"
    if attr == "read" and not call.args and receiver in (robots_parsers or ()):
        return f"{receiver}.read() (RobotFileParser fetches with urllib)"
    # Only the object the method is called on counts: ``self.session.get``
    # and ``http_session.request`` are HTTP calls, ``session.graph.nodes.get``
    # (a GraphSession's dict) is not.
    if attr in _HTTP_METHODS and "session" in receiver.rsplit(".", 1)[-1].lower():
        return f"{receiver}.{attr}()"
    if attr == "parse" and (
        any(kw.arg == "location" for kw in call.keywords)
        or any(kw.arg == "source" and _is_url_literal(kw.value) for kw in call.keywords)
        or (call.args and _is_url_literal(call.args[0]))
    ):
        return f"{receiver}.parse(<url>) (rdflib fetches with urllib)"
    return None


def _scan(path: Path) -> list:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    return _findings_in(tree)


def _findings_in(tree: ast.AST) -> list:
    robots_parsers = _robots_parser_names(tree)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            what = _violation(node, robots_parsers)
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Attribute):
            # ``fetch = self.session.get`` / ``get = requests.get`` followed
            # by ``fetch(url)`` would otherwise hide the call from the check.
            what = _violation(ast.Call(func=node.value, args=[], keywords=[]))
            if what:
                what = f"alias of {what}"
        else:
            continue
        if what:
            found.append((node.lineno, what))
    return found


def _all_findings() -> dict:
    findings = {}
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        rel = path.relative_to(PACKAGE_ROOT).as_posix()
        hits = _scan(path)
        if hits:
            findings[rel] = hits
    return findings


def test_outbound_http_goes_through_ssrf_guard():
    offenders = {
        rel: hits for rel, hits in _all_findings().items() if rel not in ALLOWED
    }
    if offenders:
        lines = [
            f"  semantica/{rel}:{lineno}: {what}"
            for rel, hits in offenders.items()
            for lineno, what in hits
        ]
        pytest.fail(
            "Raw outbound HTTP outside the SSRF guard:\n"
            + "\n".join(lines)
            + "\n\nUse semantica.ingest.ssrf.request_with_ssrf_guard, or add the "
            "file to ALLOWED in tests/test_outbound_fetch_policy.py with a reason "
            "(only for operator-configured endpoints)."
        )


@pytest.mark.parametrize("rel", sorted(ALLOWED))
def test_allowlist_entries_are_still_needed(rel):
    # Keeps ALLOWED from rotting: an entry whose file no longer makes raw
    # requests (or no longer exists) should be removed, not left as a
    # standing exemption for future code in that file.
    path = PACKAGE_ROOT / rel
    assert path.exists(), f"ALLOWED lists semantica/{rel}, which no longer exists"
    assert _scan(path), (
        f"semantica/{rel} no longer makes raw outbound requests; remove it from ALLOWED"
    )


@pytest.mark.parametrize(
    "source",
    [
        "import requests\nrequests.get(url)",
        "requests.post(url, data=d)",
        "from urllib.request import urlopen\nurlopen(url)",
        "urllib.request.urlopen(url, timeout=5)",
        "self.session.get(url)",
        "http_session.request('GET', url)",
        "httpx.get(url)",
        "httpx.AsyncClient()",
        "aiohttp.ClientSession()",
        "RobotFileParser(url)",
        "g.parse(location=url)",
        "g.parse('https://example.org/onto.ttl')",
        "g.parse(source='http://example.org/x.rdf')",
        "requester = active_session.request\nrequester('GET', url)",
        "fetch = requests.get",
    ],
)
def test_detector_flags_raw_http(source):
    assert _findings_in(ast.parse(source))


def test_detector_flags_robots_parser_read():
    tree = ast.parse("rp = RobotFileParser()\nrp.set_url(u)\nrp.read()")
    parsers = _robots_parser_names(tree)
    assert [
        n.lineno for n in ast.walk(tree)
        if isinstance(n, ast.Call) and _violation(n, parsers)
    ] == [3]


@pytest.mark.parametrize(
    "source",
    [
        "request_with_ssrf_guard(url, session=self.session)",
        "requests.Session()",
        "RobotFileParser()",
        "rp = RobotFileParser()\nrp.set_url(u)\nrp.parse(lines)",
        "f.read()",
        "session.graph.nodes.get(node_id)",
        "parser.parse(text.splitlines())",
        "g.parse(data=payload, format='turtle')",
        "g.parse(source=local_path)",
        "config.get('timeout')",
        "cache.get(key)",
        "lookup = session.graph.nodes.get",
    ],
)
def test_detector_ignores_safe_calls(source):
    assert not _findings_in(ast.parse(source))


def test_ohi_download_target_is_refused_when_it_points_at_loopback():
    """The guard behind the OHI download must reject non-public addresses.

    ``OhiIngestor`` hands the artifact URL to ``ohi``'s catalog client, which
    opens the connection itself, so the scan above cannot see the fetch. The
    compensating control is ``validate_url_for_request`` on that URL. An
    earlier version of this test only looked for the call site by name, which
    still passed once the guard stopped rejecting anything useful, so this
    pins what the guard does instead.
    """
    from semantica.ingest.ssrf import validate_url_for_request
    from semantica.utils.exceptions import ValidationError

    with pytest.raises(ValidationError):
        validate_url_for_request("http://127.0.0.1:8080/artifact.bin")


def test_ohi_sdk_reports_a_redirect_instead_of_following_it(monkeypatch):
    """Pins the assumption that lets one check cover the whole download.

    ``_read_payload`` validates a single URL because ohi-sdk 0.18.7 installs a
    ``_NoRedirect`` handler: a 3xx becomes an error the client reports rather
    than a hop it follows. If an upgrade starts following redirects, the
    second request below succeeds and this test fails, which points back at
    the comment in ``ohi_ingestor.py`` that has to change with it.

    urllib reads the proxy environment on every call, so a machine that sets
    ``http_proxy`` and not ``no_proxy`` would send this request to the proxy
    and fail with a connection error instead of a 302. Bypass loopback for
    both spellings, and assert the local server was the one that answered, so
    a proxy cannot make this test pass or fail for the wrong reason.
    """
    ohi = pytest.importorskip("ohi")
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    seen = []

    class OfferARedirect(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path.startswith("/artifact"):
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
                return
            body = b'{"served": "after a redirect"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), OfferARedirect)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/artifact.bin"
        with pytest.raises(ohi.CatalogException) as failure:
            ohi.CatalogClient().get(url)
        assert seen == ["/artifact.bin"], seen
        assert "302" in str(failure.value)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_read_payload_calls_the_guard_before_the_client_downloads(monkeypatch):
    """Pin the call site, not only the guard.

    The two tests above show that the guard refuses loopback and that ohi-sdk
    0.18.7 reports a 302 instead of following it. Neither notices if
    ``_read_payload`` stops calling the guard, so deleting that line leaves
    both green. This drives the real method with a client the ingestor owns
    and checks the guard runs before anything is downloaded.
    """
    from semantica.ingest import ohi_ingestor as module
    from semantica.utils.exceptions import ValidationError

    downloaded = []

    class RecordingClient:
        def __init__(self, _config=None):
            pass

        def get(self, url):
            downloaded.append(url)
            return b"<rdf:RDF/>"

    monkeypatch.setattr(module, "OHI_AVAILABLE", True)
    monkeypatch.setattr(module, "CatalogClient", RecordingClient)

    ingestor = module.OhiIngestor()
    assert ingestor._owns_client is True

    with pytest.raises(ValidationError):
        ingestor._read_payload("https://127.0.0.1/artifact.bin")
    assert downloaded == []
