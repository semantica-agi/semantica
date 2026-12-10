"""Opt-in withdrawal admission for context-graph snapshot restoration.

Restoring an old snapshot can revive a source version that a deployment has
since withdrawn.  This module implements the *check* half of the opt-in
restore boundary on :meth:`ContextGraph.load_from_file`; the candidate/publication
half lives in :mod:`semantica.context.context_graph`.

The contract is deliberately small and explicit:

* A **candidate binding** is the ``(source, version)`` pair a candidate entity
  represents.  A snapshot may declare it on the node or edge itself, in
  ``metadata``/``properties`` keys ``source_document`` and ``source_version``.
  Without a declaration, the binding is resolved from the store's provenance
  history for that entity id (``ProvenanceEntry.source_document`` plus
  ``metadata["source_version"]`` or ``metadata["version"]``): the current entry
  and the archived ``{entity_id}:v:{...}`` revisions.  Historical evidence is
  never silently replaced by the newest entry: if any recorded revision is
  withdrawn and the snapshot does not say which revision it is,
  :attr:`WithdrawalConflicts.ambiguous` refuses the restore.
* A **withdrawal** is an invalidated provenance entry with
  ``entity_type == "source_version"``: its ``source_document`` names the
  withdrawn source and its version metadata names the withdrawn version.  A
  withdrawal without version metadata applies to every version of that source;
  otherwise it applies to that exact version only.  This is a scope match, not
  a blanket revocation of the store.
* A **revision** is a digest of the store's entries, including the fields the
  withdrawal scan reads.  It is captured before the withdrawal check and
  re-read immediately before publication, so a provenance change during
  candidate preparation refuses the restore instead of publishing against a
  stale view.

The publication boundary is the graph's own lock, in one process.  The
provenance store is read, never written or locked; a store write committed
after the final revision read is outside this boundary.  No cross-process
compare-and-swap, global atomicity or rollback is promised: if an effect
happens during publication and then fails, :class:`RestoreUncertainError` is
raised rather than claiming the previous graph was restored.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..utils.exceptions import ProcessingError, ValidationError

__all__ = [
    "SourceVersion",
    "WithdrawalConflicts",
    "WithdrawalPolicy",
    "RestoreRefusedError",
    "RestoreUncertainError",
    "declared_source_version",
]


@dataclass(frozen=True, order=True)
class SourceVersion:
    """A source identifier plus an optional exact version.

    ``version=None`` means "the source as a whole": as a withdrawal it covers
    every version of the source, and as a candidate binding it means the
    provenance recorded no version for that entity.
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


@dataclass
class WithdrawalConflicts:
    """Applicable withdrawals found while screening one candidate.

    ``withdrawals`` maps each withdrawn source version to the candidate entity
    ids that definitely carry it.  ``ambiguous`` maps an entity id to every
    binding its store history records when some (but not all) of those bindings
    are withdrawn: the snapshot does not say which revision it is, so the safe
    outcome is refusal.  A snapshot can resolve that ambiguity by declaring
    ``source_document``/``source_version`` on the node or edge.
    """

    withdrawals: Dict[SourceVersion, List[str]] = field(default_factory=dict)
    ambiguous: Dict[str, List[SourceVersion]] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.withdrawals or self.ambiguous)


class RestoreRefusedError(ValidationError):
    """Terminal refusal raised *before* any publication effect.

    The live graph, its derived indexes and its retractions are untouched, and
    the caller's provenance store is never modified.  ``reason`` is one of
    ``withdrawn_source_version``, ``ambiguous_source_version``,
    ``input_changed`` or ``provenance_changed``.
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


def declared_source_version(
    *mappings: Optional[Mapping[str, Any]]
) -> Optional[SourceVersion]:
    """Read a binding a snapshot declares for one node or edge.

    Only the explicit keys ``source_document`` and ``source_version`` are
    recognized, so an unrelated ``version`` or ``source`` property (a schema
    version, a database table name) is never mistaken for provenance.
    """
    for mapping in mappings:
        if not isinstance(mapping, Mapping):
            continue
        source = mapping.get("source_document")
        if not isinstance(source, str) or not source.strip():
            continue
        version = mapping.get("source_version")
        if version is not None and not isinstance(version, str):
            raise ValidationError(
                "source_version metadata must be a string or None, got "
                f"{type(version).__name__}"
            )
        return SourceVersion(source, version)
    return None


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

    @classmethod
    def _entry_source_version(cls, entry: Any) -> Optional[SourceVersion]:
        source = getattr(entry, "source_document", None)
        if not source:
            return None
        return SourceVersion(str(source), cls._entry_version(entry))

    def _entries(self) -> List[Any]:
        return list(self._storage.retrieve_all())

    def revision(self) -> str:
        """Opaque digest of the current store contents.

        Any entry added, corrected, invalidated or retyped changes the digest,
        so a caller can compare two revisions to detect provenance movement
        between candidate preparation and publication.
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
                            getattr(entry, "entity_type", None),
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

    @classmethod
    def _withdrawals_from(cls, entries: Iterable[Any]) -> frozenset:
        withdrawn = set()
        for entry in entries:
            if not getattr(entry, "invalidated", False):
                continue
            if getattr(entry, "entity_type", None) != cls.WITHDRAWAL_ENTITY_TYPE:
                continue
            binding = cls._entry_source_version(entry)
            if binding is not None:
                withdrawn.add(binding)
        return frozenset(withdrawn)

    def withdrawn_source_versions(self) -> frozenset:
        """The ``(source, version)`` pairs the store records as withdrawn."""
        return self._withdrawals_from(self._entries())

    @classmethod
    def _historical_bindings(cls, entries: Iterable[Any], entity_ids: Iterable[str]):
        """Map each candidate id to every binding recorded in its history."""
        wanted = {str(entity_id) for entity_id in entity_ids}
        bindings: Dict[str, set] = defaultdict(set)
        for entry in entries:
            entity_id = str(getattr(entry, "entity_id", ""))
            base: Optional[str] = None
            if entity_id in wanted:
                base = entity_id
            elif ":v:" in entity_id:
                # ProvenanceManager archives prior revisions under
                # ``{entity_id}:v:{last_updated}[:counter]``; the archive keeps
                # the pre-update source/version metadata.
                prefix = entity_id.rpartition(":v:")[0]
                if prefix in wanted:
                    base = prefix
            if base is None:
                continue
            binding = cls._entry_source_version(entry)
            if binding is not None:
                bindings[base].add(binding)
        return bindings

    @staticmethod
    def _applies(withdrawal: SourceVersion, candidate: SourceVersion) -> bool:
        if withdrawal.source != candidate.source:
            return False
        return withdrawal.version is None or withdrawal.version == candidate.version

    @staticmethod
    def _covers_declared(withdrawal: SourceVersion, declared: SourceVersion) -> bool:
        """Screen a withdrawal against a binding the snapshot declares.

        A declaration that names only ``source_document`` does not say which
        revision the snapshot holds, so every withdrawal of that document
        covers it.  ``_applies`` reads a version-less candidate as an exact
        binding, which suits history records but would let a declaration with
        no version through while the same snapshot without any declaration is
        refused.
        """
        if withdrawal.source != declared.source:
            return False
        if declared.version is None:
            return True
        return withdrawal.version is None or withdrawal.version == declared.version

    def find_withdrawn(
        self,
        entity_ids: Iterable[str],
        declared: Optional[Mapping[str, SourceVersion]] = None,
    ) -> WithdrawalConflicts:
        """Screen candidate entity ids against the store's withdrawals.

        A declared binding is checked exactly as the snapshot's own statement
        of what it contains.  Otherwise every binding recorded in the entity's
        history is considered: if all recorded bindings are withdrawn the
        candidate is a definite withdrawal match; if only some are, the
        snapshot's revision is ambiguous and the safe outcome is refusal.
        """
        entity_ids = [str(entity_id) for entity_id in entity_ids]
        declared = declared or {}
        entries = self._entries()
        withdrawn = self._withdrawals_from(entries)
        if not withdrawn:
            return WithdrawalConflicts()

        matches: Dict[SourceVersion, List[str]] = defaultdict(list)
        ambiguous: Dict[str, List[SourceVersion]] = {}
        historical = self._historical_bindings(entries, entity_ids)

        for entity_id in entity_ids:
            if entity_id in declared:
                binding = declared[entity_id]
                for withdrawal in withdrawn:
                    if self._covers_declared(withdrawal, binding):
                        matches[withdrawal].append(entity_id)
                continue

            bindings = historical.get(entity_id, set())
            if not bindings:
                continue
            matched = [
                withdrawal
                for withdrawal in withdrawn
                if any(self._applies(withdrawal, binding) for binding in bindings)
            ]
            if not matched:
                continue
            all_matched = all(
                any(self._applies(withdrawal, binding) for withdrawal in withdrawn)
                for binding in bindings
            )
            if all_matched:
                for withdrawal in matched:
                    matches[withdrawal].append(entity_id)
            else:
                ambiguous[entity_id] = sorted(
                    bindings,
                    key=lambda binding: (binding.source, binding.version or ""),
                )

        return WithdrawalConflicts(
            withdrawals=dict(matches),
            ambiguous=ambiguous,
        )
