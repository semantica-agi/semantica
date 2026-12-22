"""
Semantica Explorer : FastAPI Dependencies

Provides ``Depends()``-compatible callables for injecting the
current ``GraphSession`` into route handlers, and for enforcing API-key
authentication on protected routes. WebSocket manager access is handled
directly via ``app.state.ws_manager``.
"""

from fastapi import HTTPException, Request, status

from ..context.agent_memory import AgentMemory
from ..utils.api_auth import (  # noqa: F401  (re-exported for existing importers)
    _api_key_header,
    anonymous_access_allowed,
    get_expected_api_key,
    is_valid_api_key,
    require_auth,
)
from .markdown_resources import MarkdownResourceRegistry
from .session import GraphSession


def get_session(request: Request) -> GraphSession:
    """Retrieve the GraphSession stored on ``app.state``."""
    if not hasattr(request.app.state, "session") or request.app.state.session is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GraphSession not initialized."
        )
    return request.app.state.session


def get_markdown_resources(request: Request) -> MarkdownResourceRegistry:
    """Retrieve the Markdown resource registry stored on ``app.state``."""
    resources = getattr(request.app.state, "markdown_resources", None)
    if resources is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Markdown resources are not initialized.",
        )
    return resources


def get_agent_memory(request: Request) -> AgentMemory:
    """Retrieve the optional AgentMemory configured for Explorer."""
    memory = getattr(request.app.state, "agent_memory", None)
    if memory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AgentMemory is not configured for this Explorer instance.",
        )
    return memory
