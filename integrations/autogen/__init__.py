"""
Semantica × AutoGen Integration
===============================

First-class integration between the Semantica semantic intelligence stack and
`AutoGen <https://github.com/microsoft/autogen>`_ agents.

Public surface
--------------
SemanticaMemory       — ``Memory`` backed by a ``ContextGraph``: recalls stored
                        memories and graph knowledge, expanded along graph edges
SemanticaKGTool       — ``BaseTool`` for querying the context graph
SemanticaDecisionTool — ``BaseTool`` exposing the recorded decision log

Quick start
-----------
    pip install semantica[autogen]

    >>> from integrations.autogen import (
    ...     SemanticaMemory,
    ...     SemanticaKGTool,
    ...     SemanticaDecisionTool,
    ... )

Compatibility
-------------
Requires ``autogen-core >= 0.7.5``. All classes degrade gracefully when
``autogen-core`` is not installed — they are still importable, but
``SemanticaMemory`` operations raise and the tools' ``build()`` returns None.
"""

from ._shared import AUTOGEN_AVAILABLE
from .memory import SemanticaMemory
from .tools import SemanticaDecisionTool, SemanticaKGTool

__all__ = [
    "SemanticaMemory",
    "SemanticaKGTool",
    "SemanticaDecisionTool",
    "AUTOGEN_AVAILABLE",
]

__version__ = "0.1.0"
