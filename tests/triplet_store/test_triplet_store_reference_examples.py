"""The ``docs/reference/triplet_store.md`` export example runs.

The page called ``exporter.export_to_file(kg, "output.ttl", ...)``, which does
not exist. Renaming it to ``export_to_rdf`` -- the fix the drift table on
#2294 proposed -- would have been worse than the AttributeError: that method
returns the serialization as a *string* and writes nothing, so ``output.ttl``
would never exist and the next line of the same example,
``g.parse("output.ttl")``, would fail with FileNotFoundError.

``docs/reference/export.md`` already says so in as many words:

    **export_to_rdf() returns a string: it does not write a file.** Call
    export() or export_knowledge_graph() to write directly to disk.

So the page is corrected to agree with its sibling rather than to invent
anything, and this test executes its block to keep the two in step.
"""

import re
import textwrap
from pathlib import Path

import pytest
import rdflib

from semantica.export import RDFExporter
from semantica.triplet_store import TripletStore

PAGE = Path(__file__).parents[2] / "docs" / "reference" / "triplet_store.md"

# The page's ``kg`` is a placeholder defined in prose further up.
SAMPLE_KG = {
    "entities": [
        {"id": "alice", "name": "Alice", "type": "Person"},
        {"id": "acme", "name": "Acme", "type": "Company"},
    ],
    "relationships": [
        {"source": "alice", "target": "acme", "type": "works_at"},
    ],
}


def _block_under(heading):
    """The first ```python block after ``heading`` in the reference page."""
    text = PAGE.read_text(encoding="utf-8")
    start = text.index(heading)
    match = re.search(r"```python\n(.*?)```", text[start:], re.DOTALL)
    assert match, f"no python block under {heading!r}"
    return textwrap.dedent(match.group(1))


class _Recorder:
    """Stands in for the two calls that would reach a live SPARQL endpoint.

    Patched onto the class as already-bound methods, so they take no ``self``
    from the store: the instance is irrelevant here, only the arguments are.
    """

    def __init__(self):
        self.triplets = None
        self.queries = []

    def add_triplets(self, triplets, **options):
        self.triplets = triplets
        return {"added": len(triplets)}

    def execute_query(self, query, **options):
        self.queries.append(query)
        return type("Result", (), {"bindings": [{"s": "alice"}]})()


@pytest.fixture
def offline_store(monkeypatch):
    """Keep ``TripletStore`` real; intercept only what hits the network.

    Constructing a Jena-backed store does not connect, so the page's
    constructor runs as written. ``add_triplets`` and ``execute_query`` are
    the two calls that would need a running Fuseki.
    """
    recorder = _Recorder()
    monkeypatch.setattr(TripletStore, "add_triplets", recorder.add_triplets)
    monkeypatch.setattr(TripletStore, "execute_query", recorder.execute_query)
    return recorder


def test_export_integration_block_runs(tmp_path, offline_store, monkeypatch):
    """The page's export-and-load block executes end to end.

    Two substitutions, both named here: ``kg`` is supplied, and the working
    directory moves to a tmp path so ``"output.ttl"`` is written there. Every
    method name the page documents runs exactly as written.
    """
    monkeypatch.chdir(tmp_path)
    namespace = {"kg": SAMPLE_KG}
    exec(
        compile(
            _block_under("## Integration with Export Module"),
            "<triplet_store.md: Integration with Export Module>",
            "exec",
        ),
        namespace,
    )

    # The file the example claims to write, and then reads back.
    written = tmp_path / "output.ttl"
    assert written.exists(), "export() did not write the documented file"

    # rdflib parsed it into the triplets the store was handed.
    assert len(namespace["triplets"]) == len(namespace["g"])
    assert offline_store.triplets is not None
    assert len(offline_store.triplets) == len(namespace["g"])
    assert offline_store.queries == [
        "SELECT * WHERE { ?s ?p ?o } LIMIT 10"
    ]


def test_rdf_exporter_has_no_export_to_file():
    """Pins the method the page used to name."""
    assert not hasattr(RDFExporter, "export_to_file")
    assert hasattr(RDFExporter, "export")
    assert hasattr(RDFExporter, "export_knowledge_graph")


def test_export_to_rdf_returns_a_string_and_writes_nothing(tmp_path):
    """Why renaming would have broken the line after it.

    This is the distinction ``docs/reference/export.md`` already warns about,
    and the reason the proposed rename on #2294 was wrong.
    """
    exporter = RDFExporter()
    target = tmp_path / "output.ttl"

    serialized = exporter.export_to_rdf(SAMPLE_KG, format="turtle")
    assert isinstance(serialized, str) and serialized
    assert not target.exists()

    exporter.export(SAMPLE_KG, str(target), format="turtle")
    assert target.exists()
    # Same bytes either way -- the difference is only where they go.
    assert target.read_text(encoding="utf-8") == serialized


def test_exported_turtle_parses(tmp_path):
    """The export is real RDF, not merely a file that exists.

    Without this, the block-executing test would pass against an export that
    wrote an empty or malformed file.
    """
    target = tmp_path / "output.ttl"
    RDFExporter().export(SAMPLE_KG, str(target), format="turtle")

    graph = rdflib.Graph()
    graph.parse(str(target), format="turtle")
    assert len(graph) > 0
