"""Execute the four decision-intelligence module examples verbatim (#2319).

The database-backed examples explicitly require a configured ``kg``. Only its
execute_query boundary is doubled here; the examples' classes, models and
business methods are real. The policy example runs on a real ContextGraph.
"""

import doctest
import importlib
import json
import re
from unittest.mock import create_autospec

import pytest

from semantica.context import (
    CausalChainAnalyzer,
    DecisionQuery,
    DecisionRecorder,
    PolicyEngine,
)
from semantica.graph_store import GraphStore

_EXAMPLE_BLOCK_RE = re.compile(
    r"^Example Usage:\n(.*?)(?=^\S|\Z)", re.DOTALL | re.MULTILINE
)
_MODULES = {
    "causal_analyzer": CausalChainAnalyzer,
    "decision_query": DecisionQuery,
    "decision_recorder": DecisionRecorder,
    "policy_engine": PolicyEngine,
}


def _run_example(stem, **namespace):
    module = importlib.import_module(f"semantica.context.{stem}")
    match = _EXAMPLE_BLOCK_RE.search(module.__doc__ or "")
    assert match, f"{stem} no longer has an Example Usage block"
    examples = doctest.DocTestParser().get_examples(match.group(1))
    assert examples, f"{stem} no longer has executable example statements"
    for example in examples:
        exec(compile(example.source, f"<{stem} module docstring>", "exec"), namespace)
    return namespace


@pytest.mark.parametrize("stem", _MODULES)
def test_documented_method_list_resolves(stem):
    module = importlib.import_module(f"semantica.context.{stem}")
    methods = re.findall(r"^    - (\w+)\(\):", module.__doc__ or "", re.MULTILINE)
    assert methods, f"{stem} no longer lists its methods"
    assert all(callable(getattr(_MODULES[stem], name, None)) for name in methods)


def _decision_record(decision_id):
    return {
        "decision_id": decision_id,
        "category": "loan_approval",
        "scenario": "Mortgage application and credit decision",
        "reasoning": "Good credit score",
        "outcome": "approved",
        "confidence": 0.95,
        "timestamp": "2026-11-30T12:00:00+00:00",
        "decision_maker": "loan_officer",
        "metadata": "{}",
    }


def _cypher_store(respond):
    store = create_autospec(GraphStore, instance=True, spec_set=True)

    def execute_query(query, parameters=None):
        records = respond(" ".join(query.split()), parameters or {})
        return {"success": True, "records": records}

    store.execute_query.side_effect = execute_query
    return store


def test_causal_example_executes_with_cypher_results():
    def respond(query, params):
        assert params == {"decision_id": "mortgage_001"}
        if "RETURN influence_count" in query:
            return [
                {
                    "influence_count": 2,
                    "avg_influence_strength": 0.5,
                    "precedent_count": 1,
                    "avg_precedent_strength": 0.5,
                }
            ]
        if "as influence_depth" in query:
            return [{"end": _decision_record("disbursement_001"), "influence_depth": 1}]
        assert "RETURN DISTINCT end, length(path) as distance" in query
        decision_id = "application_001" if "<-" in query else "disbursement_001"
        return [{"end": _decision_record(decision_id), "distance": 1}]

    kg = _cypher_store(respond)
    ns = _run_example("causal_analyzer", kg=kg)
    assert [d.decision_id for d in ns["upstream"]] == ["application_001"]
    for name in ("downstream", "influenced", "downstream_chain"):
        assert [d.decision_id for d in ns[name]] == ["disbursement_001"]
    assert ns["influenced"][0].metadata["influence_depth"] == 1
    # The method swallows backend errors and returns 0.0; pin a nonzero score.
    assert ns["influence_score"] == pytest.approx(0.5)
    assert kg.execute_query.call_count == 5
    assert "{1,5}" in kg.execute_query.call_args.args[0]


def test_recorder_example_executes_and_records_approvals():
    decisions, entities, approvals, approval_links = [], [], [], []

    def respond(query, params):
        assert params["decision_id"] == "mortgage_001"
        if query.startswith("CREATE (d:Decision"):
            decisions.append(params)
        elif "MERGE (d)-[:ABOUT]->(e)" in query:
            entities.append(params["entity_id"])
        elif "MERGE (d)-[r:APPLIED_POLICY]->(p)" in query:
            assert params["policy_id"] == "lending_policy_001"
            assert params["policy_version"] is None
            return [{"policy_id": "lending_policy_001", "version": "1.0.0"}]
        elif query.startswith("CREATE (a:ApprovalChain"):
            approvals.append(params)
        else:
            assert "MERGE (d)-[:APPROVED_BY]->(a)" in query
            approval_links.append(params["approval_id"])
        return []

    kg = _cypher_store(respond)
    ns = _run_example("decision_recorder", kg=kg)
    assert ns["decision_id"] == ns["decision"].decision_id == "mortgage_001"
    assert len(decisions) == 1
    assert decisions[0]["confidence"] == 0.95
    assert json.loads(decisions[0]["metadata"]) == {}
    assert entities == ["customer_123", "property_456"]
    assert ns["applied"] == [{"policy_id": "lending_policy_001", "version": "1.0.0"}]
    assert [
        (a["approver"], a["approval_method"], a["approval_context"]) for a in approvals
    ] == [
        ("manager", "email", "Credit review"),
        ("director", "zoom_call", "Final approval"),
    ]
    assert approval_links == [a["approval_id"] for a in approvals]
    assert kg.execute_query.call_count == 8


def test_query_example_returns_real_decisions_without_optional_analytics():
    def respond(query, params):
        assert query.startswith("MATCH (d:Decision)")
        assert query.endswith("RETURN d LIMIT $limit")
        if params["limit"] == 10:
            assert params == {"category": "loan_approval", "limit": 10}
            assert "WHERE d.category = $category" in query
        else:
            assert params == {"limit": 5}
            assert "WHERE" not in query
        return [{"d": _decision_record("mortgage_001")}]

    kg = _cypher_store(respond)
    ns = _run_example("decision_query", kg=kg)
    for name in ("precedents", "candidates"):
        assert [d.decision_id for d in ns[name]] == ["mortgage_001"]
        assert ns[name][0].category == "loan_approval"
        assert "similarity_score" not in ns[name][0].metadata
    assert ns["query"].kg_components == {}
    assert kg.execute_query.call_count == 2


def test_policy_example_executes_with_real_context_graph():
    ns = _run_example("policy_engine")
    assert ns["compliance"] is True
    assert ns["engine"].get_policy(ns["policy_id"]).rules == {"min_confidence": 0.8}
    assert ns["impact"]["affected_decisions"] == 1
    assert ns["impact"]["rule_changes"] == {"min_confidence": {"old": 0.8, "new": 0.9}}
    edges = ns["kg"].find_edges(edge_type="APPLIED_POLICY")
    assert len(edges) == 1
    assert edges[0]["source"] == ns["decision"].decision_id
    assert edges[0]["metadata"]["version"] == "1.0.0"
    ns["decision"].confidence = 0.5
    assert ns["engine"].check_compliance(ns["decision"], ns["policy_id"]) is False
