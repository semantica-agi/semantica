"""Tell a file path from inline content passed to the same parser argument."""

from pathlib import Path
from typing import Any, Optional


def resolve_file_path(value: Any) -> Optional[Path]:
    """Return ``value`` as a ``Path`` if it is a ``Path`` or names an existing file.

    Parsers accept either a file path or the content itself. Inline content
    longer than the OS file name limit makes ``Path(value).exists()`` raise
    ``OSError`` (``File name too long``) instead of returning False, so such
    strings are treated as content here.
    """
    if isinstance(value, Path):
        return value
    if not isinstance(value, str):
        return None
    try:
        candidate = Path(value)
        return candidate if candidate.is_file() else None
    except (OSError, ValueError):
        return None
