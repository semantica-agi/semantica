"""
Regression tests for issue #2333: VersionManager.create_version() nests
the version IRI when the same ontology dictionary is reused across calls.

Expected behavior: a trailing /v<version> segment from a prior
create_version() call must be replaced by the new version segment, not
appended to. The same expectation holds when an explicit base_uri was
supplied via the manager config.
"""

import unittest

from semantica.change_management.ontology_version_manager import VersionManager


class TestVersionManagerIRINesting(unittest.TestCase):
    """Verify VersionManager does not nest version IRIs across calls."""

    def test_create_version_does_not_nest_iri_when_dict_is_reused(self):
        """Exact reproduction of issue #2333."""
        manager = VersionManager()
        ontology = {
            "uri": "https://example.org/onto",
            "classes": [],
        }

        manager.create_version("1.0", ontology)
        second = manager.create_version("2.0", ontology)

        self.assertEqual(
            second.ontology_iri,
            "https://example.org/onto/v2.0",
        )
        self.assertEqual(
            ontology["uri"],
            "https://example.org/onto/v2.0",
            "ontology dict must reflect the latest versioned IRI",
        )

    def test_create_version_replaces_existing_version_suffix(self):
        """A dict whose URI already ends with /v1.0 should produce /v2.0."""
        manager = VersionManager()
        ontology = {
            "uri": "https://example.org/onto/v1.0",
            "classes": [],
        }

        version = manager.create_version("2.0", ontology)

        self.assertEqual(
            version.ontology_iri,
            "https://example.org/onto/v2.0",
        )

    def test_create_version_handles_explicit_base_uri_when_dict_uri_is_versioned(self):
        """Explicit base_uri is honored even if the dict URI looks versioned."""
        manager = VersionManager(base_uri="https://example.org/onto/")
        ontology = {"classes": []}

        manager.create_version("1.0", ontology)
        second = manager.create_version("2.0", ontology)

        self.assertEqual(
            second.ontology_iri,
            "https://example.org/onto/v2.0",
        )
        # Both versions share the configured base.
        self.assertEqual(
            manager.get_version("1.0").ontology_iri,
            "https://example.org/onto/v1.0",
        )

    def test_create_version_preserves_unversioned_explicit_uri(self):
        """An unversioned dict URI on the first call still works."""
        manager = VersionManager()
        ontology = {
            "uri": "https://example.org/onto",
            "classes": [],
        }

        first = manager.create_version("1.0", ontology)

        self.assertEqual(
            first.ontology_iri,
            "https://example.org/onto/v1.0",
        )

    def test_create_version_repeated_same_version_does_not_double_suffix(self):
        """Re-issuing the same version on the same dict should not append."""
        manager = VersionManager()
        ontology = {
            "uri": "https://example.org/onto",
            "classes": [],
        }

        manager.create_version("1.0", ontology)
        again = manager.create_version("1.0", ontology)

        self.assertEqual(
            again.ontology_iri,
            "https://example.org/onto/v1.0",
        )


    def test_create_version_keeps_each_ontology_base(self):
        """Two ontologies on one manager must not share a base URI."""
        manager = VersionManager()
        first_ontology = {"uri": "https://a.example/onto", "classes": []}
        second_ontology = {"uri": "https://b.example/onto", "classes": []}

        manager.create_version("1.0", first_ontology)
        second = manager.create_version("2.0", second_ontology)
        third = manager.create_version("3.0", first_ontology)

        self.assertEqual(
            second.ontology_iri,
            "https://b.example/onto/v2.0",
        )
        self.assertEqual(
            third.ontology_iri,
            "https://a.example/onto/v3.0",
        )


if __name__ == "__main__":
    unittest.main()
