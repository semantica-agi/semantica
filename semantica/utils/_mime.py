"""MIME helpers shared by the email parser and the email ingestor."""

from email.message import Message
from typing import Iterator, Tuple


def is_attachment(part: Message) -> bool:
    """Return True unless *part* is inline or has no disposition.

    RFC 2183 section 2.8 treats unrecognized disposition types as attachments.
    A comment may follow the type: ``inline (comment)``.
    """
    disposition = part.get_content_disposition()
    return bool(disposition) and not disposition.startswith("inline")


def walk_parts(
    message: Message, attached: bool = False
) -> Iterator[Tuple[Message, bool]]:
    """Yield every part like ``walk()``, and whether an attached message holds it."""
    yield message, attached
    if message.is_multipart():
        attached = attached or (
            message.get_content_maintype() == "message" and is_attachment(message)
        )
        for part in message.get_payload():
            yield from walk_parts(part, attached)


def attachment_bytes(part: Message) -> bytes:
    """Return the content of *part*.

    ``get_payload(decode=True)`` is None for an attached message, whose payload
    is a list of messages. A multipart container is returned whole.
    """
    if not part.is_multipart():
        return part.get_payload(decode=True)
    is_message = part.get_content_maintype() == "message"
    items = part.get_payload() if is_message else [part]
    try:
        return b"".join(item.as_bytes() for item in items)
    except UnicodeEncodeError:
        # Parsed from str: non-ASCII text is still text, not bytes
        text = "".join(item.as_string() for item in items)
        return text.encode("utf-8", errors="surrogateescape")
