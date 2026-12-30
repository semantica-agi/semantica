"""Regression tests for UTC timestamp comparison in ConflictResolver most_recent."""

import time
from datetime import datetime, timezone, tzinfo

import pytest

from semantica.conflicts import (
    Conflict,
    ConflictDetector,
    ConflictResolver,
    ConflictType,
    resolve_conflicts,
)


def test_most_recent_compares_timezone_offsets_chronologically():
    """ISO strings with timezone offsets must compare chronologically, not lexically."""
    entities = [
        {
            "id": "emp-42",
            "source": "hr_eu",
            "salary": 100000,
            "metadata": {"timestamp": "2025-03-01T10:00:00+02:00"},  # 08:00 UTC
        },
        {
            "id": "emp-42",
            "source": "hr_us",
            "salary": 115000,
            "metadata": {"timestamp": "2025-03-01T09:00:00Z"},  # 09:00 UTC
        },
    ]
    detector = ConflictDetector()
    resolver = ConflictResolver()

    for ordered in (entities, list(reversed(entities))):
        conflict = detector.detect_value_conflicts(ordered, "salary")[0]
        result = resolver.resolve_conflict(conflict, strategy="most_recent")
        assert result.resolved is True
        assert result.resolved_value == 115000
        assert result.sources_used == ["hr_us"]


def test_most_recent_handles_mixed_iso_strings_and_datetimes():
    """Mixed ISO strings and naive/aware datetimes must compare without TypeError."""
    conflict = Conflict(
        conflict_id="c_mixed_ts",
        conflict_type=ConflictType.VALUE_CONFLICT,
        entity_id="ticker-acme",
        property_name="price",
        conflicting_values=[98.5, 102.0, 105.25],
        sources=[
            {
                "document": "feed_naive",
                "metadata": {"timestamp": datetime(2025, 1, 10)},
            },
            {
                "document": "feed_iso",
                "metadata": {"timestamp": "2025-02-15T12:00:00Z"},
            },
            {
                "document": "feed_aware",
                "metadata": {
                    "timestamp": datetime(2025, 3, 1, 8, 0, tzinfo=timezone.utc)
                },
            },
        ],
    )

    result = resolve_conflicts(conflict, method="most_recent")
    assert result.resolved is True
    assert result.resolved_value == 105.25
    assert result.sources_used == ["feed_aware"]


def test_most_recent_falls_back_to_raw_comparison_for_unparsable_timestamps():
    """A timestamp the parser cannot read must not hand the result to the first source."""
    conflict = Conflict(
        conflict_id="c_non_iso_ts",
        conflict_type=ConflictType.VALUE_CONFLICT,
        entity_id="emp-42",
        property_name="salary",
        conflicting_values=[100000, 115000],
        sources=[
            {"document": "hr_old", "metadata": {"timestamp": "2025/02/01 10:00"}},
            {"document": "hr_new", "metadata": {"timestamp": "2025/03/01 10:00"}},
        ],
    )

    result = resolve_conflicts(conflict, method="most_recent")
    assert result.resolved is True
    assert result.resolved_value == 115000
    assert result.sources_used == ["hr_new"]


def test_most_recent_skips_a_timestamp_outside_the_utc_range():
    """A timestamp whose offset moves it before year 1 in UTC is skipped, not raised."""
    conflict = Conflict(
        conflict_id="c_out_of_range",
        conflict_type=ConflictType.VALUE_CONFLICT,
        entity_id="ticker-acme",
        property_name="price",
        conflicting_values=[98.5, 102.0],
        sources=[
            {
                "document": "feed_bad",
                "metadata": {"timestamp": "0001-01-01T00:00:00+01:00"},
            },
            {
                "document": "feed_valid",
                "metadata": {"timestamp": "2025-02-15T12:00:00Z"},
            },
        ],
    )

    result = resolve_conflicts(conflict, method="most_recent")
    assert result.resolved is True
    assert result.resolved_value == 102.0
    assert result.sources_used == ["feed_valid"]


class _NoOffset(tzinfo):
    """A tzinfo that gives no UTC offset, so its datetimes are still naive."""

    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return None


@pytest.fixture
def host_time_zone_tokyo(monkeypatch):
    if not hasattr(time, "tzset"):
        pytest.skip("time.tzset is not available on this platform")
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_most_recent_reads_a_datetime_without_offset_as_utc(host_time_zone_tokyo):
    """A datetime whose tzinfo gives no offset is read as UTC, not host local time."""
    conflict = Conflict(
        conflict_id="c_no_offset",
        conflict_type=ConflictType.VALUE_CONFLICT,
        entity_id="ticker-acme",
        property_name="price",
        conflicting_values=[98.5, 102.0],
        sources=[
            {
                "document": "feed_no_offset",
                "metadata": {
                    "timestamp": datetime(2025, 3, 1, 10, 0, tzinfo=_NoOffset())
                },
            },
            {
                "document": "feed_iso",
                "metadata": {"timestamp": "2025-03-01T09:30:00Z"},
            },
        ],
    )

    result = resolve_conflicts(conflict, method="most_recent")
    assert result.resolved_value == 98.5
    assert result.sources_used == ["feed_no_offset"]
