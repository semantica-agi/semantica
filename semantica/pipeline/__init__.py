"""
Pipeline and Orchestration Module

This module provides comprehensive pipeline construction and orchestration capabilities,
enabling the creation, execution, validation, and management of complex data processing
workflows with error handling, parallelism, and resource scheduling.

Key Features:
    - Pipeline construction DSL for building workflows
    - Pipeline execution engine with status tracking
    - Error handling and retry mechanisms
    - Parallel execution management
    - Resource allocation and scheduling
    - Pipeline validation and testing
    - Pre-built pipeline templates
    - Progress tracking and monitoring
    - Failure recovery strategies

Main Classes:
    - PipelineBuilder: Pipeline construction DSL
    - ExecutionEngine: Pipeline execution engine
    - FailureHandler: Error handling and retry mechanisms
    - ParallelismManager: Parallel execution management
    - ResourceScheduler: Resource allocation and scheduling
    - PipelineValidator: Pipeline validation and testing
    - PipelineTemplateManager: Pre-built pipeline templates
    - Pipeline: Pipeline definition dataclass
    - PipelineStep: Pipeline step definition dataclass

Main Methods:
    - PipelineBuilder.register_step_handler(): Bind a handler callable to a step type
    - PipelineBuilder.add_step(): Add a step and return the new PipelineStep
    - PipelineBuilder.build(): Validate the steps and return the Pipeline
    - ExecutionEngine.execute_pipeline(): Run a Pipeline and return an ExecutionResult
    - ExecutionEngine.get_pipeline_status(): Return the status for a pipeline name
    - ExecutionEngine.get_progress(): Return step completion counts for a pipeline name

Example Usage:
    >>> from semantica.pipeline import ExecutionEngine, PipelineBuilder, PipelineStatus

    >>> def split_words(text):
    ...     return text.split()
    >>> def count_words(words, min_length=1):
    ...     return len([word for word in words if len(word) >= min_length])

    >>> builder = PipelineBuilder()
    >>> builder.register_step_handler("split", split_words)
    >>> builder.register_step_handler("count", count_words)
    >>> # add_step() returns the PipelineStep it created, not the builder, so steps
    >>> # are added one statement at a time. Step config keys are passed to the
    >>> # handler as keyword arguments.
    >>> split_step = builder.add_step("split", "split")
    >>> count_step = builder.add_step(
    ...     "count", "count", dependencies=["split"], min_length=4
    ... )
    >>> count_step.config
    {'min_length': 4}
    >>> pipeline = builder.build("long_word_count")  # build() returns the Pipeline
    >>> pipeline.name, [step.name for step in pipeline.steps]
    ('long_word_count', ['split', 'count'])
    >>> engine = ExecutionEngine()
    >>> result = engine.execute_pipeline(pipeline, data="the quick brown fox jumps")
    >>> (result.success, result.output)
    (True, 3)
    >>> engine.get_pipeline_status("long_word_count") is PipelineStatus.COMPLETED
    True

Author: Semantica Contributors
License: MIT
"""

from .execution_engine import (
    ExecutionEngine,
    ExecutionResult,
    PipelineStatus,
    ProgressTracker,
)
from .failure_handler import (
    ErrorRecovery,
    ErrorSeverity,
    FailureHandler,
    FailureRecovery,
    FallbackHandler,
    RetryHandler,
    RetryPolicy,
    RetryStrategy,
)
from .parallelism_manager import (
    ParallelExecutionResult,
    ParallelExecutor,
    ParallelismManager,
    Task,
)
from .pipeline_builder import (
    Pipeline,
    PipelineBuilder,
    PipelineSerializer,
    PipelineStep,
    StepStatus,
)
from .pipeline_templates import PipelineTemplate, PipelineTemplateManager
from .pipeline_validator import PipelineValidator, ValidationResult
from .resource_scheduler import (
    Resource,
    ResourceAllocation,
    ResourceScheduler,
    ResourceType,
)

__all__ = [
    # Pipeline construction
    "PipelineBuilder",
    "Pipeline",
    "PipelineStep",
    "StepStatus",
    "PipelineSerializer",
    # Execution
    "ExecutionEngine",
    "ExecutionResult",
    "PipelineStatus",
    "ProgressTracker",
    # Failure handling
    "FailureHandler",
    "RetryHandler",
    "FallbackHandler",
    "ErrorRecovery",
    "RetryPolicy",
    "RetryStrategy",
    "ErrorSeverity",
    "FailureRecovery",
    # Parallelism
    "ParallelismManager",
    "ParallelExecutor",
    "Task",
    "ParallelExecutionResult",
    # Resource management
    "ResourceScheduler",
    "Resource",
    "ResourceAllocation",
    "ResourceType",
    # Validation
    "PipelineValidator",
    "ValidationResult",
    # Templates
    "PipelineTemplateManager",
    "PipelineTemplate",
]
