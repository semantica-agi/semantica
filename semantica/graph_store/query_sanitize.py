"""
Shared identifier validation for Cypher/SPARQL query builders.

Node labels, relationship types, and property keys can't be bound as query
parameters the way values can, so any such identifier that reaches a query
string unvalidated is a direct injection point (GHSA-482h-hw99-h62p).
`age_store.py` already validates its labels/relationship types this way;
this module generalizes that pattern for reuse across the other graph
store backends without introducing an import cycle with `graph_store.py`
or `methods.py`.
"""

import re

from ..utils.exceptions import ValidationError

# Matched with ``fullmatch`` (not ``match`` with a ``$`` anchor): ``$`` also
# matches just before a trailing newline, so a name with one appended would
# otherwise pass.
_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def sanitize_identifier(name: str, kind: str = "identifier") -> str:
    """Validate a Cypher/SPARQL label, relationship type, or property key.

    Only alphanumeric/underscore identifiers starting with a letter or
    underscore are allowed.
    """
    if not isinstance(name, str) or not _IDENTIFIER_RE.fullmatch(name):
        raise ValidationError(
            f"Invalid {kind}: {name!r}. Must start with a letter or "
            "underscore and contain only alphanumeric characters and "
            "underscores."
        )
    return name


def sanitize_limit(limit) -> int:
    """Validate a value that will be interpolated into a ``LIMIT`` clause.

    ``LIMIT`` is interpolated directly into the query string by several
    backends, so the ``limit: int`` type hint (unenforced at runtime) is not
    enough. Coerces to ``int`` (so only digits can reach the query) and
    requires a non-negative value. No upper bound is imposed: callers such
    as the CLI pass ``sys.maxsize`` to mean "everything".
    """
    if isinstance(limit, bool):
        raise ValidationError(f"Invalid limit: {limit!r}")
    try:
        value = int(limit)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(f"Invalid limit: {limit!r}") from exc
    if value < 0:
        raise ValidationError(f"Invalid limit: {limit!r}. Must be non-negative.")
    return value
