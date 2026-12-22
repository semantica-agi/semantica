"""Parsers that take a path or inline content must accept long inline content."""

import json

import pytest

from semantica.parse import (
    EmailParser,
    HTMLContentParser,
    HTMLParser,
    JSONParser,
    StructuredDataParser,
    XMLParser,
    parse_email,
    parse_json,
    parse_structured_data,
    parse_xml,
)
from semantica.utils.exceptions import ValidationError


def test_long_inline_json_and_yaml_strings_parse_without_enametoolong():
    """Inline JSON and YAML longer than a file name parse as content."""
    payload = {
        "companies": [
            {"id": i, "name": f"Company_{i}", "sector": "semiconductors"}
            for i in range(10)
        ]
    }
    raw_json = json.dumps(payload)
    assert len(raw_json) > 255

    assert JSONParser().parse(raw_json).data == payload
    assert parse_json(raw_json).data == payload
    assert StructuredDataParser().parse_data(raw_json)["data"] == payload
    assert parse_structured_data(raw_json)["data"] == payload

    raw_yaml = "\n".join(f"item_{i}: value_for_item_{i}_record" for i in range(15))
    assert len(raw_yaml) > 255
    parsed_yaml = StructuredDataParser().parse_data(raw_yaml, data_format="yaml")
    assert len(parsed_yaml["data"]) == 15
    assert parsed_yaml["data"]["item_14"] == "value_for_item_14_record"


def test_long_inline_xml_string_parses_and_queries_xpath():
    """Inline XML longer than a path parses and supports find_elements."""
    items = "".join(
        f"<entry id='{i}'><title>Record {i}</title>"
        f"<summary>Detailed description for record {i}</summary></entry>"
        for i in range(80)
    )
    raw_xml = f"<catalog>{items}</catalog>"
    assert len(raw_xml) > 4096

    parsed = XMLParser().parse(raw_xml)
    assert parsed.root.tag == "catalog"
    assert len(parsed.root.children) == 80
    assert parse_xml(raw_xml).root.children[-1].attributes["id"] == "79"

    found = XMLParser().find_elements(raw_xml, "//entry")
    assert len(found) == 80
    assert found[0].attributes["id"] == "0"

    sdp = StructuredDataParser().parse_data(raw_xml)
    assert len(sdp["root"].children) == 80


def test_long_inline_html_and_email_strings_parse():
    """Inline HTML and email longer than a path parse as content."""
    paragraphs = "".join(
        f"<p>Section {i}: knowledge graph ingestion details.</p>" for i in range(100)
    )
    raw_html = (
        f"<html><head><title>Report</title></head><body>{paragraphs}</body></html>"
    )
    assert len(raw_html) > 4096

    html_data = HTMLParser().parse(raw_html)
    assert html_data.metadata["title"] == "Report"
    assert "Section 99: knowledge graph ingestion details." in html_data.text

    assert "Section 99" in HTMLContentParser().clean_html(raw_html)

    body_lines = "Quarterly revenue summary and pipeline review.\n" * 100
    raw_email = (
        "From: alice@example.com\n"
        "To: bob@example.com\n"
        "Subject: Q4 Summary\n\n"
        f"{body_lines}"
    )
    assert len(raw_email) > 4096

    email_data = EmailParser().parse_email(raw_email)
    assert email_data.headers.subject == "Q4 Summary"
    assert "Quarterly revenue summary" in email_data.body.text
    assert parse_email(raw_email).headers.from_address == "alice@example.com"


def test_real_files_and_missing_path_objects_still_work(tmp_path):
    """Existing paths (str and Path) and missing Path objects keep behavior."""
    json_file = tmp_path / "sample.json"
    json_file.write_text('{"ok": true, "count": 0}', encoding="utf-8")
    assert JSONParser().parse(str(json_file)).data == {"ok": True, "count": 0}
    assert JSONParser().parse(json_file).data == {"ok": True, "count": 0}

    xml_file = tmp_path / "sample.xml"
    xml_file.write_text("<root><item>alpha</item></root>", encoding="utf-8")
    assert [e.text for e in XMLParser().find_elements(str(xml_file), "//item")] == [
        "alpha"
    ]

    with pytest.raises(ValidationError):
        JSONParser().parse(tmp_path / "missing.json")

    with pytest.raises((IsADirectoryError, PermissionError)):
        JSONParser().parse(str(tmp_path))
