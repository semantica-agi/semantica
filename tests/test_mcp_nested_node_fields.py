"""Regression tests for MCP readers of ``find_nodes()`` output.

``ContextGraph.find_nodes()`` returns nodes as
``{"id", "type", "content", "metadata"}`` — everything else (label, decision
category/outcome/scenario, ...) is nested under ``metadata``. Two readers
still looked for those fields at the top level and so silently dropped them:

- ``handle_export_graph`` CSV: the label column was always empty, because
  ``add_entity`` stores its ``label`` argument in node metadata (the same
  shape #2405 fixed for ``search_graph`` via ``_node_label``).
- ``_read_decisions_list`` (``semantica://decisions`` resource): category,
  outcome and scenario were always ``None``/``""``, because ``record_decision``
  stores them in node metadata (the shape #1247 fixed for ``query_decisions``
  via ``_get_decision_field``).

Both readers now resolve fields through the existing helpers.
"""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

import semantica_mcp.mcp.session as session
from semantica_mcp.mcp.resources.registry import _read_decisions_list
from semantica_mcp.mcp.tools.decisions import handle_record_decision
from semantica_mcp.mcp.tools.export import handle_export_graph
from semantica_mcp.mcp.tools.graph import handle_add_entity


class TestMCPNestedNodeFields(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"SEMANTICA_KG_PATH": ""})
        env.start()
        self.addCleanup(env.stop)
        session.reset_graph()
        self.addCleanup(session.reset_graph)

    def test_csv_export_includes_entity_label(self):
        handle_add_entity({"id": "person-1", "label": "Ada Lovelace", "type": "Person"})

        result = handle_export_graph({"format": "csv"})

        self.assertNotIn("error", result)
        lines = result["data"].splitlines()
        self.assertEqual(lines[0], "id,label,type")
        self.assertEqual(lines[1], "person-1,Ada Lovelace,Person")

    def test_csv_export_label_is_not_silently_empty(self):
        # The bug: every label column cell was "" because the label lives in
        # node metadata, not at the top level of find_nodes() output.
        handle_add_entity({"id": "person-2", "label": "Grace Hopper", "type": "Person"})

        result = handle_export_graph({"format": "csv"})

        row = result["data"].splitlines()[1]
        self.assertTrue(row.endswith(",Person"))
        self.assertNotEqual(row.split(",")[1], "")

    def test_decisions_resource_returns_recorded_fields(self):
        handle_record_decision(
            {
                "category": "security",
                "scenario": "Rotate DB credentials",
                "reasoning": "credential age exceeded policy",
                "outcome": "approved",
                "confidence": 0.9,
            }
        )

        resource = _read_decisions_list("semantica://decisions")
        data = json.loads(resource["text"])

        self.assertNotIn("error", data)
        self.assertEqual(data["count"], 1)
        decision = data["decisions"][0]
        self.assertEqual(decision["category"], "security")
        self.assertEqual(decision["outcome"], "approved")
        self.assertEqual(decision["scenario"], "Rotate DB credentials")

    def test_decisions_resource_scenario_is_truncated_not_dropped(self):
        long_scenario = "x" * 300
        handle_record_decision(
            {
                "category": "ops",
                "scenario": long_scenario,
                "reasoning": "cap the preview",
                "outcome": "rejected",
                "confidence": 0.4,
            }
        )

        resource = _read_decisions_list("semantica://decisions")
        data = json.loads(resource["text"])

        self.assertEqual(len(data["decisions"][0]["scenario"]), 120)