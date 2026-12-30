"""Regression tests for UTF-8 BOM handling when reading CSV files."""

import csv

from semantica.parse import CSVParser, StructuredDataParser, parse_csv
from semantica.seed import SeedDataManager


def _write_csv(path, rows, encoding="utf-8-sig", delimiter=","):
    with open(path, "w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerows(rows)


def _sample_rows(count=12):
    rows = [["name", "sku", "city", "amount"]]
    for i in range(1, count + 1):
        rows.append([f"Customer {i}", f"00{i:03d}", f"City_{i}", f"{i * 10}.50"])
    return rows


def test_csv_parser_strips_utf8_bom_by_default(tmp_path):
    """Excel/LibreOffice UTF-8 BOM CSV exports must not corrupt headers[0]."""
    csv_file = tmp_path / "excel_export.csv"
    _write_csv(csv_file, _sample_rows(12), encoding="utf-8-sig")
    assert csv_file.read_bytes().startswith(b"\xef\xbb\xbf")

    data = CSVParser().parse(csv_file)
    assert data.headers == ["name", "sku", "city", "amount"]
    assert data.row_count == 12
    assert data.rows[0]["name"] == "Customer 1"
    assert data.rows[0]["sku"] == "00001"
    assert data.rows[-1]["name"] == "Customer 12"

    via_helper = parse_csv(csv_file)
    assert via_helper.headers[0] == "name"
    assert via_helper.rows[0]["name"] == "Customer 1"

    via_structured = StructuredDataParser().parse_data(csv_file)
    assert via_structured["headers"][0] == "name"
    assert via_structured["rows"][0]["name"] == "Customer 1"


def test_csv_parser_reads_plain_utf8_and_preserves_explicit_encoding(tmp_path):
    """Default strips BOM; plain UTF-8 and explicit encoding= stay intact."""
    plain_file = tmp_path / "plain.csv"
    _write_csv(plain_file, _sample_rows(10), encoding="utf-8")
    plain_data = CSVParser().parse(plain_file)
    assert plain_data.headers == ["name", "sku", "city", "amount"]
    assert plain_data.row_count == 10

    bom_file = tmp_path / "explicit_utf8.csv"
    _write_csv(bom_file, _sample_rows(10), encoding="utf-8-sig")
    default_bom = CSVParser().parse(bom_file)
    assert default_bom.headers[0] == "name"
    explicit_utf8 = CSVParser().parse(bom_file, encoding="utf-8")
    assert explicit_utf8.metadata["encoding"] == "utf-8"
    assert explicit_utf8.headers[0] == "\ufeffname"

    latin1_file = tmp_path / "latin1.csv"
    _write_csv(
        latin1_file,
        [["city", "country"], ["München", "Deutschland"], ["São Paulo", "Brasil"]],
        encoding="latin-1",
    )
    latin1_data = CSVParser().parse(latin1_file, encoding="latin-1")
    assert latin1_data.metadata["encoding"] == "latin-1"
    assert latin1_data.rows[0]["city"] == "München"


def test_seed_manager_load_from_csv_strips_utf8_bom(tmp_path):
    """SeedDataManager.load_from_csv must not leave a BOM in the first column key."""
    csv_file = tmp_path / "seed_bom.csv"
    _write_csv(csv_file, _sample_rows(12), encoding="utf-8-sig")

    records = SeedDataManager().load_from_csv(csv_file, entity_type="Customer")
    assert len(records) == 12
    assert "name" in records[0]
    assert "\ufeffname" not in records[0]
    assert records[0]["name"] == "Customer 1"
    assert records[0]["entity_type"] == "Customer"
