"""Regression tests for MCP ``search_graph`` label matching (#2403)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

import semantica_mcp.mcp.session as session
from semantica_mcp.mcp.tools.graph import handle_add_entity, handle_search_graph
from tests.test_mcp_stdio_roundtrip import (
    _INIT_REQUEST,
    _jsonrpc,
    _repo_root,
    _subprocess_env,
)


class TestSearchGraph(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"SEMANTICA_KG_PATH": ""})
        env.start()
        self.addCleanup(env.stop)
        session.reset_graph()
        self.addCleanup(session.reset_graph)

    def test_search_graph_matches_by_label_substring(self):
        handle_add_entity({"id": "person-1", "label": "Ada Lovelace", "type": "Person"})

        result = handle_search_graph({"query": "Ada"})

        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["id"], "person-1")

    def test_search_graph_label_match_is_case_insensitive(self):
        handle_add_entity({"id": "person-1", "label": "Ada Lovelace", "type": "Person"})

        result = handle_search_graph({"query": "lovelace"})

        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["id"], "person-1")

    def test_search_graph_matches_by_id_when_label_differs(self):
        handle_add_entity(
            {"id": "person-42", "label": "Grace Hopper", "type": "Person"}
        )

        result = handle_search_graph({"query": "person-42"})

        self.assertEqual(result["count"], 1)
        self.assertEqual(result["results"][0]["id"], "person-42")

    def test_search_graph_prefers_top_level_label_when_present(self):
        node = {
            "id": "node-1",
            "type": "Concept",
            "label": "Analytical Engine",
            "metadata": {"label": "Other"},
        }
        with patch.object(session.get_graph(), "find_nodes", return_value=[node]):
            self.assertEqual(handle_search_graph({"query": "Analytical"})["count"], 1)
            self.assertEqual(handle_search_graph({"query": "Other"})["count"], 0)

    def test_search_graph_does_not_match_unrelated_metadata_fields(self):
        handle_add_entity(
            {
                "id": "person-1",
                "label": "Ada Lovelace",
                "type": "Person",
                "metadata": {"organization": "Babbage Lab"},
            }
        )

        self.assertEqual(handle_search_graph({"query": "Babbage"})["count"], 0)

    def test_search_graph_filters_by_node_type_and_applies_limit(self):
        handle_add_entity({"id": "p-1", "label": "Alpha One", "type": "Person"})
        handle_add_entity({"id": "p-2", "label": "Alpha Two", "type": "Person"})
        handle_add_entity({"id": "c-1", "label": "Alpha Three", "type": "Concept"})

        by_type = handle_search_graph({"query": "Alpha", "node_type": "Person"})
        limited = handle_search_graph(
            {"query": "Alpha", "node_type": "Person", "limit": 1}
        )

        self.assertEqual({n["id"] for n in by_type["results"]}, {"p-1", "p-2"})
        self.assertEqual(limited["count"], 1)

    def test_search_graph_rejects_empty_query(self):
        result = handle_search_graph({"query": "   "})

        self.assertIn("error", result)
        self.assertEqual(result["results"], [])

    def test_search_graph_handles_missing_or_non_dict_metadata(self):
        nodes = [
            {"id": "raw-1", "type": "Entity", "metadata": None},
            {"id": "raw-2", "type": "Entity", "metadata": "not-a-dict"},
            {"id": "raw-3", "type": "Entity"},
        ]
        with patch.object(session.get_graph(), "find_nodes", return_value=nodes):
            self.assertEqual(handle_search_graph({"query": "raw-"})["count"], 3)
            self.assertEqual(handle_search_graph({"query": "missing"})["count"], 0)


class TestSearchGraphStdio(unittest.TestCase):
    def test_stdio_search_graph_matches_by_label_and_id(self):
        env = _subprocess_env()
        env.pop("SEMANTICA_KG_PATH", None)
        payload = b"".join(
            [
                _INIT_REQUEST,
                _jsonrpc("notifications/initialized", None),
                _jsonrpc(
                    "tools/call",
                    2,
                    {
                        "name": "add_entity",
                        "arguments": {
                            "id": "person-1",
                            "label": "Ada Lovelace",
                            "type": "Person",
                        },
                    },
                ),
                _jsonrpc(
                    "tools/call",
                    3,
                    {"name": "search_graph", "arguments": {"query": "Ada"}},
                ),
                _jsonrpc(
                    "tools/call",
                    4,
                    {"name": "search_graph", "arguments": {"query": "person-1"}},
                ),
            ]
        )
        proc = subprocess.run(
            [sys.executable, "-m", "semantica_mcp.mcp"],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            cwd=_repo_root(),
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        responses = {
            r["id"]: json.loads(r["result"]["content"][0]["text"])
            for r in (
                json.loads(line)
                for line in proc.stdout.decode().splitlines()
                if line.strip()
            )
            if r.get("id") in {2, 3, 4}
        }
        self.assertEqual(responses[2]["status"], "added")
        self.assertEqual(responses[3]["count"], 1)
        self.assertEqual(responses[3]["results"][0]["id"], "person-1")
        self.assertEqual(responses[4]["count"], 1)
        self.assertEqual(responses[4]["results"][0]["id"], "person-1")
