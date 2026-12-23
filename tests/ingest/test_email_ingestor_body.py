"""Regression tests: attachments and trailing inline parts must not replace the body."""

import email
from email.message import EmailMessage

from semantica.ingest import EmailIngestor


def _message():
    msg = EmailMessage()
    msg["From"] = "alice@example.com"
    msg["To"] = "bob@example.com"
    msg["Subject"] = "Quarterly Financial Review"
    msg.set_content("Hi Bob,\nPlease review the Q4 numbers before Friday.\n")
    msg.add_alternative(
        "<p>Hi Bob,</p><p>Please review the <b>Q4 numbers</b> before Friday.</p>",
        subtype="html",
    )
    return msg


def _process(raw):
    ingestor = EmailIngestor()
    try:
        return ingestor.process_email(email.message_from_bytes(raw))
    finally:
        ingestor.attachment_processor.cleanup_attachments()


def test_uppercase_attachment_disposition_is_an_attachment_not_the_body():
    msg = _message()
    msg.add_attachment(
        "account,amount\nrevenue,391000\n", subtype="plain", filename="q4.txt"
    )
    raw = msg.as_bytes().replace(
        b"Content-Disposition: attachment", b"Content-Disposition: ATTACHMENT"
    )
    assert b"Content-Disposition: ATTACHMENT" in raw

    data = _process(raw)
    assert "Please review the Q4 numbers" in data.body_text
    assert "account,amount" not in data.body_text
    assert [a["filename"] for a in data.attachments] == ["q4.txt"]


def test_trailing_inline_part_does_not_replace_the_body():
    msg = _message()
    msg.add_attachment(
        "Legal disclaimer footer text.",
        subtype="plain",
        disposition="inline",
        filename="disclaimer.txt",
    )
    msg.add_attachment(
        "<p>Legal disclaimer HTML footer.</p>",
        subtype="html",
        disposition="inline",
        filename="disclaimer.html",
    )

    data = _process(msg.as_bytes())
    assert "Please review the Q4 numbers" in data.body_text
    assert "Legal disclaimer" not in data.body_text
    assert "<b>Q4 numbers</b>" in data.body_html
    assert "Legal disclaimer" not in data.body_html


def test_attached_message_is_an_attachment_not_the_body():
    forwarded = _message()
    forwarded.add_attachment(b"%PDF", "application", "pdf", filename="inner.pdf")
    msg = EmailMessage()
    msg["From"] = "alice@example.com"
    msg["Subject"] = "See attached"
    msg.make_mixed()
    msg.add_attachment(forwarded, filename="old.eml")
    msg.add_attachment("My own text.\n", disposition="inline")

    data = _process(msg.as_bytes())
    assert data.body_text == "My own text.\n"
    assert data.body_html == ""
    assert [a["filename"] for a in data.attachments] == ["old.eml", "inner.pdf"]
    assert data.attachments[0]["size"] > 0


def test_unknown_disposition_is_an_attachment_not_the_body():
    msg = EmailMessage()
    msg["From"] = "alice@example.com"
    msg.make_mixed()
    msg.add_attachment("a,b\n", filename="data.txt")
    msg.add_attachment("My own text.\n", disposition="inline")
    raw = msg.as_bytes().replace(
        b"Content-Disposition: attachment", b"Content-Disposition: x-attachment"
    )

    data = _process(raw)
    assert data.body_text == "My own text.\n"
    assert [a["filename"] for a in data.attachments] == ["data.txt"]
