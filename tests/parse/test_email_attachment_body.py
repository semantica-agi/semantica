"""Regression tests ensuring email attachments do not replace message bodies."""

from email.message import EmailMessage

from semantica.parse import EmailParser, parse_email


def _build_message_with_attachments():
    msg = EmailMessage()
    msg["From"] = "alice@example.com"
    msg["To"] = "bob@example.com"
    msg["Subject"] = "Quarterly Financial Review"
    msg.set_content("Hi Bob,\nPlease review the Q4 numbers before Friday.\n")
    msg.add_alternative(
        "<p>Hi Bob,</p><p>Please review the <b>Q4 numbers</b> before Friday.</p>",
        subtype="html",
    )
    msg.add_attachment(
        "account,amount\nrevenue,391000\n",
        subtype="plain",
        filename="q4_summary.txt",
    )
    msg.add_attachment(
        "<html><body><h1>Appendix Invoice</h1></body></html>",
        subtype="html",
        filename="invoice.html",
    )
    return msg


def test_extract_attachments_false_preserves_plain_and_html_body(tmp_path):
    """Disabling attachment extraction must keep text/HTML attachments out of body."""
    eml_path = tmp_path / "quarterly.eml"
    eml_path.write_bytes(_build_message_with_attachments().as_bytes())

    parsed = EmailParser().parse_email(eml_path, extract_attachments=False)
    assert "Please review the Q4 numbers" in parsed.body.text
    assert "account,amount" not in parsed.body.text
    assert "<b>Q4 numbers</b>" in parsed.body.html
    assert "Appendix Invoice" not in parsed.body.html
    assert parsed.body.attachments == []

    # Also verify via convenience function with bytes input
    via_helper = parse_email(eml_path.read_bytes(), extract_attachments=False)
    assert "Please review the Q4 numbers" in via_helper.body.text
    assert via_helper.body.attachments == []


def test_uppercase_attachment_disposition_extracted_and_not_body():
    """Upper-case Content-Disposition: ATTACHMENT must be treated as an attachment."""
    raw = (
        _build_message_with_attachments()
        .as_bytes()
        .replace(b"Content-Disposition: attachment", b"Content-Disposition: ATTACHMENT")
    )
    assert b"Content-Disposition: ATTACHMENT" in raw

    parsed_with = EmailParser().parse_email(raw, extract_attachments=True)
    assert "Please review the Q4 numbers" in parsed_with.body.text
    assert "account,amount" not in parsed_with.body.text
    assert "<b>Q4 numbers</b>" in parsed_with.body.html
    assert "Appendix Invoice" not in parsed_with.body.html
    assert [a["filename"] for a in parsed_with.body.attachments] == [
        "q4_summary.txt",
        "invoice.html",
    ]

    parsed_without = EmailParser().parse_email(raw, extract_attachments=False)
    assert "Please review the Q4 numbers" in parsed_without.body.text
    assert "<b>Q4 numbers</b>" in parsed_without.body.html
    assert parsed_without.body.attachments == []


def test_later_inline_part_does_not_replace_real_body():
    """A trailing inline text/HTML part must not overwrite the primary message body."""
    msg = EmailMessage()
    msg["From"] = "alice@example.com"
    msg["To"] = "bob@example.com"
    msg["Subject"] = "Release Notes"
    msg.set_content("Primary message body for the release.\n")
    msg.add_alternative("<p>Primary HTML body for the release.</p>", subtype="html")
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

    parsed = EmailParser().parse_email(msg.as_bytes())
    assert "Primary message body" in parsed.body.text
    assert "Legal disclaimer" not in parsed.body.text
    assert "Primary HTML body" in parsed.body.html
    assert "Legal disclaimer" not in parsed.body.html


def _message_with_forward_before_body():
    """A mixed message whose first part is an attached email with its own file."""
    forwarded = EmailMessage()
    forwarded["Subject"] = "Old thread"
    forwarded.set_content("Forwarded text.\n")
    forwarded.add_alternative("<p>Forwarded HTML.</p>", subtype="html")
    forwarded.add_attachment(b"%PDF", "application", "pdf", filename="inner.pdf")

    msg = EmailMessage()
    msg["From"] = "alice@example.com"
    msg["Subject"] = "See attached"
    msg.make_mixed()
    msg.add_attachment(forwarded, filename="old.eml")
    msg.add_attachment("My own text.\n", disposition="inline")
    return msg


def test_attached_message_is_an_attachment_not_the_body():
    """An attached message keeps its bytes, and its text never becomes the body."""
    raw = _message_with_forward_before_body().as_bytes()

    body = EmailParser().parse_email(raw).body
    assert body.text == "My own text.\n"
    assert body.html is None
    assert [a["filename"] for a in body.attachments] == ["old.eml", "inner.pdf"]
    forwarded = body.attachments[0]
    assert b"Forwarded text." in forwarded["data"]
    assert forwarded["size"] == len(forwarded["data"])


def test_unknown_disposition_is_an_attachment():
    """RFC 2183: unrecognized disposition types are attachments."""
    raw = (
        _build_message_with_attachments()
        .as_bytes()
        .replace(
            b"Content-Disposition: attachment", b"Content-Disposition: x-attachment"
        )
    )

    body = EmailParser().parse_email(raw).body
    assert [a["filename"] for a in body.attachments] == [
        "q4_summary.txt",
        "invoice.html",
    ]


def test_attached_message_in_text_input_keeps_non_ascii_content():
    """parse_email() also takes a str, where as_bytes() can't encode the message."""
    raw = (
        "Subject: s\nMIME-Version: 1.0\n"
        "Content-Type: multipart/mixed; boundary=B\n\n"
        "--B\nContent-Type: text/plain\nContent-Disposition: inline (note)\n\nbody\n"
        "--B\nContent-Type: message/rfc822\n"
        "Content-Disposition: attachment; filename=old.eml\n\n"
        "Subject: old\n\nh\u00e9llo\n--B--\n"
    )

    body = EmailParser().parse_email(raw).body
    assert body.text == "body"
    assert [a["filename"] for a in body.attachments] == ["old.eml"]
    assert "h\u00e9llo" in body.attachments[0]["data"].decode("utf-8")
