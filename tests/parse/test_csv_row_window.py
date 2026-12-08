"""Regression tests for skip_rows and max_rows row windowing in CSVParser."""

import csv

from semantica.parse import CSVParser, parse_csv


def _write_rows(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerows(rows)


def _headerless_rows(count=15):
    return [[f"row_{i:02d}", f"sku_{i:03d}", str(i * 10)] for i in range(count)]


def _headered_rows(count=15):
    return [["id", "sku", "qty"]] + _headerless_rows(count)


def test_headerless_skip_rows_skips_from_start(tmp_path):
    """With has_header=False, skip_rows must drop the leading rows, not row 1..N."""
    csv_file = tmp_path / "ledger_no_header.csv"
    _write_rows(csv_file, _headerless_rows(15))

    data = CSVParser().parse(csv_file, has_header=False, skip_rows=3)
    assert data.headers == ["Column_1", "Column_2", "Column_3"]
    assert data.row_count == 12
    assert [r["Column_1"] for r in data.rows] == [f"row_{i:02d}" for i in range(3, 15)]


def test_headerless_max_rows_caps_returned_rows_exactly(tmp_path):
    """With has_header=False, max_rows=N must return N rows, not N + 1."""
    csv_file = tmp_path / "inventory_no_header.csv"
    _write_rows(csv_file, _headerless_rows(15))

    capped = CSVParser().parse(csv_file, has_header=False, max_rows=5)
    assert capped.row_count == 5
    assert [r["Column_1"] for r in capped.rows] == [f"row_{i:02d}" for i in range(5)]

    window = parse_csv(csv_file, has_header=False, skip_rows=4, max_rows=6)
    assert window.row_count == 6
    assert [r["Column_1"] for r in window.rows] == [
        f"row_{i:02d}" for i in range(4, 10)
    ]


def test_max_rows_zero_returns_no_rows_in_both_header_modes(tmp_path):
    """max_rows=0 must return zero rows instead of being treated as unlimited."""
    headered = tmp_path / "orders.csv"
    _write_rows(headered, _headered_rows(12))

    data_hdr = CSVParser().parse(headered, has_header=True, max_rows=0)
    assert data_hdr.headers == ["id", "sku", "qty"]
    assert data_hdr.row_count == 0
    assert data_hdr.rows == []

    headerless = tmp_path / "orders_raw.csv"
    _write_rows(headerless, _headerless_rows(12))

    data_nohdr = CSVParser().parse(headerless, has_header=False, max_rows=0)
    assert data_nohdr.row_count == 0
    assert data_nohdr.rows == []


def test_headerless_rows_wider_than_the_first_returned_keep_their_values(tmp_path):
    """A later row wider than the first returned one keeps its extra fields."""
    csv_file = tmp_path / "ragged_no_header.csv"
    _write_rows(csv_file, [["a", "b", "c"], ["d", "e"], ["f", "g", "h"]])

    data = CSVParser().parse(csv_file, has_header=False, skip_rows=1)
    assert data.headers == ["Column_1", "Column_2", "Column_3"]
    assert data.rows == [
        {"Column_1": "d", "Column_2": "e"},
        {"Column_1": "f", "Column_2": "g", "Column_3": "h"},
    ]
    assert CSVParser().parse_to_list(csv_file, has_header=False, skip_rows=1) == [
        ["d", "e", ""],
        ["f", "g", "h"],
    ]
