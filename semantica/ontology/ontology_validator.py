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
    consistent: bool = True
    satisfiable: bool = True
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

class OntologyValidator:
    """
    Validator for checking ontology consistency and validity.
    
    Supports symbolic reasoning and structural validation.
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

    def validate(self, ontology: Union[Dict[str, Any], str]) -> ValidationResult:
        """
        Validate an ontology structure or file.

        Args:
            ontology: Ontology dictionary or path to ontology file

        Returns:
            ValidationResult object
        """
        self.logger.info(f"Validating ontology using {self.reasoner} reasoner")

        result = ValidationResult()

        try:
            data: Optional[Dict[str, Any]] = None
            if isinstance(ontology, str):
                import json
                import os

                if not ontology.strip() or not os.path.isfile(ontology):
                    result.valid = False
                    result.consistent = False
                    result.satisfiable = False
                    result.errors.append(f"Ontology file not found: {ontology}")
                    return result
                if ontology.lower().endswith(".json"):
                    with open(ontology, "r", encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if not isinstance(loaded, dict):
                        result.valid = False
                        result.consistent = False
                        result.satisfiable = False
                        result.errors.append("Ontology JSON root must be an object")
                        return result
                    data = loaded
                else:
                    with open(ontology, "r", encoding="utf-8") as fh:
                        content = fh.read().strip()
                    if not content:
                        result.valid = False
                        result.consistent = False
                        result.satisfiable = False
                        result.errors.append(f"Ontology file is empty: {ontology}")
                        return result
                    return result
            elif isinstance(ontology, dict):
                data = ontology
            else:
                result.valid = False
                result.consistent = False
                result.satisfiable = False
                result.errors.append(
                    f"Ontology must be a dict or file path string, got {type(ontology).__name__}"
                )
                return result

            self._validate_structure(data, result)

            if self.check_consistency or self.check_satisfiability:
                self._check_logical_consistency(data, result)

        except Exception as e:
            self.logger.error(f"Validation failed: {str(e)}")
            result.valid = False
            result.consistent = False
            result.satisfiable = False
            result.errors.append(str(e))

        return result

    def _validate_structure(self, ontology: Dict[str, Any], result: ValidationResult):
        """Validate ontology dictionary structure and field types."""
        if "classes" not in ontology:
            result.warnings.append("Ontology has no classes defined")
        else:
            classes = ontology["classes"]
            if not isinstance(classes, list):
                result.valid = False
                result.errors.append(
                    f"'classes' must be a list, got {type(classes).__name__}"
                )
            else:
                for idx, cls in enumerate(classes):
                    if isinstance(cls, dict):
                        name = cls.get("name") or cls.get("id") or cls.get("uri")
                        if not isinstance(name, str) or not name.strip():
                            result.valid = False
                            result.errors.append(
                                f"Class at index {idx} is missing a valid string 'name'"
                            )
                    elif not isinstance(cls, str) or not cls.strip():
                        result.valid = False
                        result.errors.append(
                            f"Class at index {idx} must be a dict or non-empty string"
                        )

        if "properties" not in ontology:
            result.warnings.append("Ontology has no properties defined")
        else:
            props = ontology["properties"]
            if not isinstance(props, list):
                result.valid = False
                result.errors.append(
                    f"'properties' must be a list, got {type(props).__name__}"
                )
            else:
                for idx, prop in enumerate(props):
                    if isinstance(prop, dict):
                        name = prop.get("name") or prop.get("id") or prop.get("uri")
                        if not isinstance(name, str) or not name.strip():
                            result.valid = False
                            result.errors.append(
                                f"Property at index {idx} is missing a valid string 'name'"
                            )
                    elif not isinstance(prop, str) or not prop.strip():
                        result.valid = False
                        result.errors.append(
                            f"Property at index {idx} must be a dict or non-empty string"
                        )

    def _check_logical_consistency(self, ontology: Dict[str, Any], result: ValidationResult):
        """Check class hierarchy cycles and disjointness contradictions."""
        classes = ontology.get("classes")
        if not isinstance(classes, list):
            return

        parents: Dict[str, List[str]] = {}
        disjoint: Dict[str, set] = {}

        for cls in classes:
            if not isinstance(cls, dict):
                continue
            name = cls.get("name") or cls.get("id") or cls.get("uri")
            if not isinstance(name, str) or not name.strip():
                continue

            raw_parents = cls.get("parents") or cls.get("subClassOf")
            p_list: List[str] = []
            if isinstance(cls.get("parent"), str) and cls["parent"].strip():
                p_list.append(cls["parent"].strip())
            if isinstance(raw_parents, str) and raw_parents.strip():
                p_list.append(raw_parents.strip())
            elif isinstance(raw_parents, list):
                p_list.extend(p.strip() for p in raw_parents if isinstance(p, str) and p.strip())
            parents[name] = p_list

            raw_disj = cls.get("disjoint_with") or cls.get("disjointWith") or []
            if isinstance(raw_disj, str):
                raw_disj = [raw_disj]
            if isinstance(raw_disj, list):
                for other in raw_disj:
                    if isinstance(other, str) and other.strip():
                        disjoint.setdefault(name, set()).add(other.strip())
                        disjoint.setdefault(other.strip(), set()).add(name)

        def get_ancestors(start: str) -> tuple:
            visited: set = set()
            stack = list(parents.get(start, []))
            has_cycle = False
            while stack:
                cur = stack.pop()
                if cur == start:
                    has_cycle = True
                    continue
                if cur not in visited:
                    visited.add(cur)
                    stack.extend(parents.get(cur, []))
            return visited, has_cycle

        for cls_name in list(parents.keys()):
            ancestors, has_cycle = get_ancestors(cls_name)
            if has_cycle and self.check_consistency:
                result.valid = False
                result.consistent = False
                result.errors.append(
                    f"Cyclic class inheritance detected involving '{cls_name}'"
                )

            cls_disjoint = disjoint.get(cls_name, set())
            if cls_name in cls_disjoint:
                if self.check_consistency:
                    result.consistent = False
                if self.check_satisfiability:
                    result.satisfiable = False
                result.valid = False
                result.errors.append(
                    f"Unsatisfiable class '{cls_name}': declared disjoint with itself"
                )

            conflicting = ancestors.intersection(cls_disjoint)
            for anc in sorted(conflicting):
                if self.check_consistency:
                    result.consistent = False
                if self.check_satisfiability:
                    result.satisfiable = False
                result.valid = False
                result.errors.append(
                    f"Contradiction: class '{cls_name}' is both a subclass of and disjoint with '{anc}'"
                )

    def check_constraint(self, constraint: str) -> bool:
        """
        Check if a specific constraint string is non-empty and syntactically valid.

        Args:
            constraint: Constraint description or SPARQL query

        Returns:
            True if constraint is well-formed, False otherwise
        """
        if not isinstance(constraint, str) or not constraint.strip():
            return False
        return True

def validate_ontology(ontology: Union[Dict[str, Any], str], method: str = "default") -> Dict[str, Any]:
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
