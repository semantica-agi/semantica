"""
Graceful-degradation tests for the AutoGen integration.

Runs the adapters in a fresh subprocess with autogen-core hidden, so the
object-base path is proven even when this env has autogen-core installed.
"""

from __future__ import annotations

import os
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

_SCRIPT = r"""
import asyncio
import json
import sys

class _BlockAutogen:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "autogen_core" or fullname.startswith("autogen_core."):
            raise ImportError("autogen_core blocked for degradation test")
        return None

sys.meta_path.insert(0, _BlockAutogen())

from integrations.autogen import (
    AUTOGEN_AVAILABLE,
    SemanticaDecisionTool,
    SemanticaKGTool,
    SemanticaMemory,
)
from integrations.autogen.tools import QueryGraphInput
from semantica.context import ContextGraph

assert AUTOGEN_AVAILABLE is False

graph = ContextGraph()
graph.add_node("alice", "person", content="Alice is a developer")

memory = SemanticaMemory(graph, name="m")
for call in (memory.add("x"), memory.query("x"), memory.update_context(None)):
    try:
        asyncio.run(call)
        raise SystemExit("expected RuntimeError without autogen-core")
    except RuntimeError as exc:
        assert "autogen-core" in str(exc)

assert SemanticaKGTool(graph).build() is None
assert SemanticaDecisionTool(graph).build() is None
raw = asyncio.run(SemanticaKGTool(graph).run(QueryGraphInput(query="Alice")))
hits = json.loads(raw)
assert hits[0]["node"]["id"] == "alice"

print("DEGRADATION_OK")
"""


def test_importable_and_guarded_without_autogen():
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (
        result.returncode == 0
    ), f"subprocess failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert "DEGRADATION_OK" in result.stdout
