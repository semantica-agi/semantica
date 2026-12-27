"""Opt-in network check against the live OHI catalog.

Source-file reachability in the standards catalog is opt-in for the same
reason: the fork/CI sandbox is offline, so this test only runs when the
caller sets ``SEMANTICA_TEST_OHI_NETWORK=1``.
"""

import os

import pytest

from semantica.ingest import OhiIngestor


@pytest.mark.skipif(
    not os.environ.get("SEMANTICA_TEST_OHI_NETWORK"),
    reason="network check; set SEMANTICA_TEST_OHI_NETWORK=1 to run it",
)
def test_live_catalog_release_is_verified_and_parsed():
    pytest.importorskip("ohi")

    ingestor = OhiIngestor()
    hits = ingestor.search("provenance", limit=1)
    assert hits
    assert "@" in hits[0]["reference"]

    ontology = ingestor.ingest_ontology("w3c/prov-o@2013")

    assert ontology.source_path.startswith("https://api.ohi.dev/")
    assert ontology.data["classes"]
    assert len(ontology.metadata["ohi"]["artifact"]["sha256"]) == 64
