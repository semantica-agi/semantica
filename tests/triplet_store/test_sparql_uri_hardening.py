"""URIs interpolated into SPARQL ``<...>`` IRIs must be validated.

Percent-encoding ``<``/``>`` is not sufficient on its own: SPARQL parsers
expand ``\\u``/``\\U`` escapes inside IRIs before parsing, so a backslash
escape can still close the IRI. These helpers now delegate to
``sparql_escaping.validate_uri``, which rejects backslashes.
"""

import unittest
from unittest.mock import MagicMock, patch

from semantica.ontology.engine import OntologyEngine
from semantica.triplet_store.query_engine import QueryEngine
from semantica.triplet_store.triplet_store import TripletStore
from semantica.utils.exceptions import ValidationError

# A ">" written as a SPARQL unicode escape, followed by injected clauses.
ESCAPED_BREAKOUT = "http://ex.org/a\\u003E ?p ?o } . ?s ?p ?o . { <http://ex.org/b"

BAD_URIS = [
    ESCAPED_BREAKOUT,
    "http://ex.org/a> ?p ?o } #",
    "http://ex.org/a\\U0000003E",
    "http://ex.org/a b",
    "",
    None,
]


class TestQueryEngineSanitizeUri(unittest.TestCase):
    def setUp(self):
        self.engine = QueryEngine()

    def test_valid_uri_unchanged(self):
        for uri in ("http://ex.org/a", "https://ex.org/a#b", "urn:uuid:1234"):
            self.assertEqual(self.engine._sanitize_uri(uri), uri)

    def test_bad_uris_rejected(self):
        for bad in BAD_URIS:
            with self.subTest(uri=bad):
                with self.assertRaises(ValidationError):
                    self.engine._sanitize_uri(bad)

    def test_build_values_clause_rejects_bad_uri(self):
        with self.assertRaises(ValidationError):
            self.engine.build_values_clause("s", ["http://ex.org/a", ESCAPED_BREAKOUT])

    def test_expand_entity_uri_rejects_before_querying(self):
        backend = MagicMock()
        with self.assertRaises(ValidationError):
            self.engine.expand_entity_uri(ESCAPED_BREAKOUT, backend, use_alignments=True)
        backend.execute_sparql.assert_not_called()

    def test_dataset_graph_clauses(self):
        query = "SELECT ?s WHERE { ?s ?p ?o }"
        with self.assertRaises(ValidationError):
            self.engine._inject_graph_clauses(query, graph=ESCAPED_BREAKOUT)
        with self.assertRaises(ValidationError):
            self.engine._inject_graph_clauses(query, graphs=[ESCAPED_BREAKOUT])
        prepared = self.engine._inject_graph_clauses(
            query, graph="http://ex.org/g", graphs=["urn:g:2"]
        )
        self.assertIn("FROM <http://ex.org/g>", prepared)
        self.assertIn("FROM NAMED <urn:g:2>", prepared)


class TestOntologyEngineSanitizeUri(unittest.TestCase):
    def setUp(self):
        self.engine = OntologyEngine.__new__(OntologyEngine)
        self.engine.logger = MagicMock()
        self.engine.progress = MagicMock()
        self.engine.store = MagicMock()

    def test_valid_uri_unchanged(self):
        self.assertEqual(self.engine._sanitize_uri("http://ex.org/a"), "http://ex.org/a")

    def test_bad_uris_rejected(self):
        for bad in BAD_URIS:
            with self.subTest(uri=bad):
                with self.assertRaises(ValidationError):
                    self.engine._sanitize_uri(bad)

    def test_get_alignments_rejects_before_querying(self):
        with self.assertRaises(ValidationError):
            self.engine.get_alignments(ESCAPED_BREAKOUT)
        self.engine.store.execute_query.assert_not_called()


class TestTripletStoreUriValidation(unittest.TestCase):
    def setUp(self):
        self.patchers = [
            patch("semantica.triplet_store.triplet_store.get_logger", return_value=MagicMock()),
            patch(
                "semantica.triplet_store.triplet_store.get_progress_tracker",
                return_value=MagicMock(),
            ),
            patch("semantica.triplet_store.blazegraph_store.BlazegraphStore"),
        ]
        for p in self.patchers:
            p.start()
        self.store = TripletStore(backend="blazegraph")
        self.store.execute_query = MagicMock()

    def tearDown(self):
        for p in self.patchers:
            p.stop()

    def test_compute_delta_rejects_bad_old_graph_uri(self):
        with self.assertRaises(ValidationError):
            self.store.compute_delta(ESCAPED_BREAKOUT, "http://ex.org/new")
        self.store.execute_query.assert_not_called()

    def test_compute_delta_rejects_bad_new_graph_uri(self):
        with self.assertRaises(ValidationError):
            self.store.compute_delta("http://ex.org/old", "http://ex.org/new> } #")
        self.store.execute_query.assert_not_called()

    def test_compute_delta_valid_uris(self):
        self.store.execute_query.return_value = MagicMock(bindings=[])
        result = self.store.compute_delta("http://ex.org/old", "http://ex.org/new")
        self.assertEqual(result["added_count"], 0)
        added_query = self.store.execute_query.call_args_list[0][0][0]
        self.assertIn("GRAPH <http://ex.org/new> {", added_query)
        self.assertIn("GRAPH <http://ex.org/old> {", added_query)

    def test_get_skos_concepts_rejects_bad_scheme_uri(self):
        with self.assertRaises(ValidationError):
            self.store.get_skos_concepts(scheme_uri=ESCAPED_BREAKOUT)
        self.store.execute_query.assert_not_called()


if __name__ == "__main__":
    unittest.main()
