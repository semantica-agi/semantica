"""Regression tests for semantica-agi/semantica#2313.

OntologyValidator.validate() used to report valid/consistent/satisfiable=True
for every input, and check_constraint() returned True for any string.
"""

import json
import tempfile
import unittest
from pathlib import Path

from semantica.ontology import OntologyValidator, validate_ontology


def _contradictory():
    return {
        "classes": [
            {"name": "Agent"},
            {"name": "Person", "parent": "Agent", "disjoint_with": ["Agent"]},
        ],
        "properties": [
            {"name": "knows", "domain": "Person", "range": "Person"}
        ],
    }


def _valid():
    return {
        "classes": [
            {"name": "Agent"},
            {"name": "Person", "parent": "Agent"},
        ],
        "properties": [
            {"name": "knows", "domain": "Person", "range": "Person"}
        ],
    }


class TestOntologyValidatorIssue2313(unittest.TestCase):
    def test_valid_ontology_passes(self):
        result = OntologyValidator().validate(_valid())
        self.assertTrue(result.valid)
        self.assertTrue(result.consistent)
        self.assertTrue(result.satisfiable)
        self.assertEqual(result.errors, [])

    def test_contradictory_ontology_fails(self):
        result = OntologyValidator().validate(_contradictory())
        self.assertFalse(result.valid)
        self.assertFalse(result.consistent)
        self.assertFalse(result.satisfiable)
        self.assertTrue(
            any("Person" in error and "Agent" in error for error in result.errors)
        )

    def test_wrong_field_types_fail(self):
        result = OntologyValidator().validate(
            {"classes": "not a list", "properties": 7}
        )
        self.assertFalse(result.valid)
        self.assertEqual(len(result.errors), 2)

    def test_empty_dict_fails(self):
        result = OntologyValidator().validate({})
        self.assertFalse(result.valid)
        self.assertTrue(
            any("no classes" in error for error in result.errors)
        )

    def test_missing_file_fails(self):
        result = OntologyValidator().validate("/nonexistent/ontology.ttl")
        self.assertFalse(result.valid)
        self.assertTrue(
            any("not found" in error for error in result.errors)
        )

    def test_existing_json_file_loads(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False
        ) as handle:
            json.dump(_valid(), handle)
            path = handle.name
        try:
            result = OntologyValidator().validate(path)
            self.assertTrue(result.valid)
            self.assertEqual(result.errors, [])
        finally:
            Path(path).unlink(missing_ok=True)

    def test_unparsable_file_fails(self):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False
        ) as handle:
            handle.write("{not json")
            path = handle.name
        try:
            result = OntologyValidator().validate(path)
            self.assertFalse(result.valid)
            self.assertTrue(
                any("Could not parse" in error for error in result.errors)
            )
        finally:
            Path(path).unlink(missing_ok=True)

    def test_subclass_cycle_is_inconsistent(self):
        ontology = {
            "classes": [
                {"name": "A", "parent": "B"},
                {"name": "B", "parent": "A"},
            ]
        }
        result = OntologyValidator().validate(ontology)
        self.assertFalse(result.valid)
        self.assertFalse(result.consistent)
        self.assertTrue(any("cycle" in error for error in result.errors))

    def test_class_of_two_disjoint_parents_is_unsatisfiable(self):
        ontology = {
            "classes": [
                {"name": "A"},
                {"name": "B", "disjoint_with": ["A"]},
                {"name": "C", "parent": ["A", "B"]},
            ]
        }
        result = OntologyValidator().validate(ontology)
        self.assertFalse(result.valid)
        self.assertFalse(result.satisfiable)
        self.assertTrue(any("unsatisfiable" in error for error in result.errors))

    def test_dangling_parent_reference_fails(self):
        ontology = {"classes": [{"name": "Person", "parent": "Ghost"}]}
        result = OntologyValidator().validate(ontology)
        self.assertFalse(result.valid)
        self.assertTrue(any("Ghost" in error for error in result.errors))

    def test_duplicate_class_name_fails(self):
        ontology = {"classes": [{"name": "A"}, {"name": "A"}]}
        result = OntologyValidator().validate(ontology)
        self.assertFalse(result.valid)

    def test_non_dict_input_fails(self):
        result = OntologyValidator().validate(42)
        self.assertFalse(result.valid)

    def test_check_constraint_rejects_garbage(self):
        validator = OntologyValidator()
        self.assertFalse(validator.check_constraint("nonsense ?x ?y"))
        self.assertFalse(validator.check_constraint(""))
        self.assertFalse(validator.check_constraint("   "))
        self.assertFalse(validator.check_constraint(None))

    def test_check_constraint_accepts_well_formed_sparql(self):
        validator = OntologyValidator()
        self.assertTrue(
            validator.check_constraint(
                "SELECT ?s WHERE { ?s a <http://example.org/Person> }"
            )
        )
        self.assertFalse(validator.check_constraint("SELECT WHERE {"))

    def test_validate_ontology_wrapper_reports_failure(self):
        result = validate_ontology(_contradictory())
        self.assertFalse(result["valid"])
        self.assertFalse(result["consistent"])
        self.assertFalse(result["satisfiable"])
        self.assertTrue(result["errors"])

    def test_unrun_checks_report_none_not_true(self):
        result = OntologyValidator(check_consistency=False).validate(_valid())
        self.assertIsNone(result.consistent)
        self.assertTrue(result.satisfiable)
        missing = OntologyValidator().validate("/nonexistent/ontology.ttl")
        self.assertFalse(missing.valid)
        self.assertIsNone(missing.consistent)
        self.assertIsNone(missing.satisfiable)

    def test_per_call_flags_override_constructor(self):
        result = OntologyValidator().validate(
            _contradictory(), check_consistency=False, check_satisfiability=False
        )
        self.assertIsNone(result.consistent)
        self.assertIsNone(result.satisfiable)

    def test_root_class_with_parent_none_is_valid(self):
        ontology = {
            "classes": [{"name": "Person", "parent": None}],
            "properties": [],
        }
        result = OntologyValidator().validate(ontology)
        self.assertTrue(result.valid, result.errors)

    def test_self_disjoint_class_is_unsatisfiable(self):
        ontology = {
            "classes": [{"name": "C", "disjoint_with": ["C"]}],
            "properties": [],
        }
        result = OntologyValidator().validate(ontology)
        self.assertFalse(result.satisfiable)


if __name__ == "__main__":
    unittest.main()
