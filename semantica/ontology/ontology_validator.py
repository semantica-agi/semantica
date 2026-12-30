"""
Ontology Validation Module

This module provides validation capabilities for generated ontologies using
symbolic reasoners (HermiT, Pellet) and structural checks.

Key Features:
    - Consistency checking
    - Satisfiability checking
    - Constraint validation
    - Structural integrity validation
"""

from typing import Any, Dict, List, Optional, Union
from dataclasses import dataclass, field

from ..utils.logging import get_logger


# ─────────────────────────────────────────────────────────────────────────────
# SHACL Validation Models
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class SHACLViolation:
    """Represents a single SHACL constraint violation."""
    focus_node: str
    result_path: Optional[str] = None
    constraint: str = ""
    severity: str = "Violation"
    message: Optional[str] = None
    value: Optional[str] = None
    shape: Optional[str] = None
    explanation: Optional[str] = None
    # Real constraint parameters extracted from the source shape (sh:sourceShape),
    # used to render accurate plain-English explanations.
    min_count: Optional[int] = None
    max_count: Optional[int] = None
    datatype: Optional[str] = None
    class_: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "focus_node": self.focus_node,
            "result_path": self.result_path,
            "constraint": self.constraint,
            "severity": self.severity,
            "message": self.message,
            "value": self.value,
            "shape": self.shape,
            "explanation": self.explanation,
            "min_count": self.min_count,
            "max_count": self.max_count,
            "datatype": self.datatype,
            "class_": self.class_,
        }


@dataclass
class SHACLValidationReport:
    """Structured SHACL validation report with machine-readable violations and explanations."""
    conforms: bool
    violations: List[SHACLViolation] = field(default_factory=list)
    warnings: List[SHACLViolation] = field(default_factory=list)
    infos: List[SHACLViolation] = field(default_factory=list)
    raw_report: Optional[str] = None

    @property
    def violation_count(self) -> int:
        return len(self.violations)

    @property
    def warning_count(self) -> int:
        return len(self.warnings)

    def summary(self) -> str:
        if self.conforms:
            return "Graph conforms to all SHACL constraints."
        return f"Graph does NOT conform: {self.violation_count} violation(s)."

    def explain_violations(self) -> None:
        """Populate a plain-English explanation on every violation. No LLM call."""
        _TEMPLATES = {
            "MinCountConstraintComponent": (
                "Node <{focus_node}> is missing required property <{path}>. "
                "At least {min_count} value(s) are required."
            ),
            "MaxCountConstraintComponent": (
                "Node <{focus_node}> has too many values for <{path}>. "
                "At most {max_count} value(s) are allowed."
            ),
            "DatatypeConstraintComponent": (
                "Node <{focus_node}> has value '{value}' for <{path}> "
                "but the expected datatype is {datatype}."
            ),
            "ClassConstraintComponent": (
                "Node <{focus_node}> has value '{value}' for <{path}> "
                "but it must be an instance of {class_}."
            ),
            "InConstraintComponent": (
                "Node <{focus_node}> has value '{value}' for <{path}> "
                "which is not in the allowed set."
            ),
            "PatternConstraintComponent": (
                "Node <{focus_node}> has value '{value}' for <{path}> "
                "which does not match the required pattern."
            ),
            "ClosedConstraintComponent": (
                "Node <{focus_node}> has undeclared property <{path}> "
                "which is not allowed by the closed shape."
            ),
        }
        for v in self.violations + self.warnings + self.infos:
            tmpl = None
            for key, tpl in _TEMPLATES.items():
                if key in (v.constraint or ""):
                    tmpl = tpl
                    break
            if tmpl is None:
                v.explanation = (
                    f"Node <{v.focus_node}> failed constraint "
                    f"{v.constraint or '(unknown)'}"
                    + (f" on property <{v.result_path}>." if v.result_path else ".")
                )
                continue
            v.explanation = tmpl.format(
                focus_node=v.focus_node,
                path=v.result_path or "",
                value=v.value or "",
                min_count=v.min_count if v.min_count is not None else "?",
                max_count=v.max_count if v.max_count is not None else "?",
                datatype=v.datatype or "the expected datatype",
                class_=v.class_ or "the required class",
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "conforms": self.conforms,
            "violation_count": self.violation_count,
            "warning_count": self.warning_count,
            "violations": [v.to_dict() for v in self.violations],
            "warnings": [v.to_dict() for v in self.warnings],
            "infos": [v.to_dict() for v in self.infos],
        }


def run_shacl_validation(
    data_graph_str: str,
    shacl_str: str,
    data_graph_format: str = "turtle",
    shacl_format: str = "turtle",
) -> SHACLValidationReport:
    """
    Run pySHACL validation and return a structured SHACLValidationReport.

    Args:
        data_graph_str: Serialized data graph string.
        shacl_str: Serialized SHACL shapes string.
        data_graph_format: RDF format of data_graph_str (default "turtle").
        shacl_format: RDF format of shacl_str — "turtle", "json-ld", or "nt"
                      (default "turtle").

    Raises ImportError if pyshacl or rdflib are not installed
    (install with: pip install semantica[shacl]).
    """
    try:
        import pyshacl
    except ImportError as exc:
        raise ImportError(
            "pyshacl is required for SHACL validation. "
            "Install it with: pip install semantica[shacl]"
        ) from exc

    try:
        import rdflib
    except ImportError as exc:
        raise ImportError(
            "rdflib is required for SHACL validation. "
            "Install it with: pip install rdflib"
        ) from exc

    data_g = rdflib.Graph()
    data_g.parse(data=data_graph_str, format=data_graph_format)

    _fmt_map = {
        "turtle": "turtle", "ttl": "turtle",
        "json-ld": "json-ld", "jsonld": "json-ld", "json_ld": "json-ld",
        "n-triples": "nt", "ntriples": "nt", "nt": "nt",
    }
    shacl_g = rdflib.Graph()
    shacl_g.parse(data=shacl_str, format=_fmt_map.get(shacl_format.lower().strip(), shacl_format))

    conforms, results_graph, results_text = pyshacl.validate(
        data_g,
        shacl_graph=shacl_g,
        inference="none",
        abort_on_first=False,
    )

    violations: List[SHACLViolation] = []
    warnings: List[SHACLViolation] = []
    infos: List[SHACLViolation] = []

    SH = rdflib.Namespace("http://www.w3.org/ns/shacl#")
    for result in results_graph.subjects(rdflib.RDF.type, SH.ValidationResult):
        focus = str(results_graph.value(result, SH.focusNode) or "")
        path_node = results_graph.value(result, SH.resultPath)
        path = str(path_node) if path_node is not None else None
        sev_node = results_graph.value(result, SH.resultSeverity)
        sev_str = str(sev_node).split("#")[-1] if sev_node is not None else "Violation"
        msg_node = results_graph.value(result, SH.resultMessage)
        msg = str(msg_node) if msg_node is not None else None
        val_node = results_graph.value(result, SH.value)
        val = str(val_node) if val_node is not None else None
        src_node = results_graph.value(result, SH.sourceConstraintComponent)
        constraint = str(src_node).split("#")[-1] if src_node is not None else ""
        shape_node = results_graph.value(result, SH.sourceShape)
        shape = str(shape_node) if shape_node is not None else None

        # Look up the real constraint parameters from the source shape so that
        # explain_violations can render accurate values instead of placeholders.
        # Note: sh:qualifiedMinCount / sh:qualifiedMaxCount are not handled here;
        # such violations fall back to the "?" placeholder in explain_violations.
        min_count: Optional[int] = None
        max_count: Optional[int] = None
        datatype: Optional[str] = None
        class_: Optional[str] = None
        if shape_node is not None:
            min_node = shacl_g.value(shape_node, SH.minCount)
            if min_node is not None:
                try:
                    min_count = int(str(min_node))
                except (TypeError, ValueError):
                    min_count = None
            max_node = shacl_g.value(shape_node, SH.maxCount)
            if max_node is not None:
                try:
                    max_count = int(str(max_node))
                except (TypeError, ValueError):
                    max_count = None
            dt_node = shacl_g.value(shape_node, SH.datatype)
            datatype = str(dt_node) if dt_node is not None else None
            cls_node = shacl_g.value(shape_node, SH["class"])
            class_ = str(cls_node) if cls_node is not None else None

        v = SHACLViolation(
            focus_node=focus,
            result_path=path,
            constraint=constraint,
            severity=sev_str,
            message=msg,
            value=val,
            shape=shape,
            min_count=min_count,
            max_count=max_count,
            datatype=datatype,
            class_=class_,
        )
        if sev_str == "Violation":
            violations.append(v)
        elif sev_str == "Warning":
            warnings.append(v)
        else:
            infos.append(v)

    return SHACLValidationReport(
        conforms=conforms,
        violations=violations,
        warnings=warnings,
        infos=infos,
        raw_report=results_text,
    )


def _run_pyshacl(
    data_graph_str: str,
    shacl_str: str,
    data_graph_format: str = "turtle",
    shacl_format: str = "turtle",
) -> SHACLValidationReport:
    """Backward-compatible alias for :func:`run_shacl_validation`."""
    return run_shacl_validation(
        data_graph_str,
        shacl_str,
        data_graph_format=data_graph_format,
        shacl_format=shacl_format,
    )

@dataclass
class ValidationResult:
    """Result of an ontology validation operation."""
    valid: bool = True
    # None means the check did not run, so callers do not read a pass
    # for something that was never examined.
    consistent: Optional[bool] = None
    satisfiable: Optional[bool] = None
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


# Names that may appear as a property domain/range without being classes
# defined in the ontology: XML Schema datatypes, OWL built-ins, and any
# prefixed name or IRI (which refers to an external vocabulary).
_BUILTIN_REFERENCES = frozenset({
    "string", "integer", "boolean", "number", "date", "dateTime",
    "float", "double", "decimal", "anyURI", "langString",
    "owl:Thing", "owl:Nothing", "rdfs:Resource", "rdfs:Literal",
    "xsd:string", "xsd:integer", "xsd:boolean", "xsd:decimal",
    "xsd:float", "xsd:double", "xsd:date", "xsd:dateTime", "xsd:anyURI",
})


def _reference_names(value: Any) -> Optional[List[str]]:
    """Return the referenced names in a field, or None if it is not a string or a list of strings."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return list(value)
    return None


def _is_external_reference(name: str) -> bool:
    """True for built-ins, prefixed names (``xsd:string``) and IRIs."""
    return name in _BUILTIN_REFERENCES or ":" in name or "/" in name


class OntologyValidator:
    """
    Validator for checking ontology consistency and validity.

    Consistency and satisfiability are checked structurally, from the class
    hierarchy declared in the ontology dict (``parent`` / ``subClassOf`` and
    ``disjoint_with``). No external reasoner is required, so these checks run
    offline. They cannot prove full OWL consistency (that needs individuals
    and a real reasoner); they catch the contradictions that can be read off
    the declared hierarchy, which is what the flags report.
    """

    def __init__(self,
                 reasoner: str = "hermit",
                 check_consistency: bool = True,
                 check_satisfiability: bool = True,
                 **kwargs):
        """
        Initialize the validator.

        Args:
            reasoner: Reasoner to use ('hermit', 'pellet', 'auto')
            check_consistency: Whether to check logical consistency
            check_satisfiability: Whether to check class satisfiability
            **kwargs: Additional configuration
        """
        self.logger = get_logger("ontology_validator")
        self.reasoner = reasoner
        self.check_consistency = check_consistency
        self.check_satisfiability = check_satisfiability
        self.config = kwargs

    def validate(
        self, ontology: Union[Dict[str, Any], str], **kwargs
    ) -> ValidationResult:
        """
        Validate an ontology structure or file.

        Args:
            ontology: Ontology dictionary or path to ontology file (JSON or YAML)
            **kwargs: check_consistency / check_satisfiability override the
                constructor flags for this call; other options are ignored

        Returns:
            ValidationResult object. ``valid`` is False when any error was
            recorded; ``consistent`` is False when the declared hierarchy
            contradicts itself; ``satisfiable`` is False when some class
            cannot have instances under the declared hierarchy.
        """
        self.logger.info(f"Validating ontology using {self.reasoner} reasoner")

        result = ValidationResult()

        try:
            if isinstance(ontology, dict):
                data = ontology
            elif isinstance(ontology, str):
                data = self._load_ontology_file(ontology, result)
                if data is None:
                    return result
            else:
                result.valid = False
                result.errors.append(
                    "Ontology must be a dict or a file path, got "
                    f"{type(ontology).__name__}."
                )
                return result

            classes, _properties = self._validate_structure(data, result)

            if kwargs.get("check_consistency", self.check_consistency):
                result.consistent = True
                self._check_consistency(classes, result)

            if kwargs.get("check_satisfiability", self.check_satisfiability):
                result.satisfiable = True
                self._check_satisfiability(classes, result)

            if result.errors:
                result.valid = False

        except Exception as e:
            self.logger.error(f"Validation failed: {str(e)}")
            result.valid = False
            result.errors.append(str(e))

        return result

    def _load_ontology_file(
        self, path: str, result: ValidationResult
    ) -> Optional[Dict[str, Any]]:
        """Load an ontology dict from a JSON or YAML file path. Returns None on failure."""
        from pathlib import Path

        file_path = Path(path)
        if not file_path.exists():
            result.valid = False
            result.errors.append(f"Ontology file not found: {path}")
            return None

        text = file_path.read_text(encoding="utf-8")
        parse_error = None
        try:
            import json

            data = json.loads(text)
        except ValueError as exc:
            parse_error = exc
            data = None
        if data is None:
            try:
                import yaml
            except ImportError:
                result.valid = False
                result.errors.append(
                    f"Could not parse ontology file {path} as JSON ({parse_error}) "
                    "and PyYAML is not installed, so YAML could not be tried."
                )
                return None
            try:
                data = yaml.safe_load(text)
            except Exception as exc:  # yaml.YAMLError and friends
                first_line = str(exc).splitlines()[0] if str(exc) else "parse error"
                result.valid = False
                result.errors.append(
                    f"Could not parse ontology file {path} as JSON or YAML: "
                    f"{first_line}"
                )
                return None
        if not isinstance(data, dict):
            result.valid = False
            result.errors.append(
                f"Ontology file {path} does not contain a JSON/YAML object."
            )
            return None
        return data

    def _validate_structure(
        self, ontology: Dict[str, Any], result: ValidationResult
    ) -> tuple:
        """Check the ontology dict shape. Returns (classes, properties) indexed by name."""
        classes: Dict[str, Dict[str, Any]] = {}
        properties: Dict[str, Dict[str, Any]] = {}

        raw_classes = ontology.get("classes")
        if raw_classes is None:
            result.errors.append("Ontology has no classes defined")
        elif not isinstance(raw_classes, list):
            result.errors.append(
                "Ontology 'classes' must be a list, got "
                f"{type(raw_classes).__name__}."
            )
        else:
            for index, entry in enumerate(raw_classes):
                self._index_entry(entry, index, "class", classes, result)

        raw_properties = ontology.get("properties")
        if raw_properties is None:
            result.warnings.append("Ontology has no properties defined")
        elif not isinstance(raw_properties, list):
            result.errors.append(
                "Ontology 'properties' must be a list, got "
                f"{type(raw_properties).__name__}."
            )
        else:
            for index, entry in enumerate(raw_properties):
                self._index_entry(entry, index, "property", properties, result)

        self._check_references(classes, properties, result)
        return classes, properties

    def _index_entry(
        self,
        entry: Any,
        index: int,
        kind: str,
        index_out: Dict[str, Dict[str, Any]],
        result: ValidationResult,
    ) -> None:
        """Index one class/property entry by name, recording structural errors."""
        if not isinstance(entry, dict):
            result.errors.append(
                f"{kind.capitalize()} at index {index} must be a dict, got "
                f"{type(entry).__name__}."
            )
            return
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            if isinstance(entry.get("uri"), str) and entry["uri"].strip():
                result.warnings.append(
                    f"{kind.capitalize()} at index {index} has a uri but no name, "
                    "so it cannot be referenced by other entries."
                )
            else:
                result.errors.append(
                    f"{kind.capitalize()} at index {index} has no name."
                )
            return
        if name in index_out:
            result.errors.append(f"Duplicate {kind} name: '{name}'.")
            return
        index_out[name] = entry

    def _check_references(
        self,
        classes: Dict[str, Dict[str, Any]],
        properties: Dict[str, Dict[str, Any]],
        result: ValidationResult,
    ) -> None:
        """Check that parents, disjointness, domains and ranges resolve to known classes."""
        for name, entry in classes.items():
            for field_name in ("parent", "subClassOf", "subclassOf", "parent_class"):
                if entry.get(field_name) is None:
                    continue
                refs = _reference_names(entry[field_name])
                if refs is None:
                    result.errors.append(
                        f"Class '{name}' field '{field_name}' must be a string or a "
                        "list of strings."
                    )
                    continue
                for ref in refs:
                    if ref not in classes and not _is_external_reference(ref):
                        result.errors.append(
                            f"Class '{name}' has unknown parent '{ref}'."
                        )
            for field_name in ("disjoint_with", "disjointWith"):
                if field_name not in entry:
                    continue
                refs = _reference_names(entry[field_name])
                if refs is None:
                    result.errors.append(
                        f"Class '{name}' field '{field_name}' must be a string or a "
                        "list of strings."
                    )
                    continue
                for ref in refs:
                    if ref not in classes and not _is_external_reference(ref):
                        result.errors.append(
                            f"Class '{name}' is declared disjoint with unknown "
                            f"class '{ref}'."
                        )

        for name, entry in properties.items():
            for field_name in ("domain", "range"):
                if field_name not in entry:
                    continue
                refs = _reference_names(entry[field_name])
                if refs is None:
                    result.errors.append(
                        f"Property '{name}' field '{field_name}' must be a string or "
                        "a list of strings."
                    )
                    continue
                for ref in refs:
                    if ref not in classes and not _is_external_reference(ref):
                        result.errors.append(
                            f"Property '{name}' {field_name} references unknown "
                            f"class '{ref}'."
                        )

    def _hierarchy(self, classes: Dict[str, Dict[str, Any]]) -> tuple:
        """Return (parents, disjoint) maps with disjointness treated as symmetric."""
        parents: Dict[str, set] = {}
        disjoint: Dict[str, set] = {name: set() for name in classes}
        for name, entry in classes.items():
            seen = set()
            for field_name in ("parent", "subClassOf", "subclassOf", "parent_class"):
                refs = (
                    _reference_names(entry.get(field_name))
                    if field_name in entry
                    else None
                )
                if refs:
                    seen.update(ref for ref in refs if ref in classes)
            parents[name] = seen
            for field_name in ("disjoint_with", "disjointWith"):
                refs = (
                    _reference_names(entry.get(field_name))
                    if field_name in entry
                    else None
                )
                if refs:
                    for ref in refs:
                        if ref in classes:
                            disjoint[name].add(ref)
                            disjoint[ref].add(name)
        return parents, disjoint

    def _ancestors(self, name: str, parents: Dict[str, set]) -> set:
        """All transitive parents of a class (cycle-safe)."""
        found: set = set()
        stack = list(parents.get(name, ()))
        while stack:
            current = stack.pop()
            if current in found:
                continue
            found.add(current)
            stack.extend(parents.get(current, ()))
        return found

    def _check_consistency(
        self, classes: Dict[str, Dict[str, Any]], result: ValidationResult
    ) -> None:
        """Flag hierarchy contradictions: cycles, self-disjointness, and a class that is both a subclass of and disjoint with the same class."""
        parents, disjoint = self._hierarchy(classes)

        for name in classes:
            if name in disjoint.get(name, set()):
                result.consistent = False
                result.errors.append(
                    f"Class '{name}' is declared disjoint with itself."
                )

        # Subclass cycles: A -> B -> A makes the two classes equivalent, so
        # the declared hierarchy contradicts itself.
        visiting: set = set()
        visited: set = set()

        def visit(node: str, trail: List[str]) -> None:
            if node in visited:
                return
            if node in visiting:
                cycle = trail[trail.index(node):] + [node]
                result.consistent = False
                result.errors.append(
                    "Subclass hierarchy contains a cycle: " + " -> ".join(cycle)
                )
                return
            visiting.add(node)
            for parent in parents.get(node, ()):
                visit(parent, trail + [node])
            visiting.discard(node)
            visited.add(node)

        for name in classes:
            visit(name, [])

        for name in classes:
            for ancestor in self._ancestors(name, parents):
                if ancestor in disjoint.get(name, set()):
                    result.consistent = False
                    result.errors.append(
                        f"Class '{name}' is both a subclass of '{ancestor}' "
                        f"and declared disjoint with '{ancestor}'."
                    )

    def _check_satisfiability(
        self, classes: Dict[str, Dict[str, Any]], result: ValidationResult
    ) -> None:
        """Flag classes that cannot have instances: a class (or two of its ancestors) declared disjoint with each other."""
        parents, disjoint = self._hierarchy(classes)

        for name in classes:
            group = {name} | self._ancestors(name, parents)
            if any(member in disjoint.get(member, set()) for member in group):
                result.satisfiable = False
                result.errors.append(
                    f"Class '{name}' is unsatisfiable: it is declared "
                    "disjoint with itself or with one of its ancestors."
                )
                continue
            conflict = None
            for first in sorted(group):
                for second in sorted(group):
                    if first < second and second in disjoint.get(first, set()):
                        conflict = (first, second)
                        break
                if conflict:
                    break
            if conflict:
                result.satisfiable = False
                if name in conflict:
                    other = conflict[0] if conflict[1] == name else conflict[1]
                    result.errors.append(
                        f"Class '{name}' is unsatisfiable: it is a subclass "
                        f"of '{other}' and declared disjoint with '{other}'."
                    )
                else:
                    result.errors.append(
                        f"Class '{name}' is unsatisfiable: '{conflict[0]}' and "
                        f"'{conflict[1]}' are disjoint, but '{name}' is a "
                        "subclass of both."
                    )

    def check_constraint(self, constraint: str) -> bool:
        """
        Check if a specific constraint holds.

        Args:
            constraint: Constraint description or SPARQL query

        Returns:
            True only if the constraint is a well-formed SPARQL query.
            Anything else (an empty string, a plain description, or text
            that does not parse as SPARQL) returns False, because there is
            nothing checkable to confirm. A description is not a query, so
            it can never be confirmed to hold.
        """
        if not isinstance(constraint, str) or not constraint.strip():
            return False
        text = constraint.strip()
        try:
            from rdflib.plugins.sparql import prepareQuery

            try:
                prepareQuery(text)
            except Exception:
                return False
            return True
        except ImportError:
            pass
        # rdflib is not installed: fall back to a structural check.
        upper = text.upper()
        keywords = ("SELECT", "ASK", "CONSTRUCT", "DESCRIBE")
        if not any(upper.startswith(word) for word in keywords):
            return False
        return text.count("{") == text.count("}") and "?" in text


def validate_ontology(
    ontology: Union[Dict[str, Any], str], method: str = "default"
) -> Dict[str, Any]:
    """
    Convenience wrapper for ontology validation.

    Args:
        ontology: Ontology to validate
        method: Validation method

    Returns:
        Dictionary representation of validation result
    """
    validator = OntologyValidator()
    result = validator.validate(ontology)

    return {
        "valid": result.valid,
        "consistent": result.consistent,
        "satisfiable": result.satisfiable,
        "errors": result.errors,
        "warnings": result.warnings
    }
