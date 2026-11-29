from datetime import date

from aquarius.schedule import slots_for, validate_schedule

SCHEDULE = {
	"weekdays": {"saturday": [{"start": "12:00", "lists": ["b"]}, {"start": "10:00", "lists": ["a"]}]},
	"dates": {"2026-12-25": [{"start": "09:00", "scene": "Test card"}]},
}


def test_weekday_used():
	assert [s["start"] for s in slots_for(SCHEDULE, date(2026, 11, 28))] == ["10:00", "12:00"]


def test_date_overrides_weekday():
	assert slots_for(SCHEDULE, date(2026, 12, 25)) == [{"start": "09:00", "scene": "Test card"}]


def test_empty_date_override_gives_empty_day():
	s = {"weekdays": SCHEDULE["weekdays"], "dates": {"2026-11-28": []}}
	assert slots_for(s, date(2026, 11, 28)) == []


def test_unknown_day_empty():
	assert slots_for(SCHEDULE, date(2026, 11, 29)) == []


def test_valid_schedule():
	assert validate_schedule(SCHEDULE, {"a", "b"}) == []


def test_validate_flags():
	bad = {
		"weekdays": {
			"funday": [],
			"monday": [
				{"start": "25:00", "lists": ["a"]},
				{"start": "10:00", "lists": ["a"], "scene": "x"},
				{"start": "11:00"},
				{"start": "12:00", "lists": ["nope"]},
				{"start": "13:00", "lists": ["a"]},
				{"start": "13:00", "lists": ["a"]},
				{"start": "14:00", "lists": []},
				{"start": "15:00", "scene": " "},
			],
		},
		"dates": {"26-12-25": [], "2026-02-30": []},
	}
	errors = validate_schedule(bad, {"a"})
	assert len(errors) == 10
