"""Run the documented in-memory ontology versioning workflow."""

from doctest import script_from_examples

from semantica.change_management import ontology_version_manager


def test_example_compares_versions_and_migrates_metadata():
    block = ontology_version_manager.__doc__.split("Example Usage:\n", 1)[1].split(
        "\nAuthor:", 1
    )[0]
    ns = {}
    exec(script_from_examples(block), ns)

    assert ns["version"].ontology_iri == "https://example.org/ontology/v1.0"
    assert ns["element_iri"] == "https://example.org/ontology/Person"
    assert ns["comparison"]["classes_added"] == ["Organization"]
    assert ns["ontology"]["version"] == "1.0"
    assert ns["migrated"]["version"] == ns["migrated"]["versionInfo"] == "2.0"
    assert ns["migrated"]["uri"] == "https://example.org/ontology/v2.0"
    assert ns["migrated"]["classes"] == ["Person"]
