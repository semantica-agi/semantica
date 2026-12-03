"""Persistence routes: write the live session graph and ontology state to disk.

P0 of the Explorer admin plan. The only lossless round-trip in the codebase is
``ContextGraph.save_to_file`` / ``load_from_file`` (atomic tmp+rename+fsync),
so graph durability is a write-back to the file the session was loaded from.

Ontology admin state (registry / alignments / drafts / proposals / versions)
lives in ``app.state`` dicts — memory-only upstream. This module persists that
state to a JSON sidecar next to the graph file and restores it at startup.

Documented behaviour: retraction/tombstone history lives in memory only and is
cleared by ``load_from_file`` — the recycle-bin graveyard does not survive a
server restart. This is a property of ContextGraph, not of this module.
"""

import asyncio
import json
import logging
import os
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..session import GraphSession
from ..dependencies import get_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Persistence"])

_ONTOLOGY_SIDECAR_NAME = "semantica-ontology-model.json"
_ONTOLOGY_SIDECAR_VERSION = 1


class SaveRequest(BaseModel):
    """Optional body; omit it to save back to the session's source file."""

    path: Optional[str] = None


class SaveResponse(BaseModel):
    status: str
    path: str
    node_count: int
    edge_count: int


def _atomic_write_json(path: str, payload: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Graph durability
# ---------------------------------------------------------------------------


@router.post("/api/graph/save", response_model=SaveResponse)
async def save_graph(
    body: Optional[SaveRequest] = None,
    session: GraphSession = Depends(get_session),
) -> SaveResponse:
    """Atomically write the live graph to its source file (or an explicit path)."""
    target = body.path if body and body.path else session.source_path
    if not target:
        raise HTTPException(
            status_code=409,
            detail=(
                "Session has no source path (in-memory session). "
                "Pass {\"path\": \"...\"} to save to an explicit file."
            ),
        )
    stats = session.get_stats()
    # save_to_file is atomic (tempfile + os.replace + fsync); run it off the
    # event loop so a large graph does not block the API.
    await asyncio.to_thread(session.graph.save_to_file, target)
    return SaveResponse(
        status="saved",
        path=str(target),
        node_count=int(stats.get("node_count", 0)),
        edge_count=int(stats.get("edge_count", 0)),
    )


# ---------------------------------------------------------------------------
# Ontology state sidecar (P0: drafts/proposals/registry survive restarts)
# ---------------------------------------------------------------------------


def ontology_sidecar_path(session: Optional[GraphSession]) -> Optional[str]:
    """Sidecar lives next to the graph file; None for in-memory sessions."""
    if session is None or not session.source_path:
        return None
    return os.path.join(os.path.dirname(session.source_path), _ONTOLOGY_SIDECAR_NAME)


def save_ontology_state(request: Request) -> Optional[str]:
    """Dump the five ontology state containers to the sidecar. Best effort."""
    # K3 事故修复:进程启动时 sidecar 载入失败的进程,内存状态不可信——
    # 禁止其 autosave 用空/残缺内存覆盖磁盘上的好数据(须人工恢复后重启)
    if getattr(request.app.state, "_ontology_sidecar_unloaded", False):
        return None
    session = getattr(request.app.state, "session", None)
    path = ontology_sidecar_path(session)
    if not path:
        return None
    try:
        payload = _build_ontology_payload(request)
        _atomic_write_json(path, payload)
        return path
    except Exception:  # noqa: BLE001 — persistence must never break a request
        logger.warning("ontology sidecar save failed", exc_info=True)
        return None


def _build_ontology_payload(request: Request) -> dict:
    """K6-M6: 载荷构造独立出来——autosave 先序列化比对,相同则跳写。"""
    from .ontology import (
        _get_alignment_store,
        _get_drafts,
        _get_proposals,
        _get_registry,
        _get_versions,
    )

    return {
        "version": _ONTOLOGY_SIDECAR_VERSION,
        "registry": {k: v.model_dump() for k, v in _get_registry(request).items()},
        "alignments": {k: v.model_dump() for k, v in _get_alignment_store(request).items()},
        "drafts": {k: v.model_dump() for k, v in _get_drafts(request).items()},
        "proposals": {k: v.model_dump() for k, v in _get_proposals(request).items()},
        "versions": {
            k: [entry.model_dump() for entry in entries]
            for k, entries in _get_versions(request).items()
        },
    }


def load_ontology_state(app) -> Optional[str]:
    """Restore ontology state from the sidecar at startup. Best effort."""
    session = getattr(app.state, "session", None)
    path = ontology_sidecar_path(session)
    if not path or not os.path.isfile(path):
        return None
    try:
        from .ontology import (
            OntologyAlignment,
            OntologyEntry,
            DraftResponse,
            ProposalResponse,
            VersionEntry,
        )

        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if payload.get("version") != _ONTOLOGY_SIDECAR_VERSION:
            logger.warning("ontology sidecar version mismatch: %s", payload.get("version"))
            app.state._ontology_sidecar_unloaded = True
            return None
        app.state.ontology_registry = {
            k: OntologyEntry.model_validate(v) for k, v in payload.get("registry", {}).items()
        }
        app.state.ontology_alignments = {
            k: OntologyAlignment.model_validate(v) for k, v in payload.get("alignments", {}).items()
        }
        app.state.ontology_drafts = {
            k: DraftResponse.model_validate(v) for k, v in payload.get("drafts", {}).items()
        }
        app.state.ontology_proposals = {
            k: ProposalResponse.model_validate(v) for k, v in payload.get("proposals", {}).items()
        }
        app.state.ontology_versions = {
            k: [VersionEntry.model_validate(entry) for entry in entries]
            for k, entries in payload.get("versions", {}).items()
        }
        restore_versions_from_db(app)
        return path
    except Exception:  # noqa: BLE001 — startup must survive a corrupt sidecar
        logger.warning("ontology sidecar load failed", exc_info=True)
        # K3 事故修复:载入失败标记进程态——autosave 不得用空内存覆盖磁盘好数据
        app.state._ontology_sidecar_unloaded = True
        return None


_ontology_sidecar_cache: Dict[str, str] = {}


def _versions_db_path(session: Optional[GraphSession]) -> Optional[str]:
    """Published-version SQLite DB lives next to the graph file."""
    if session is None or not session.source_path:
        return None
    return os.path.join(os.path.dirname(session.source_path), "semantica-ontology-versions.db")


def save_published_version_snapshot(
    session: GraphSession,
    ontology_uri: str,
    version_label: str,
    summary: str,
    structure: Dict[str, list],
) -> Optional[Dict]:
    """Persist an immutable, checksummed snapshot of a published version.

    Uses OntologyVersionManager + SQLiteVersionStorage — the original semantica
    mechanism for ontology content snapshots (the workflow sidecar above only
    covers drafts/proposals, which the manager was never designed to store).
    Best effort: a snapshot failure is logged, publish still succeeds.
    """
    path = _versions_db_path(session)
    if not path:
        return None
    try:
        from ...change_management.managers import OntologyVersionManager

        manager = OntologyVersionManager(storage_path=path)
        # 累计 structure:上一快照 ∪ 本次 diff(V3 实证:纯增量快照使 checksum
        # 只保证增量完整性,无法代表版本时点的本体全貌)
        cumulative = {
            "classes": list(structure.get("classes", [])),
            "properties": list(structure.get("properties", [])),
            "individuals": list(structure.get("individuals", [])),
            "axioms": list(structure.get("axioms", [])),
        }
        try:
            for meta in manager.list_versions():
                prev = manager.get_version(meta.get("label"))
                if not prev or prev.get("ontology_iri") != ontology_uri:
                    continue
                prev_structure = prev.get("structure") or {}
                for key in cumulative:
                    for term in prev_structure.get(key, []) or []:
                        if term not in cumulative[key]:
                            cumulative[key].append(term)
        except Exception:  # noqa: BLE001 — 退化为本批增量,不阻塞发布
            logger.debug("cumulative structure merge failed", exc_info=True)
        snapshot = manager.create_snapshot(
            {
                "uri": ontology_uri,
                "structure": cumulative,
            },
            version_label=version_label,
            # ChangeLogEntry validates author as an email — real author goes to
            # the description; the account is a fixed service identity.
            author="admin@semantica.local",
            description=summary or f"publish {version_label}",
            metadata={"ontology_uri": ontology_uri},
        )
        return snapshot
    except Exception:  # noqa: BLE001
        logger.warning("published-version snapshot failed", exc_info=True)
        return None


def restore_versions_from_db(app) -> Optional[str]:
    """Rebuild app.state.ontology_versions from the SQLite snapshot store.

    Called after the sidecar load so the checksummed store wins as the source
    of truth for published versions (sidecar drafts/proposals are unaffected).
    """
    session = getattr(app.state, "session", None)
    path = _versions_db_path(session)
    if not path or not os.path.isfile(path):
        return None
    try:
        from .ontology import VersionEntry
        from ...change_management.managers import OntologyVersionManager

        manager = OntologyVersionManager(storage_path=path)
        grouped: Dict[str, list] = {}
        for meta in manager.list_versions():
            label = meta.get("label")
            # list_all() returns a projection without ontology_iri/structure —
            # fetch the full snapshot JSON per label via storage.get().
            snap = manager.get_version(label) if label else None
            if not snap:
                continue
            uri = snap.get("ontology_iri") or ""
            grouped.setdefault(uri, []).append(
                VersionEntry(
                    version_id=snap.get("label") or "",
                    ontology_uri=uri,
                    state="published",
                    author=snap.get("author") or "",
                    date=snap.get("timestamp") or "",
                    diff_summary=snap.get("structure") or {},
                )
            )
        if grouped:
            app.state.ontology_versions = grouped
        return path
    except Exception:  # noqa: BLE001
        logger.warning("published-version restore failed", exc_info=True)
        return None


def ontology_autosave(request: Request):
    """Yield dependency: after any /api/ontology request, persist the sidecar.

    Attached to the ontology router only. Deliberately ``async`` so the
    post-response save runs on the event loop — the same single thread that
    mutates the ontology state dicts — which serializes the snapshot against
    concurrent mutations (a threadpool run here could iterate a dict while
    another request resizes it). A content cache skips identical writes so
    read-heavy endpoints do not touch disk.
    """
    yield
    try:
        # K6-M6 修复:此前实现是"先写盘再读回比对",缓存永不跳过——每个
        # /api/ontology 请求(含 GET)都 tmp+fsync+rename 一遍。现在先序列化
        # 比对,内容相同才真的不碰磁盘(docstring 承诺的语义)。
        if getattr(request.app.state, "_ontology_sidecar_unloaded", False):
            return
        session = getattr(request.app.state, "session", None)
        path = ontology_sidecar_path(session)
        if not path:
            return
        payload = _build_ontology_payload(request)
        content = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        if _ontology_sidecar_cache.get(path) == content:
            return
        _atomic_write_json(path, payload)
        _ontology_sidecar_cache[path] = content
    except Exception:  # noqa: BLE001 — persistence must never break a request
        logger.warning("ontology autosave failed", exc_info=True)


class PersistResponse(BaseModel):
    status: str
    path: Optional[str] = None


@router.post("/api/ontology/persist", response_model=PersistResponse)
async def persist_ontology(request: Request) -> PersistResponse:
    """Explicitly persist ontology admin state to the sidecar."""
    path = save_ontology_state(request)
    if getattr(request.app.state, "_ontology_sidecar_unloaded", False):
        raise HTTPException(
            status_code=409,
            detail="Sidecar 未载入(进程启动时载入失败,禁止覆盖磁盘数据)。请修复/还原 sidecar 后重启进程再试。",
        )
    if not path:
        raise HTTPException(
            status_code=409,
            detail="No sidecar path: session has no source file. Load the graph via --graph first.",
        )
    return PersistResponse(status="saved", path=path)
