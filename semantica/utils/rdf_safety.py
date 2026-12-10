"""
Guards against rdflib features that dereference remote resources.

rdflib resolves some references in untrusted input by fetching them itself,
with no SSRF filtering, no timeout and automatic redirect following, and it
offers no switch to turn that off:

* The JSON-LD parser loads every ``@context`` given as a string (a remote
  context reference; relative references and ``file:`` IRIs resolve to local
  files) and every ``@import`` inside a context.
* The SPARQL engine evaluates ``SERVICE <iri> { ... }`` by sending the inner
  query to that IRI.

The helpers below reject such input before it reaches rdflib.
"""

import json
from typing import Any, Optional, Union

__all__ = [
    "is_jsonld_format",
    "reject_remote_jsonld_contexts",
    "reject_sparql_service",
]


def is_jsonld_format(rdf_format: Optional[str]) -> bool:
    """Return True if rdflib would parse *rdf_format* with its JSON-LD parser.

    Resolution goes through rdflib's plugin registry, so every alias rdflib
    accepts (``json-ld``, ``application/ld+json``, ...) is recognised. An
    unknown or empty format returns False.
    """
    if not rdf_format:
        return False
    try:
        from rdflib import plugin
        from rdflib.parser import Parser
        from rdflib.plugins.parsers.jsonld import JsonLDParser
    except ImportError:  # pragma: no cover - rdflib is a core dependency
        return False
    try:
        parser_cls = plugin.get(rdf_format, Parser)
    except plugin.PluginException:
        return False
    return isinstance(parser_cls, type) and issubclass(parser_cls, JsonLDParser)


def _check_context_value(value: Any) -> None:
    if isinstance(value, str):
        raise ValueError(
            "JSON-LD documents may not reference external contexts "
            f"('@context': {value!r}); inline the context as a JSON object instead."
        )
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                raise ValueError(
                    "JSON-LD documents may not reference external contexts "
                    f"('@context' entry {item!r}); inline the context as a "
                    "JSON object instead."
                )


def _check_pairs(pairs: list) -> dict:
    # Called by json.loads for every JSON object, innermost first, with the raw
    # key/value pairs -- duplicate keys included, so a later duplicate cannot
    # mask an earlier external reference.
    for key, value in pairs:
        if key == "@context":
            _check_context_value(value)
        elif key == "@import":
            raise ValueError(
                "JSON-LD documents may not use '@import' to load external contexts."
            )
    return dict(pairs)


def _walk(node: Any) -> None:
    if isinstance(node, dict):
        _check_pairs(list(node.items()))
        for value in node.values():
            _walk(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _walk(item)


def reject_remote_jsonld_contexts(data: Union[str, bytes, bytearray, Any]) -> None:
    """Reject a JSON-LD document that would make rdflib load a context.

    Every JSON object in the document is inspected. A ``@context`` whose
    value is a string, or a list containing a string, is rejected (any
    string: absolute IRIs, relative references and ``file:`` IRIs are all
    dereferenced by rdflib), as is any ``@import``. Inline object contexts,
    including nested and scoped ones, are allowed.

    Args:
        data: The raw document (``str``/``bytes``) or an already-decoded
            JSON value.

    Raises:
        ValueError: If the document references an external context, or if
            raw input is not valid JSON (fail closed: a document this check
            cannot read is not handed to rdflib).
    """
    if isinstance(data, (str, bytes, bytearray)):
        try:
            json.loads(data, object_pairs_hook=_check_pairs)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(f"Invalid JSON-LD document: {exc}") from exc
        return
    _walk(data)


def _contains_service(node: Any) -> bool:
    from pyparsing import ParseResults
    from rdflib.plugins.sparql.parserutils import CompValue

    stack = [node]
    while stack:
        current = stack.pop()
        if isinstance(current, CompValue):
            if current.name == "ServiceGraphPattern":
                return True
            # dict.values() reads the raw entries; CompValue.get/[] would try
            # to resolve them against an evaluation context.
            stack.extend(dict.values(current))
        elif isinstance(current, dict):
            stack.extend(current.values())
        elif isinstance(current, (ParseResults, list, tuple)):
            stack.extend(current)
    return False


def reject_sparql_service(query: Any) -> None:
    """Reject a SPARQL query or update that contains a ``SERVICE`` clause.

    The query is parsed with rdflib's own SPARQL grammar and the resulting
    syntax tree is searched for ``ServiceGraphPattern`` nodes, so the check
    sees ``SERVICE`` wherever rdflib would evaluate it (sub-queries,
    ``EXISTS`` filters, ``SERVICE SILENT``, variable endpoints) and is not
    fooled by IRIs or literals that merely contain the word ``service``.

    Prepared ``Query``/``Update`` objects are checked by walking their
    algebra. A string that rdflib cannot parse as either a query or an update
    is passed through unchanged: rdflib's own parser will reject it with the
    same syntax error before anything is evaluated.

    Raises:
        ValueError: If the query contains a ``SERVICE`` clause.
    """
    from rdflib.plugins.sparql.parser import parseQuery, parseUpdate

    tree: Any = None
    if isinstance(query, (str, bytes)):
        text = query.decode("utf-8") if isinstance(query, bytes) else query
        for parse in (parseQuery, parseUpdate):
            try:
                tree = parse(text)
                break
            except Exception:
                continue
        if tree is None:
            return
    else:
        tree = getattr(query, "algebra", query)

    if _contains_service(tree):
        raise ValueError("SPARQL SERVICE (federated query) clauses are not permitted.")
