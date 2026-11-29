from datetime import datetime, timedelta

import pytest

from aquarius.planner import fill_events

T0 = datetime(2026, 11, 28, 12, 0, 0)


def spans(gap, ident=12):
	return [(e.kind, (e.end - e.start).total_seconds()) for e in fill_events(T0, T0 + timedelta(seconds=gap), ident)]


def test_short_gap_is_clock_only():
	assert spans(8) == [("clock", 8)]


def test_ident_only_with_clock_lead():
	assert spans(30) == [("clock", 18), ("ident", 12)]


def test_gap_equal_to_ident_is_ident_only():
	assert spans(12) == [("ident", 12)]


def test_medium_gap_blocks():
	assert spans(100) == [("breakfiller", 60), ("clock", 28), ("ident", 12)]


def test_long_gap():
	assert spans(1000) == [("clock", 10), ("teletext", 978), ("ident", 12)]


def test_ident_length_follows_setting():
	assert spans(100, ident=20)[-1] == ("ident", 20)


def test_no_gap_no_events():
	assert spans(0) == []


@pytest.mark.parametrize("gap", [1, 11, 12, 13, 49, 50, 51, 99, 100, 399, 400, 401, 5000])
@pytest.mark.parametrize("ident", [5, 12, 20])
def test_events_contiguous_and_exact(gap, ident):
	events = fill_events(T0, T0 + timedelta(seconds=gap), ident)
	assert events[0].start == T0 and events[-1].end == T0 + timedelta(seconds=gap)
	assert all(a.end == b.start for a, b in zip(events, events[1:]))
	if gap >= ident:
		assert events[-1].kind == "ident" and (events[-1].end - events[-1].start).total_seconds() == ident
