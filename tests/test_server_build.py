"""Tests for the POST /build endpoint in semantica.server (#2218)."""

import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("uvicorn")

from fastapi.testclient import TestClient  # noqa: E402

from semantica import server  # noqa: E402

_KEY = "test-build-key"
_AUTH = {"X-API-Key": _KEY}

client = TestClient(server.app, headers=_AUTH)
anon_client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _api_key(monkeypatch):
    monkeypatch.setenv("SEMANTICA_API_KEY", _KEY)
    monkeypatch.delenv("SEMANTICA_ALLOW_ANONYMOUS", raising=False)


def _fail_build(*args, **kwargs):
    raise AssertionError("build_knowledge_base must not run for an unauthenticated request")


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong-key"}, {"X-API-Key": ""}])
def test_build_rejects_missing_or_wrong_key(monkeypatch, headers):
    monkeypatch.setattr(server.framework, "build_knowledge_base", _fail_build)

    response = anon_client.post("/build", json={"sources": ["any.txt"]}, headers=headers)

    assert response.status_code == 401


def test_build_fails_closed_when_no_key_configured(monkeypatch):
    monkeypatch.delenv("SEMANTICA_API_KEY", raising=False)
    monkeypatch.setattr(server.framework, "build_knowledge_base", _fail_build)

    response = client.post("/build", json={"sources": ["any.txt"]})

    assert response.status_code == 503


def test_build_allows_explicit_anonymous_opt_in(monkeypatch):
    monkeypatch.setenv("SEMANTICA_ALLOW_ANONYMOUS", "true")
    monkeypatch.setattr(
        server.framework, "build_knowledge_base", lambda sources, **kw: {"count": 1}
    )

    response = anon_client.post("/build", json={"sources": ["any.txt"]})

    assert response.status_code == 200


def test_build_auth_does_not_depend_on_explorer_extras():
    # /build must be protected even when the Explorer package failed to import.
    from semantica.utils import api_auth

    assert server.require_auth is api_auth.require_auth
    route = next(r for r in server.app.routes if getattr(r, "path", None) == "/build")
    assert any(d.call is api_auth.require_auth for d in route.dependant.dependencies)


def test_build_with_missing_source_returns_error():
    response = client.post("/build", json={"sources": ["does_not_exist.pdf"]})

    assert response.status_code == 422
    assert "No valid sources" in response.json()["detail"]


def test_build_with_real_source_returns_result(tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("Dr. Arjun Rao is a pediatrician in Mysuru.", encoding="utf-8")

    response = client.post(
        "/build",
        json={"sources": [str(note)], "config": {"embeddings": False}},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["statistics"]["sources_processed"] == 1
    assert body["embeddings"] is None  # config was forwarded


def test_build_can_run_more_than_once(tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("Dr. Arjun Rao is a pediatrician in Mysuru.", encoding="utf-8")
    payload = {"sources": [str(note)], "config": {"embeddings": False}}

    first = client.post("/build", json=payload)
    second = client.post("/build", json=payload)

    assert first.status_code == 200
    assert second.status_code == 200, second.json()


def test_build_returns_numpy_values_as_json(monkeypatch):
    def fake_build(sources, **kwargs):
        return {"embeddings": [np.array([0.5, 0.25])], "count": np.int64(1)}

    monkeypatch.setattr(server.framework, "build_knowledge_base", fake_build)

    response = client.post("/build", json={"sources": ["any.txt"]})

    assert response.status_code == 200
    assert response.json() == {"embeddings": [[0.5, 0.25]], "count": 1}
