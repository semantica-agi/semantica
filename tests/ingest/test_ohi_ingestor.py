"""Tests for the OHI catalog ingestor.

The catalog itself is replaced by a fake client so the tests do not touch the
network. The fake returns the same attribute surface the SDK models expose.
The one real-catalog test lives in ``tests/test_ohi_network.py`` and is
opt-in, matching the standards catalog network check.
"""

import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import semantica.ingest as ingest_package
from semantica.ingest import ohi_ingestor as ohi_ingestor_module
from semantica.ingest import ssrf as ssrf_module
from semantica.ingest.ohi_ingestor import OhiIngestor
from semantica.utils.exceptions import ProcessingError, ValidationError

TTL_PAYLOAD = b"""\
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix ex: <http://example.org/> .

<http://example.org/dog> a owl:Ontology ;
    rdfs:label "Dog Ontology" .

ex:Dog a owl:Class ;
    rdfs:label "Dog" .

ex:hasOwner a owl:ObjectProperty .
"""

XML_PAYLOAD = b"""\
<?xml version="1.0"?>
<rdf:RDF
    xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
    xmlns:owl="http://www.w3.org/2002/07/owl#"
    xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
    xmlns:ex="http://example.org/">
  <owl:Ontology rdf:about="http://example.org/dog">
    <rdfs:label>Dog Ontology</rdfs:label>
  </owl:Ontology>
  <owl:Class rdf:about="http://example.org/Dog">
    <rdfs:label>Dog</rdfs:label>
  </owl:Class>
  <owl:ObjectProperty rdf:about="http://example.org/hasOwner"/>
</rdf:RDF>
"""

ARTIFACT_URL = "https://api.ohi.dev/files/packages/w3c/prov-o/2013/prov-o.ttl"

RELATIVE_TTL_PAYLOAD = b"""\
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

<#Dog> a owl:Class ;
    rdfs:label "Dog" .

<Dog> rdfs:subClassOf <#Animal> .
"""

RELATIVE_XML_PAYLOAD = b"""\
<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:owl="http://www.w3.org/2002/07/owl#">
  <owl:Class rdf:about="#Dog"/>
  <owl:Class rdf:about="Cat"/>
</rdf:RDF>
"""

UNLABELED_TTL_PAYLOAD = b"""\
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix ex: <http://example.org/> .

<http://example.org/dog> a owl:Ontology .
ex:Dog a owl:Class .
"""


def artifact(
    payload=TTL_PAYLOAD,
    *,
    url=ARTIFACT_URL,
    format="owl-turtle",
    sha256=None,
    size_bytes=None,
):
    return SimpleNamespace(
        format=format,
        origin="UPSTREAM",
        roots=[url],
        url=url,
        sha256=sha256 or hashlib.sha256(payload).hexdigest(),
        size_bytes=len(payload) if size_bytes is None else size_bytes,
    )


def publication(artifacts=None):
    return SimpleNamespace(
        base_url="https://api.ohi.dev/files/packages/w3c/prov-o/2013/",
        namespace="w3c",
        name="prov-o",
        version="2013",
        title="PROV Ontology",
        description="An ontology for provenance.",
        published_at=datetime(2013, 4, 30, tzinfo=timezone.utc),
        licenses=["W3C"],
        keywords=["provenance"],
        original_sources=["https://www.w3.org/TR/prov-o/"],
        dependencies=[
            SimpleNamespace(base_url="https://api.ohi.dev/files/packages/w3c/rdf/1.1/")
        ],
        artifacts=artifacts if artifacts is not None else [artifact()],
    )


def search_hit():
    return SimpleNamespace(
        namespace="w3c",
        name="prov-o",
        version="2013",
        title="PROV Ontology",
        description="An ontology for provenance.",
        base_url="https://api.ohi.dev/files/packages/w3c/prov-o/2013/",
        formats=["owl-turtle", "owl-rdfxml"],
        licenses=["W3C"],
        keywords=["provenance"],
        published_at=datetime(2013, 4, 30, tzinfo=timezone.utc),
    )


class FakeCatalogClient:
    def __init__(self, pub=None, payload=TTL_PAYLOAD, hits=()):
        self.pub = pub if pub is not None else publication()
        self.payload = payload
        self.hits = list(hits)
        self.search_requests = []
        self.inspected = []
        self.fetched = []
        self.search_error = None
        self.inspect_error = None
        self.get_error = None

    def search(self, request):
        self.search_requests.append(request)
        if self.search_error is not None:
            raise self.search_error
        return SimpleNamespace(hits=self.hits)

    def inspect(self, reference):
        self.inspected.append(reference)
        if self.inspect_error is not None:
            raise self.inspect_error
        return self.pub

    def get(self, url):
        self.fetched.append(url)
        if self.get_error is not None:
            raise self.get_error
        return self.payload


def test_ohi_ingestor_is_a_public_package_export():
    assert "OhiIngestor" in ingest_package.__all__
    assert getattr(ingest_package, "OhiIngestor") is OhiIngestor


def test_search_returns_references_and_catalog_metadata():
    client = FakeCatalogClient(hits=[search_hit()])
    ingestor = OhiIngestor(client=client)

    hits = ingestor.search("provenance", limit=3, page=2)

    assert hits == [
        {
            "reference": "w3c/prov-o@2013",
            "namespace": "w3c",
            "name": "prov-o",
            "version": "2013",
            "title": "PROV Ontology",
            "description": "An ontology for provenance.",
            "base_url": "https://api.ohi.dev/files/packages/w3c/prov-o/2013/",
            "formats": ["owl-turtle", "owl-rdfxml"],
            "licenses": ["W3C"],
            "keywords": ["provenance"],
            "published_at": "2013-04-30T00:00:00+00:00",
        }
    ]
    request = client.search_requests[0]
    assert request.q == "provenance"
    assert request.per_page == 3
    assert request.page == 2
    assert request.all_releases is False


@pytest.mark.parametrize("query", ["", "   "])
def test_search_rejects_empty_query(query):
    with pytest.raises(ValidationError, match="query must be a non-empty"):
        OhiIngestor(client=FakeCatalogClient()).search(query)


@pytest.mark.parametrize("limit", [0, 251])
def test_search_rejects_out_of_range_limit(limit):
    with pytest.raises(ValidationError, match="limit must be between"):
        OhiIngestor(client=FakeCatalogClient()).search("prov", limit=limit)


def test_ingest_verifies_and_parses_the_artifact():
    client = FakeCatalogClient()
    ingestor = OhiIngestor(client=client)

    ontology = ingestor.ingest_ontology("w3c/prov-o@2013")

    assert client.inspected == ["w3c/prov-o@2013"]
    assert client.fetched == [ARTIFACT_URL]
    assert ontology.source_path == ARTIFACT_URL
    assert ontology.metadata["source_path"] == ARTIFACT_URL
    assert ontology.data["metadata"]["source_path"] == ARTIFACT_URL
    assert ontology.format == "turtle"
    assert ontology.data["name"] == "Dog Ontology"
    assert [cls["name"] for cls in ontology.data["classes"]] == ["Dog"]
    assert ontology.data["properties"][0]["name"] == "hasOwner"

    ohi = ontology.metadata["ohi"]
    assert ohi["reference"] == "w3c/prov-o@2013"
    assert ohi["title"] == "PROV Ontology"
    assert ohi["dependencies"] == ["https://api.ohi.dev/files/packages/w3c/rdf/1.1/"]
    assert ohi["artifact"] == {
        "format": "owl-turtle",
        "rdf_format": "turtle",
        "origin": "UPSTREAM",
        "url": ARTIFACT_URL,
        "sha256": hashlib.sha256(TTL_PAYLOAD).hexdigest(),
        "size_bytes": len(TTL_PAYLOAD),
    }


def test_ingest_can_select_the_rdfxml_artifact():
    rdfxml = artifact(
        XML_PAYLOAD,
        url="https://api.ohi.dev/files/packages/w3c/prov-o/2013/prov-o.owl",
        format="owl-rdfxml",
    )
    client = FakeCatalogClient(
        pub=publication([artifact(), rdfxml]), payload=XML_PAYLOAD
    )
    ingestor = OhiIngestor(client=client)

    ontology = ingestor.ingest_ontology("w3c/prov-o@2013", format="owl-rdfxml")

    assert ontology.format == "xml"
    assert client.fetched == [rdfxml.url]
    assert ontology.metadata["ohi"]["artifact"]["format"] == "owl-rdfxml"
    assert [cls["name"] for cls in ontology.data["classes"]] == ["Dog"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/prov-o.ttl",
        "http://api.ohi.dev/files/packages/w3c/prov-o/2013/prov-o.ttl",
        "https://user:pass@api.ohi.dev/files/packages/w3c/prov-o/2013/prov-o.ttl",
        "https://api.ohi.dev:8443/files/packages/w3c/prov-o/2013/prov-o.ttl",
    ],
)
def test_ingest_rejects_artifact_urls_outside_https_api_ohi_dev(url):
    client = FakeCatalogClient(pub=publication([artifact(url=url)]))
    ingestor = OhiIngestor(client=client)

    with pytest.raises(ValidationError, match="HTTPS URL on api.ohi.dev"):
        ingestor.ingest_ontology("w3c/prov-o@2013")

    assert client.fetched == []


def test_an_injected_client_does_not_resolve_the_catalog_host(monkeypatch):
    # A caller that passes a client owns its transport, and tests must stay
    # offline, so the guard must not resolve DNS on that path.
    def _unexpected(hostname):
        raise AssertionError(f"injected clients must not resolve {hostname!r}")

    monkeypatch.setattr(ssrf_module, "_hostname_resolves_to_blocked", _unexpected)
    ingestor = OhiIngestor(client=FakeCatalogClient())

    ontology = ingestor.ingest_ontology("w3c/prov-o@2013")

    assert [cls["name"] for cls in ontology.data["classes"]] == ["Dog"]


def _ingestor_owning_its_client(monkeypatch, client):
    """Build the ingestor a caller with no injected client gets."""
    monkeypatch.setattr(ohi_ingestor_module, "OHI_AVAILABLE", True)
    monkeypatch.setattr(
        ohi_ingestor_module, "CatalogClient", lambda config=None: client
    )
    return OhiIngestor()


def test_a_catalog_owned_client_refuses_a_host_resolving_to_private_space(monkeypatch):
    client = FakeCatalogClient()
    ingestor = _ingestor_owning_its_client(monkeypatch, client)
    monkeypatch.setattr(
        ssrf_module, "_hostname_resolves_to_blocked", lambda hostname: True
    )

    with pytest.raises(ValidationError, match="blocked"):
        ingestor.ingest_ontology("w3c/prov-o@2013")

    assert client.fetched == []


def test_a_catalog_owned_client_downloads_from_a_public_host(monkeypatch):
    client = FakeCatalogClient()
    ingestor = _ingestor_owning_its_client(monkeypatch, client)
    monkeypatch.setattr(
        ssrf_module, "_hostname_resolves_to_blocked", lambda hostname: False
    )

    ontology = ingestor.ingest_ontology("w3c/prov-o@2013")

    assert client.fetched == [ARTIFACT_URL]
    assert [cls["name"] for cls in ontology.data["classes"]] == ["Dog"]


def test_ingest_rejects_a_size_mismatch_before_parsing():
    client = FakeCatalogClient(
        pub=publication([artifact(size_bytes=len(TTL_PAYLOAD) + 1)])
    )
    ingestor = OhiIngestor(client=client)

    with pytest.raises(ValidationError, match="size mismatch"):
        ingestor.ingest_ontology("w3c/prov-o@2013")


def test_ingest_rejects_a_sha256_mismatch_before_parsing():
    client = FakeCatalogClient(pub=publication([artifact(sha256="0" * 64)]))
    ingestor = OhiIngestor(client=client)

    with pytest.raises(ValidationError, match="SHA-256 mismatch"):
        ingestor.ingest_ontology("w3c/prov-o@2013")


def test_ingest_rejects_an_unsupported_requested_format():
    ingestor = OhiIngestor(client=FakeCatalogClient())

    with pytest.raises(ValidationError, match="Unsupported OHI artifact format"):
        ingestor.ingest_ontology("w3c/prov-o@2013", format="linkml-yaml")


def test_ingest_rejects_a_publication_without_a_supported_artifact():
    linkml = artifact(b"id: https://example.org/dog\n", format="linkml-yaml")
    client = FakeCatalogClient(pub=publication([linkml]))

    with pytest.raises(ValidationError, match="no supported RDF artifact"):
        OhiIngestor(client=client).ingest_ontology("w3c/prov-o@2013")


@pytest.mark.parametrize(
    "reference",
    [
        "",
        "prov-o",
        "w3c/prov-o@",
        "w3c/prov-o@2013/extra",
        "https://api.ohi.dev/files/packages/w3c/prov-o/2013/",
    ],
)
def test_ingest_rejects_invalid_references(reference):
    with pytest.raises(ValidationError, match="OHI reference must look like"):
        OhiIngestor(client=FakeCatalogClient()).ingest_ontology(reference)


def test_ingest_reports_a_missing_sdk_with_the_extra_name(monkeypatch):
    monkeypatch.setattr(ohi_ingestor_module, "OHI_AVAILABLE", False)

    with pytest.raises(ImportError, match="semantica\\[ingest-ohi\\]"):
        OhiIngestor()


def test_catalog_404_is_a_validation_error():
    ohi = pytest.importorskip("ohi")
    client = FakeCatalogClient()
    client.inspect_error = ohi.CatalogException(
        ohi.CatalogError(
            code=ohi.CatalogErrorCode.HTTP_ERROR,
            message="HTTP status 404",
            operation=ohi.CatalogOperation.INSPECT,
            status=404,
        )
    )

    with pytest.raises(ValidationError, match="HTTP_ERROR"):
        OhiIngestor(client=client).ingest_ontology("w3c/unknown@1.0")


def test_catalog_server_error_is_a_processing_error():
    ohi = pytest.importorskip("ohi")
    client = FakeCatalogClient()
    client.get_error = ohi.CatalogException(
        ohi.CatalogError(
            code=ohi.CatalogErrorCode.HTTP_ERROR,
            message="HTTP status 500",
            operation=ohi.CatalogOperation.GET,
            status=500,
        )
    )

    with pytest.raises(ProcessingError, match="HTTP_ERROR"):
        OhiIngestor(client=client).ingest_ontology("w3c/prov-o@2013")


def test_catalog_search_error_is_a_processing_error():
    ohi = pytest.importorskip("ohi")
    client = FakeCatalogClient()
    client.search_error = ohi.CatalogException(
        ohi.CatalogError(
            code=ohi.CatalogErrorCode.HTTP_ERROR,
            message="HTTP status 500",
            operation=ohi.CatalogOperation.SEARCH,
            status=500,
        )
    )

    with pytest.raises(ProcessingError, match="HTTP_ERROR"):
        OhiIngestor(client=client).search("provenance")


def test_relative_ttl_identifiers_resolve_against_the_artifact_url():
    client = FakeCatalogClient(
        pub=publication([artifact(RELATIVE_TTL_PAYLOAD)]),
        payload=RELATIVE_TTL_PAYLOAD,
    )

    ontology = OhiIngestor(client=client).ingest_ontology("w3c/prov-o@2013")

    assert [cls["uri"] for cls in ontology.data["classes"]] == [f"{ARTIFACT_URL}#Dog"]


def test_relative_rdfxml_identifiers_resolve_against_the_artifact_url():
    url = "https://api.ohi.dev/files/packages/w3c/prov-o/2013/prov-o.owl"
    rdfxml = artifact(RELATIVE_XML_PAYLOAD, url=url, format="owl-rdfxml")
    client = FakeCatalogClient(pub=publication([rdfxml]), payload=RELATIVE_XML_PAYLOAD)

    ontology = OhiIngestor(client=client).ingest_ontology(
        "w3c/prov-o@2013", format="owl-rdfxml"
    )

    assert sorted(cls["uri"] for cls in ontology.data["classes"]) == sorted(
        [f"{url}#Dog", "https://api.ohi.dev/files/packages/w3c/prov-o/2013/Cat"]
    )


def test_unlabeled_ontology_falls_back_to_the_catalog_title():
    client = FakeCatalogClient(
        pub=publication([artifact(UNLABELED_TTL_PAYLOAD)]),
        payload=UNLABELED_TTL_PAYLOAD,
    )

    ontology = OhiIngestor(client=client).ingest_ontology("w3c/prov-o@2013")

    assert ontology.data["name"] == "PROV Ontology"


def test_search_works_with_an_injected_client_without_the_sdk(monkeypatch):
    monkeypatch.setattr(ohi_ingestor_module, "SearchRequest", None)
    client = FakeCatalogClient(hits=[search_hit()])

    hits = OhiIngestor(client=client).search("prov", limit=3, page=2, all_releases=True)

    request = client.search_requests[0]
    assert (request.q, request.per_page, request.page, request.all_releases) == (
        "prov",
        3,
        2,
        True,
    )
    assert hits[0]["reference"] == "w3c/prov-o@2013"


def test_declared_size_above_the_limit_is_rejected_before_download():
    client = FakeCatalogClient()
    ingestor = OhiIngestor(client=client, config={"max_artifact_bytes": 10})

    with pytest.raises(ValidationError, match="max_artifact_bytes limit"):
        ingestor.ingest_ontology("w3c/prov-o@2013")

    assert client.fetched == []


def test_payload_above_the_limit_is_rejected_after_download():
    # The catalog declares a small size, so the pre-download check passes, but
    # the response is larger than the configured cap.
    client = FakeCatalogClient(pub=publication([artifact(size_bytes=5)]))
    ingestor = OhiIngestor(client=client, config={"max_artifact_bytes": 10})

    with pytest.raises(ValidationError, match="max_artifact_bytes limit"):
        ingestor.ingest_ontology("w3c/prov-o@2013")


def test_streamed_payloads_are_read_within_the_limit():
    client = FakeCatalogClient(payload=iter([TTL_PAYLOAD[:64], TTL_PAYLOAD[64:]]))

    ontology = OhiIngestor(client=client).ingest_ontology("w3c/prov-o@2013")

    assert ontology.format == "turtle"
    assert ontology.source_path == ARTIFACT_URL


def test_streamed_payload_above_the_limit_is_rejected():
    client = FakeCatalogClient(
        pub=publication([artifact(size_bytes=5)]),
        payload=iter([b"123456", b"78901"]),
    )
    ingestor = OhiIngestor(client=client, config={"max_artifact_bytes": 10})

    with pytest.raises(ValidationError, match="max_artifact_bytes limit"):
        ingestor.ingest_ontology("w3c/prov-o@2013")


@pytest.mark.parametrize("value", [0, -1, "many", 1.5])
def test_max_artifact_bytes_must_be_a_positive_integer(value):
    with pytest.raises(ValidationError, match="max_artifact_bytes"):
        OhiIngestor(client=FakeCatalogClient(), config={"max_artifact_bytes": value})
