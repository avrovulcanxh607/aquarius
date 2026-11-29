import re
from datetime import date

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def slots_for(schedule, day):
	entry = schedule.get("dates", {}).get(day.isoformat())
	if entry is None:
		entry = schedule.get("weekdays", {}).get(WEEKDAYS[day.weekday()], [])
	return sorted(entry, key=lambda s: s["start"])


def _validate_day(where, slots, known_lists):
	if not isinstance(slots, list):
		return [f"{where}: must be a list"]
	errors = []
	seen = set()
	for i, slot in enumerate(slots):
		at = f"{where}[{i}]"
		if not isinstance(slot, dict):
			errors.append(f"{at}: must be an object")
			continue
		start = slot.get("start")
		if not isinstance(start, str) or not _TIME.fullmatch(start):
			errors.append(f"{at}: start must be HH:MM")
		elif start in seen:
			errors.append(f"{at}: duplicate start {start}")
		else:
			seen.add(start)
		has_lists, has_scene = "lists" in slot, "scene" in slot
		if has_lists == has_scene:
			errors.append(f"{at}: needs exactly one of lists or scene")
		elif has_scene:
			if not isinstance(slot["scene"], str) or not slot["scene"].strip():
				errors.append(f"{at}: scene must be a name")
		else:
			lists = slot["lists"]
			if not isinstance(lists, list) or not lists:
				errors.append(f"{at}: lists must not be empty")
			else:
				for name in lists:
					if not isinstance(name, str) or name not in known_lists:
						errors.append(f"{at}: unknown list {name!r}")
	return errors


def validate_schedule(schedule, known_lists):
	if not isinstance(schedule, dict):
		return ["schedule must be an object"]
	errors = []
	weekdays = schedule.get("weekdays", {})
	dates = schedule.get("dates", {})
	if not isinstance(weekdays, dict) or not isinstance(dates, dict):
		return ["weekdays and dates must be objects"]
	for name, slots in weekdays.items():
		if name not in WEEKDAYS:
			errors.append(f"weekdays.{name}: unknown weekday")
		else:
			errors += _validate_day(f"weekdays.{name}", slots, known_lists)
	for key, slots in dates.items():
		try:
			if not _DATE.fullmatch(key):
				raise ValueError
			date.fromisoformat(key)
		except ValueError:
			errors.append(f"dates.{key}: must be YYYY-MM-DD")
			continue
		errors += _validate_day(f"dates.{key}", slots, known_lists)
	return errors
