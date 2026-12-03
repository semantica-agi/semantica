"""Run the documented LPG export and inspect its Cypher file."""

from doctest import script_from_examples

from semantica.export import lpg_exporter


def test_example_writes_people_and_relationship(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    block = lpg_exporter.__doc__.split("Example Usage:\n", 1)[1]
    exec(script_from_examples(block), {})

    cypher = (tmp_path / "people.cypher").read_text(encoding="utf-8")
    assert ":Person {id: 'ada', name: 'Ada'}" in cypher
    assert ":Person {id: 'grace', name: 'Grace'}" in cypher
    assert (
        "MATCH (a {id: 'ada'}), (b {id: 'grace'}) CREATE (a)-[r:KNOWS]->(b);" in cypher
    )
