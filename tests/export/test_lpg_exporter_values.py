"""Node properties and relationship matches must use the same Cypher literals."""

import pytest

from semantica.export import LPGExporter


@pytest.mark.parametrize("batch_size", [1, 1000])
def test_export_formats_node_values_and_endpoint_ids(tmp_path, batch_size):
    path = tmp_path / "graph.cypher"
    LPGExporter(include_indexes=False, batch_size=batch_size).export(
        {
            "nodes": [
                {"id": "alice", "name": "Alice"},
                {"id": 7, "name": "Seven"},
                {"id": "7"},
            ],
            "edges": [
                {"source": "alice", "target": 7, "id": "r1"},
                {"source": 7, "target": "7", "id": 2},
            ],
        },
        path,
    )

    statements = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith(("CREATE (", "MATCH ("))
    ]
    assert statements == [
        "CREATE (n0:Entity {id: 'alice', name: 'Alice'});",
        f"CREATE (n{1 if batch_size > 1 else 0}:Entity {{id: 7, name: 'Seven'}});",
        f"CREATE (n{2 if batch_size > 1 else 0}:Entity {{id: '7', name: ''}});",
        "MATCH (a {id: 'alice'}), (b {id: 7}) "
        "CREATE (a)-[r:RELATED_TO {id: 'r1'}]->(b);",
        "MATCH (a {id: 7}), (b {id: '7'}) CREATE (a)-[r:RELATED_TO {id: 2}]->(b);",
    ]


def test_export_escapes_apostrophes_and_backslashes(tmp_path):
    path = tmp_path / "graph.cypher"
    LPGExporter(include_indexes=False).export(
        {
            "nodes": [{"id": "o'brien", "name": "O'Brien"}, {"id": "acme"}],
            "edges": [{"source": "o'brien", "target": "acme", "note": "a\\b"}],
        },
        path,
    )

    text = path.read_text(encoding="utf-8")
    assert "CREATE (n0:Entity {id: 'o\\'brien', name: 'O\\'Brien'});" in text
    assert (
        "MATCH (a {id: 'o\\'brien'}), (b {id: 'acme'}) "
        "CREATE (a)-[r:RELATED_TO {note: 'a\\\\b'}]->(b);"
    ) in text


def _statements(path):
    return path.read_text(encoding="utf-8").splitlines()


def test_export_valid_identifiers_unchanged(tmp_path):
    path = tmp_path / "graph.cypher"
    LPGExporter(include_indexes=True).export(
        {
            "entities": [
                {"id": "a", "name": "A", "type": "Person", "age_years": 3},
                {"id": "b", "name": "B", "type": "Company"},
            ],
            "relationships": [
                {"source": "a", "target": "b", "type": "works for", "since": 2020},
            ],
        },
        path,
    )
    lines = _statements(path)
    assert "CREATE INDEX IF NOT EXISTS FOR (n:Person) ON (n.id);" in lines
    assert "CREATE (n0:Person {id: 'a', name: 'A', age_years: 3});" in lines
    assert "CREATE (n1:Company {id: 'b', name: 'B'});" in lines
    assert (
        "MATCH (a {id: 'a'}), (b {id: 'b'}) "
        "CREATE (a)-[r:WORKS_FOR {since: 2020}]->(b);"
    ) in lines


EVIL_TYPE = "Person {id: 'x'}); MATCH (v) DETACH DELETE v; //"
EVIL_REL = "KNOWS]->(b); MATCH (v) DETACH DELETE v; //"
EVIL_KEY = "k: 1}); MATCH (v) DETACH DELETE v; //"


def test_export_quotes_malicious_identifiers(tmp_path):
    path = tmp_path / "graph.cypher"
    LPGExporter(include_indexes=True).export(
        {
            "entities": [
                {"id": "a", "type": EVIL_TYPE, EVIL_KEY: "v"},
                {"id": "b", "type": "Odd`Type"},
            ],
            "relationships": [
                {"source": "a", "target": "b", "type": EVIL_REL, EVIL_KEY: 1},
            ],
        },
        path,
    )
    text = path.read_text(encoding="utf-8")
    lines = _statements(path)
    # Each payload may only appear inside a backtick-quoted identifier.
    quoted_type = "`" + EVIL_TYPE + "`"
    quoted_key = "`" + EVIL_KEY + "`"
    quoted_rel = "`" + EVIL_REL.upper().replace(" ", "_") + "`"
    assert f"CREATE INDEX IF NOT EXISTS FOR (n:{quoted_type}) ON (n.id);" in lines
    assert (
        f"CREATE (n0:{quoted_type} {{id: 'a', name: '', {quoted_key}: 'v'}});"
        in lines
    )
    assert "CREATE (n1:`Odd``Type` {id: 'b', name: ''});" in lines
    assert (
        "MATCH (a {id: 'a'}), (b {id: 'b'}) "
        f"CREATE (a)-[r:{quoted_rel} {{{quoted_key}: 1}}]->(b);"
    ) in lines
    stripped = text
    for quoted in (quoted_type, quoted_key, quoted_rel):
        stripped = stripped.replace(quoted, "")
    assert "DETACH" not in stripped.upper()


@pytest.mark.parametrize("bad", ["Person\\u0060", "Per\nson"])
def test_export_rejects_unquotable_identifiers(tmp_path, bad):
    from semantica.utils.exceptions import ValidationError

    with pytest.raises(ValidationError):
        LPGExporter(include_indexes=False).export(
            {"entities": [{"id": "a", "type": bad}], "relationships": []},
            tmp_path / "graph.cypher",
        )


def test_quote_identifier_rejects_empty():
    from semantica.utils.exceptions import ValidationError

    with pytest.raises(ValidationError):
        LPGExporter._quote_identifier("", "entity type")
