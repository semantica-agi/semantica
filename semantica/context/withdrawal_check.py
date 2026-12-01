"""Opt-in withdrawal admission for context-graph snapshot restoration.

Restoring an old snapshot can revive a source version that a deployment has
since withdrawn.  This module implements the *check* half of the opt-in
restore boundary on :meth:`ContextGraph.load_from_file`; the candidate/publication
half lives in :mod:`semantica.context.context_graph`.

The contract is deliberately small and explicit:

* A **candidate binding** is the ``(source, version)`` pair the caller's
  provenance store currently records for an entity id present in the snapshot
  (``ProvenanceEntry.source_document`` plus ``metadata["source_version"]`` or
  ``metadata["version"]``).  Entities without a store entry, or without a
  source document, have no binding and are not screened.
* A **withdrawal** is an invalidated provenance entry with
  ``entity_type == "source_version"``: its ``source_document`` names the
  withdrawn source and its version metadata names the withdrawn version.  A
  withdrawal without version metadata applies to every version of that source;
  otherwise it applies to that exact version only.  This is a scope match, not
  a blanket revocation of the store.
* A **revision** is a digest of the store's entries.  It is captured before the
  withdrawal check and re-read immediately before publication, so a provenance
  change during candidate preparation refuses the restore instead of publishing
  against a stale view.

The publication boundary is the graph's own lock, in one process.  No
cross-process compare-and-swap, global atomicity or rollback is promised: if an
effect happens during publication and then fails, :class:`RestoreUncertainError`
is raised rather than claiming the previous graph was restored.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..utils.exceptions import ProcessingError, ValidationError

__all__ = [
    "SourceVersion",
    "WithdrawalPolicy",
    "RestoreRefusedError",
    "RestoreUncertainError",
]


@dataclass(frozen=True, order=True)
class SourceVersion:
    """A source identifier plus an optional exact version.

    ``version=None`` means "the source as a whole": as a withdrawal it covers
    every version of the source, and as a candidate binding it means the store
    did not record a version for that entity.
    """

    source: str
    version: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValidationError(
                "SourceVersion.source must be a non-empty string, "
                f"got {self.source!r}"
            )
        if self.version is not None and not isinstance(self.version, str):
            raise ValidationError(
                "SourceVersion.version must be a string or None, "
                f"got {type(self.version).__name__}"
            )

    def __str__(self) -> str:
        return (
            f"{self.source}@{self.version}" if self.version is not None else self.source
        )


class RestoreRefusedError(ValidationError):
    """Terminal refusal raised *before* any publication effect.

    The live graph, its derived indexes and its retractions are untouched, and
    the caller's provenance store is never modified.  ``reason`` is one of
    ``withdrawn_source_version``, ``input_changed`` or ``provenance_changed``.
    """

    def __init__(self, message: str, *, reason: str, **details: Any):
        super().__init__(message, validation_context={"reason": reason}, **details)
        self.reason = reason


class RestoreUncertainError(ProcessingError):
    """An effect happened during publication and the outcome is unknown.

    This is deliberately distinct from :class:`RestoreRefusedError` and from
    malformed-input errors: no rollback is claimed, and the caller must re-read
    the graph (or restore a known-good snapshot) before serving it.
    """

    def __init__(self, message: str, **details: Any):
        super().__init__(
            message,
            processing_context={"state": "uncertain", "stage": "publication"},
            stage="publication",
            **details,
        )


class WithdrawalPolicy:
    """Read candidate bindings, withdrawals and a revision from a store.

    ``store`` may be a :class:`~semantica.provenance.ProvenanceManager` or any
    ``ProvenanceStorage`` (in-memory or SQLite); anything exposing ``retrieve``
    and ``retrieve_all`` with the same entry shape works too.  The policy only
    ever reads the store.
    """

    WITHDRAWAL_ENTITY_TYPE = "source_version"
    VERSION_METADATA_KEYS = ("source_version", "version")

    def __init__(self, store: Any):
        storage = getattr(store, "storage", store)
        if not callable(getattr(storage, "retrieve", None)) or not callable(
            getattr(storage, "retrieve_all", None)
        ):
            raise ValidationError(
                "provenance_store must be a ProvenanceManager or a "
                "ProvenanceStorage exposing retrieve()/retrieve_all(), got "
                f"{type(store).__name__}"
            )
        self._storage = storage

    @classmethod
    def _entry_version(cls, entry: Any) -> Optional[str]:
        metadata = getattr(entry, "metadata", None)
        if not isinstance(metadata, dict):
            return None
        for key in cls.VERSION_METADATA_KEYS:
            value = metadata.get(key)
            if value is None:
                continue
            if not isinstance(value, str):
                raise ValidationError(
                    "provenance version metadata must be a string, got "
                    f"{type(value).__name__} for entity "
                    f"{getattr(entry, 'entity_id', None)!r}"
                )
            return value
        return None

    def _entries(self) -> List[Any]:
        return list(self._storage.retrieve_all())

    def revision(self) -> str:
        """Opaque digest of the current store contents.

        Any entry added, corrected or invalidated changes the digest, so a
        caller can compare two revisions to detect provenance movement between
        candidate preparation and publication.
        """
        digest = hashlib.sha256()
        rows: List[Tuple[str, str]] = []
        for entry in self._entries():
            rows.append(
                (
                    str(getattr(entry, "entity_id", "")),
                    json.dumps(
                        [
                            getattr(entry, "sequence_id", None),
                            getattr(entry, "checksum", None),
                            getattr(entry, "previous_checksum", None),
                            getattr(entry, "source_document", None),
                            getattr(entry, "invalidated", None),
                            getattr(entry, "invalidated_at_time", None),
                            getattr(entry, "last_updated", None),
                            getattr(entry, "metadata", None),
                        ],
                        sort_keys=True,
                        default=str,
                    ),
                )
            )
        for entity_id, payload in sorted(rows):
            digest.update(entity_id.encode("utf-8"))
            digest.update(b"\x00")
            digest.update(payload.encode("utf-8"))
            digest.update(b"\x00")
        return digest.hexdigest()

    def withdrawn_source_versions(self) -> frozenset:
        """The ``(source, version)`` pairs the store records as withdrawn."""
        withdrawn = set()
        for entry in self._entries():
            if not getattr(entry, "invalidated", False):
                continue
            if getattr(entry, "entity_type", None) != self.WITHDRAWAL_ENTITY_TYPE:
                continue
            source = getattr(entry, "source_document", None)
            if not source:
                continue
            withdrawn.add(SourceVersion(str(source), self._entry_version(entry)))
        return frozenset(withdrawn)

    def bindings(self, entity_ids: Iterable[str]) -> Dict[str, SourceVersion]:
        """Map candidate entity ids to their recorded ``(source, version)``."""
        resolved: Dict[str, SourceVersion] = {}
        for entity_id in entity_ids:
            entry = self._storage.retrieve(entity_id)
            if entry is None:
                continue
            source = getattr(entry, "source_document", None)
            if not source:
                continue
            resolved[str(entity_id)] = SourceVersion(
                str(source), self._entry_version(entry)
            )
        return resolved

    @staticmethod
    def _applies(withdrawal: SourceVersion, candidate: SourceVersion) -> bool:
        if withdrawal.source != candidate.source:
            return False
        return withdrawal.version is None or withdrawal.version == candidate.version

    def find_withdrawn(
        self, entity_ids: Iterable[str]
    ) -> Dict[SourceVersion, List[str]]:
        """Return applicable withdrawals and the candidate entities behind them."""
        withdrawn = self.withdrawn_source_versions()
        if not withdrawn:
            return {}
        conflicts: Dict[SourceVersion, List[str]] = {}
        for entity_id, binding in self.bindings(entity_ids).items():
            for withdrawal in withdrawn:
                if self._applies(withdrawal, binding):
                    conflicts.setdefault(withdrawal, []).append(entity_id)
        return conflicts
