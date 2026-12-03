"""Execute the pipeline module examples verbatim (#2319).

Each ``Example Usage`` block of the four pipeline modules is parsed with
:class:`doctest.DocTestParser`, compiled in interactive mode and executed
statement by statement against the real ``PipelineBuilder``,
``ExecutionEngine``, ``PipelineTemplateManager`` and ``ResourceScheduler``.
Steps are small deterministic Python handlers, so the examples run offline
without NLP models, network services or GPU hardware. Resource allocations
are released before reserving the same CPU for an individual step.
"""

import contextlib
import doctest
import importlib
import io
import re

import pytest

from semantica.pipeline import (
    Pipeline,
    PipelineBuilder,
    PipelineStatus,
    PipelineStep,
    PipelineTemplate,
    PipelineTemplateManager,
    ResourceScheduler,
    ResourceType,
    StepStatus,
)

_PACKAGE = "semantica.pipeline"
_MODULES = {
    "__init__": _PACKAGE,
    "execution_engine": f"{_PACKAGE}.execution_engine",
    "pipeline_templates": f"{_PACKAGE}.pipeline_templates",
    "resource_scheduler": f"{_PACKAGE}.resource_scheduler",
}
# API that never existed on these classes; the old examples called it.
_RETIRED_API = {
    "__init__": (r"\.add_step\([^)]*\)\.add_step\(", r"engine\.execute\("),
    "execution_engine": (r"\.execute\(", r"\.get_status\("),
    "pipeline_templates": (
        r"create_from_template\(",
        r'get_template\(\s*"knowledge_graph"',
    ),
    "resource_scheduler": (r"register_resource\(", r"allocate_resource\("),
}
_EXAMPLE_BLOCK_RE = re.compile(
    r"^Example Usage:\n(.*?)(?=^\S|\Z)", re.DOTALL | re.MULTILINE
)


def _example_block(module_name):
    module = importlib.import_module(module_name)
    match = _EXAMPLE_BLOCK_RE.search(module.__doc__ or "")
    assert match, f"{module_name} no longer has an Example Usage block"
    return match.group(1)


def _run_example(module_name, **namespace):
    """Execute every example statement and compare any expected doctest output."""
    examples = doctest.DocTestParser().get_examples(_example_block(module_name))
    assert len(examples) >= 5, f"{module_name} example is unexpectedly short"
    for example in examples:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = compile(example.source, f"<{module_name} docstring>", "single")
            exec(code, namespace)
        if example.want:
            assert stdout.getvalue().strip() == example.want.strip(), example.source
    return namespace


@pytest.mark.parametrize("module_name", list(_MODULES.values()))
def test_documented_classes_and_methods_resolve(module_name):
    """Class and method lists only name real, callable attributes."""
    doc = importlib.import_module(module_name).__doc__ or ""
    package = importlib.import_module(_PACKAGE)
    classes = re.findall(r"^    - (\w+): ", doc, re.MULTILINE)
    assert classes, f"{module_name} no longer lists its classes"
    assert all(getattr(package, name, None) is not None for name in classes)

    methods = re.findall(r"^    - (\w+)\.(\w+)\(\): ", doc, re.MULTILINE)
    assert methods, f"{module_name} no longer lists its methods"
    for class_name, method_name in methods:
        owner = getattr(package, class_name)
        assert callable(
            getattr(owner, method_name, None)
        ), f"{class_name}.{method_name}"


@pytest.mark.parametrize("stem", list(_MODULES))
def test_example_no_longer_calls_nonexistent_api(stem):
    example = _example_block(_MODULES[stem])
    for pattern in _RETIRED_API[stem]:
        assert not re.search(pattern, example), pattern


def test_package_example_runs_registered_handlers_through_the_engine():
    ns = _run_example(_MODULES["__init__"])
    pipeline, engine, result = ns["pipeline"], ns["engine"], ns["result"]
    # build() returns the Pipeline; add_step() returned its PipelineStep objects
    assert isinstance(pipeline, Pipeline) and not isinstance(pipeline, PipelineBuilder)
    assert isinstance(ns["split_step"], PipelineStep)
    assert (
        ns["split_step"] is pipeline.steps[0] and ns["count_step"] is pipeline.steps[1]
    )
    assert [step.name for step in pipeline.steps] == ["split", "count"]
    assert ns["count_step"].dependencies == ["split"]
    assert ns["count_step"].config == {"min_length": 4}
    assert [step.handler.__name__ for step in pipeline.steps] == [
        "split_words",
        "count_words",
    ]

    assert result.success is True and result.output == 3 and result.errors == []
    assert result.metrics["steps_executed"] == 2 and result.metrics["steps_failed"] == 0
    assert [step.status for step in pipeline.steps] == [StepStatus.COMPLETED] * 2
    assert engine.get_pipeline_status("long_word_count") is PipelineStatus.COMPLETED
    assert engine.get_progress("long_word_count") == {
        "total_steps": 2,
        "completed_steps": 2,
        "progress_percentage": 100.0,
        "status": "completed",
    }
    assert engine.resource_scheduler.allocations == {}


def test_execution_engine_example_reports_status_progress_and_failure():
    ns = _run_example(_MODULES["execution_engine"])
    pipeline, engine, result = ns["pipeline"], ns["engine"], ns["result"]
    assert [step.name for step in pipeline.steps] == ["scale", "increment"]
    assert pipeline.steps[1].dependencies == ["scale"]
    assert result.success is True and result.output == 13 and result.errors == []
    assert result.metrics["steps_executed"] == 2 and result.metrics["steps_failed"] == 0
    assert [step.status for step in pipeline.steps] == [StepStatus.COMPLETED] * 2
    assert engine.get_pipeline_status("arithmetic") is PipelineStatus.COMPLETED
    assert engine.get_progress("arithmetic") == {
        "total_steps": 2,
        "completed_steps": 2,
        "progress_percentage": 100.0,
        "status": "completed",
    }

    failing, no_retry_engine = ns["failing"], ns["no_retry_engine"]
    failure = ns["failure"]
    assert failure.success is False and failure.output is None
    assert failure.errors == ["bad input"]
    assert failing.steps[0].status is StepStatus.FAILED
    assert isinstance(failing.steps[0].error, ValueError)
    assert no_retry_engine.get_pipeline_status("failing") is PipelineStatus.FAILED
    assert no_retry_engine.get_progress("failing")["completed_steps"] == 0
    # default_max_retries=0 reached the FailureHandler, so no retry was attempted
    assert no_retry_engine.failure_handler.default_max_retries == 0
    assert failure.metrics == {}
    for instance in (engine, no_retry_engine):
        assert instance.resource_scheduler.allocations == {}


def test_templates_example_builds_from_registered_templates_with_overrides():
    ns = _run_example(_MODULES["pipeline_templates"])
    manager, template = ns["manager"], ns["template"]
    builder, pipeline, result = ns["builder"], ns["pipeline"], ns["result"]
    assert isinstance(manager, PipelineTemplateManager)
    assert isinstance(template, PipelineTemplate)
    assert template.name == "kg_construction" and template.config == {"parallelism": 3}
    assert isinstance(builder, PipelineBuilder) and not isinstance(builder, Pipeline)
    assert isinstance(pipeline, Pipeline) and pipeline.name == "kg_from_template"
    # the builder kept the template's step topology and applied both overrides
    assert [(s.name, s.step_type, s.dependencies) for s in pipeline.steps] == [
        ("ingest_sources", "ingest", []),
        ("extract_entities", "extract", ["ingest_sources"]),
        ("extract_relations", "extract", ["ingest_sources"]),
        ("deduplicate", "deduplicate", ["extract_entities"]),
        (
            "resolve_conflicts",
            "resolve_conflicts",
            ["extract_entities", "extract_relations"],
        ),
        ("build_graph", "build_kg", ["deduplicate", "resolve_conflicts"]),
    ]
    assert pipeline.config == {"parallelism": 1}
    assert pipeline.steps[0].config == {"sources": ["a.pdf", "b.md"]}
    assert pipeline.steps[1].config == {"entities": True}
    assert [s.handler.__name__ if s.handler else None for s in pipeline.steps] == [
        "ingest",
        "extract",
        "extract",
        None,
        None,
        "build_kg",
    ]

    assert result.success is True and result.errors == []
    assert result.metrics["steps_executed"] == 6 and result.metrics["steps_failed"] == 0
    assert [step.status for step in pipeline.steps] == [StepStatus.COMPLETED] * 6
    assert result.output["trace"] == [
        "ingest_sources",
        "entities",
        "relations",
        "build_graph",
    ]
    assert result.output["graph"] == {
        "nodes": ["a.pdf:entities", "b.md:entities"],
        "edges": ["a.pdf:relations", "b.md:relations"],
    }

    # the registered custom template is listed by category and buildable
    custom = manager.get_template("sum_values")
    assert isinstance(custom, PipelineTemplate)
    assert custom.metadata == {"category": "math"}
    assert manager.get_template_info("sum_values")["step_count"] == 2
    assert "sum_values" in manager.list_templates()
    sum_builder, sum_pipeline, sum_result = (
        ns["sum_builder"],
        ns["sum_pipeline"],
        ns["sum_result"],
    )
    assert isinstance(sum_builder, PipelineBuilder)
    assert [s.name for s in sum_pipeline.steps] == ["keep", "total"]
    assert sum_pipeline.steps[0].config == {"minimum": 2}
    assert sum_pipeline.steps[1].dependencies == ["keep"]
    assert sum_pipeline.steps[1].handler is sum
    assert sum_result.success is True and sum_result.output == 9
    assert [s.status for s in sum_pipeline.steps] == [StepStatus.COMPLETED] * 2


@pytest.mark.parametrize("cores", [1, 2])
def test_resource_scheduler_example_allocates_and_releases_everything(
    monkeypatch, cores
):
    # Exercise the actual scheduler with a single-core host as well as two cores.
    monkeypatch.setattr("psutil.cpu_count", lambda logical=True: cores)
    ns = _run_example(_MODULES["resource_scheduler"])
    scheduler, allocations = ns["scheduler"], ns["allocations"]
    assert isinstance(scheduler, ResourceScheduler)
    assert scheduler.resources["cpu"].capacity == cores
    assert set(allocations) == {"cpu", "memory"}
    assert {key: a.amount for key, a in allocations.items()} == {
        "cpu": 1,
        "memory": 0.5,
    }
    assert {key: a.resource_type for key, a in allocations.items()} == {
        "cpu": ResourceType.CPU,
        "memory": ResourceType.MEMORY,
    }
    assert all(
        a.pipeline_id == "embedding" and a.step_name is None
        for a in allocations.values()
    )
    step_allocation = ns["step_allocation"]
    assert step_allocation.resource_id == "cpu" and step_allocation.amount == 1
    assert (
        step_allocation.pipeline_id == "embedding"
        and step_allocation.step_name == "store"
    )
    assert ns["usage"]["cpu"]["allocated"] == 1.0
    assert ns["usage"]["memory"]["allocated"] == 0.5
    assert scheduler.allocations == {}
    usage = scheduler.get_resource_usage()
    assert all(item["allocated"] == 0.0 for item in usage.values())
    assert all(item["available"] == item["capacity"] for item in usage.values())
