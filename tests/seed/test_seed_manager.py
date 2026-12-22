import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from semantica.seed.seed_manager import SeedData, SeedDataManager, SeedDataSource
from semantica.utils.exceptions import ProcessingError


class TestSeedDataManager(unittest.TestCase):

    def setUp(self):
        self.manager = SeedDataManager()

    def test_initialization(self):
        self.assertIsInstance(self.manager, SeedDataManager)
        self.assertEqual(self.manager.sources, {})
        self.assertIsInstance(self.manager.seed_data, SeedData)
        self.assertEqual(self.manager.versions, {})

    def test_register_source(self):
        name = "test_source"
        format = "csv"
        location = "test.csv"
        
        result = self.manager.register_source(name, format, location, entity_type="Person")
        
        self.assertTrue(result)
        self.assertIn(name, self.manager.sources)
        source = self.manager.sources[name]
        self.assertIsInstance(source, SeedDataSource)
        self.assertEqual(source.name, name)
        self.assertEqual(source.format, format)
        self.assertEqual(source.location, location)
        self.assertEqual(source.entity_type, "Person")
        self.assertIn(name, self.manager.versions)

    def test_load_from_csv(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            csv_file = Path(tmp_dir) / "test.csv"
            csv_file.write_text("name,age\nAlice,30\nBob,25", encoding="utf-8")

            records = self.manager.load_from_csv(
                csv_file, entity_type="Person", source_name="test_source"
            )

        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["name"], "Alice")
        self.assertEqual(records[0]["age"], "30")
        self.assertEqual(records[0]["entity_type"], "Person")
        self.assertEqual(records[0]["source"], "test_source")

    @patch("pathlib.Path.exists")
    def test_load_from_csv_file_not_found(self, mock_exists):
        mock_exists.return_value = False
        
        with self.assertRaises(ProcessingError):
            self.manager.load_from_csv("nonexistent.csv")

    @patch("semantica.seed.seed_manager.read_json_file")
    @patch("pathlib.Path.exists")
    def test_load_from_json(self, mock_exists, mock_read_json):
        mock_exists.return_value = True
        mock_read_json.return_value = [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]
        
        records = self.manager.load_from_json("test.json", entity_type="Person", source_name="test_source")
        
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]["name"], "Alice")
        self.assertEqual(records[0]["age"], 30)
        self.assertEqual(records[0]["entity_type"], "Person")
        self.assertEqual(records[0]["source"], "test_source")

    @patch("semantica.seed.seed_manager.read_json_file")
    @patch("pathlib.Path.exists")
    def test_load_from_json_dict(self, mock_exists, mock_read_json):
        mock_exists.return_value = True
        mock_read_json.return_value = {"entities": [{"name": "Alice", "age": 30}]}
        
        records = self.manager.load_from_json("test.json", entity_type="Person")
        
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["name"], "Alice")
        self.assertEqual(records[0]["entity_type"], "Person")

    def test_integrate_with_extracted_relationships_follow_merge_strategy(self):
        seed_rel = {
            "source_id": "alice",
            "target_id": "acme",
            "type": "WORKS_FOR",
            "role": "Engineer",
            "since": "2019",
        }
        extracted_rel = {
            "source_id": "alice",
            "target_id": "acme",
            "type": "WORKS_FOR",
            "role": "Senior Engineer",
            "confidence": 0.92,
        }
        seed_only = {"source_id": "alice", "target_id": "berlin", "type": "LIVES_IN"}
        extracted_only = {
            "source_id": "acme",
            "target_id": "berlin",
            "type": "LOCATED_IN",
        }
        seed_data = {
            "entities": [{"id": "alice"}, {"id": "acme"}],
            "relationships": [seed_rel, seed_only],
        }
        extracted_data = {
            "entities": [{"id": "acme"}, {"id": "berlin"}],
            "relationships": [extracted_rel, extracted_only],
        }
        expected = {
            "seed_first": seed_rel,
            "extracted_first": extracted_rel,
            "merge": {
                "source_id": "alice",
                "target_id": "acme",
                "type": "WORKS_FOR",
                "role": "Engineer",
                "since": "2019",
                "confidence": 0.92,
            },
        }

        for strategy, shared in expected.items():
            with self.subTest(strategy=strategy):
                integrated = self.manager.integrate_with_extracted(
                    seed_data, extracted_data, merge_strategy=strategy
                )
                relationships = integrated["relationships"]

                self.assertEqual(len(relationships), 3)
                works_for = [r for r in relationships if r["type"] == "WORKS_FOR"]
                self.assertEqual(works_for, [shared])
                self.assertIn(seed_only, relationships)
                self.assertIn(extracted_only, relationships)


    def test_integrate_with_extracted_merges_nested_properties(self):
        """A shallow spread replaces the whole properties block.

        The seed carries role and since, the extracted record carries
        confidence and source, so the merged record has to keep all four.
        """
        seed_data = {
            "entities": [
                {"id": "alice", "properties": {"role": "Engineer", "since": "2019"}}
            ],
            "relationships": [
                {
                    "source_id": "alice",
                    "target_id": "acme",
                    "type": "WORKS_FOR",
                    "properties": {"role": "Engineer"},
                }
            ],
        }
        extracted_data = {
            "entities": [
                {
                    "id": "alice",
                    "properties": {"confidence": 0.92},
                    "source": "doc1",
                }
            ],
            "relationships": [
                {
                    "source_id": "alice",
                    "target_id": "acme",
                    "type": "WORKS_FOR",
                    "properties": {"confidence": 0.92},
                }
            ],
        }

        integrated = self.manager.integrate_with_extracted(
            seed_data, extracted_data, merge_strategy="merge"
        )

        entity = integrated["entities"][0]
        self.assertEqual(entity["properties"]["role"], "Engineer")
        self.assertEqual(entity["properties"]["since"], "2019")
        self.assertEqual(entity["properties"]["confidence"], 0.92)
        self.assertEqual(entity["source"], "doc1")

        relationship = integrated["relationships"][0]
        self.assertEqual(relationship["properties"]["role"], "Engineer")
        self.assertEqual(relationship["properties"]["confidence"], 0.92)


if __name__ == "__main__":
    unittest.main()
