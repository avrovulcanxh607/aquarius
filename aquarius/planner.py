import random
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from pathlib import Path

from .epg import write_epg
from .schedule import slots_for

LONG_FILL = 400
MEDIUM_FILL = 50
BREAKFILLER_BLOCK = 30
CLOCK_LEAD = 10
LOAD_SECONDS = 5


@dataclass(frozen=True)
class Event:
	start: datetime
	end: datetime
	kind: str  # programme | scene | clock | teletext | breakfiller | ident
	scene: str = ""
	title: str = ""
	description: str = ""
	file: str = ""


@dataclass(frozen=True)
class Slot:
	start: datetime
	lists: tuple = ()
	scene: str = ""


@dataclass(frozen=True)
class Episode:
	list_id: str
	index: int
	file: str
	duration: float
	title: str
	description: str


def event_to_dict(e):
	return {
		"start": e.start.isoformat(timespec="seconds"),
		"end": e.end.isoformat(timespec="seconds"),
		"kind": e.kind,
		"scene": e.scene,
		"title": e.title,
		"description": e.description,
		"file": e.file,
	}


def event_from_dict(d):
	return Event(
		start=datetime.fromisoformat(d["start"]),
		end=datetime.fromisoformat(d["end"]),
		kind=d["kind"],
		scene=d.get("scene", ""),
		title=d.get("title", ""),
		description=d.get("description", ""),
		file=d.get("file", ""),
	)


def fill_events(start, end, ident_seconds):
	gap = (end - start).total_seconds()
	if gap <= 0:
		return []
	if gap < ident_seconds:
		return [Event(start, end, "clock")]
	ident_start = end - timedelta(seconds=ident_seconds)
	lead = (ident_start - start).total_seconds()
	if gap >= LONG_FILL:
		cuts = [("clock", start + timedelta(seconds=CLOCK_LEAD)), ("teletext", ident_start)]
	elif gap >= MEDIUM_FILL:
		blocks_end = start + timedelta(seconds=int(lead // BREAKFILLER_BLOCK) * BREAKFILLER_BLOCK)
		cuts = [("breakfiller", blocks_end), ("clock", ident_start)]
	else:
		cuts = [("clock", ident_start)]
	cuts.append(("ident", end))
	events = []
	cursor = start
	for kind, until in cuts:
		if until > cursor:
			events.append(Event(cursor, until, kind))
			cursor = until
	return events


def build_events(slots, cursor, prev_is_programme, horizon_end, pick, ident_seconds, log=print):
	events = []
	slots = sorted(slots, key=lambda s: s.start)
	for i, slot in enumerate(slots):
		next_start = slots[i + 1].start if i + 1 < len(slots) else horizon_end
		if slot.scene:
			if events and events[-1].end > slot.start:
				# a scene is a hard time: the running programme is cut
				events[-1] = replace(events[-1], end=slot.start)
			elif cursor < slot.start:
				events += fill_events(cursor, slot.start, ident_seconds)
			events.append(Event(slot.start, next_start, "scene", scene=slot.scene))
			cursor, prev_is_programme = next_start, False
			continue
		start = max(slot.start, cursor + timedelta(seconds=LOAD_SECONDS) if prev_is_programme else cursor)
		if start >= next_start:
			log(f"skipping {slot.start:%Y-%m-%d %H:%M} {list(slot.lists)}: previous programme overran")
			continue
		episode = pick(slot.lists, slot.start)
		if episode is None:
			log(f"skipping {slot.start:%Y-%m-%d %H:%M} {list(slot.lists)}: no episode available ({getattr(pick, 'problem', 'unknown')})")
			continue
		if cursor < start:
			events += fill_events(cursor, start, ident_seconds)
		end = start + timedelta(seconds=episode.duration)
		events.append(Event(start, end, "programme", title=episode.title, description=episode.description, file=episode.file))
		cursor, prev_is_programme = end, True
	if cursor < horizon_end:
		gap = (horizon_end - cursor).total_seconds()
		if prev_is_programme and gap > ident_seconds:
			ident_end = cursor + timedelta(seconds=ident_seconds)
			events += [Event(cursor, ident_end, "ident"), Event(ident_end, horizon_end, "teletext")]
		elif prev_is_programme:
			events += fill_events(cursor, horizon_end, ident_seconds)
		else:
			events.append(Event(cursor, horizon_end, "teletext"))
	return events


class Picker:
	def __init__(self, data, settings, state, rng):
		self.data, self.settings, self.state, self.rng = data, settings, state, rng
		self._programmes = {}
		self.problem = ""

	def _programme(self, list_id):
		if list_id not in self._programmes:
			try:
				self._programmes[list_id] = self.data.read(self.data.programme_path(list_id), None)
			except ValueError:
				self._programmes[list_id] = None
		return self._programmes[list_id]

	def _pick_from(self, list_id, when):
		programme = self._programme(list_id)
		if not isinstance(programme, dict):
			self.problem = f"{list_id}: programme file missing or unreadable"
			return None
		episodes = programme.get("episodes", [])
		valid = [
			i for i, ep in enumerate(episodes)
			if isinstance(ep, dict) and ep.get("file") and isinstance(ep.get("duration"), (int, float)) and ep["duration"] > 0
		]
		if not valid:
			self.problem = f"{list_id}: {len(episodes)} episodes but none has both file and duration"
			return None
		played = self.state.setdefault("played", {}).setdefault(list_id, [])
		done = {p["index"] for p in played}
		available = [i for i in valid if i not in done]
		if not available:
			played.clear()
			available = valid
		index = self.rng.choice(available)
		played.append({"index": index, "time": when.isoformat(timespec="seconds")})
		ep = episodes[index]
		return Episode(
			list_id=list_id,
			index=index,
			file=str(Path(self.settings.media_root) / ep["file"]),
			duration=float(ep["duration"]),
			title=programme.get("title", list_id),
			description=ep.get("description") or programme.get("description", ""),
		)

	def __call__(self, lists, when):
		key = "|".join(lists)
		rotation = self.state.setdefault("rotation", {})
		first = rotation.get(key, 0) % len(lists)
		for step in range(len(lists)):
			position = (first + step) % len(lists)
			episode = self._pick_from(lists[position], when)
			if episode:
				rotation[key] = (position + 1) % len(lists)
				return episode
		return None


def clean_state(raw):
	# drop anything that is not in the current state format (for example a file from an older version)
	state = {"played": {}, "rotation": {}}
	if not isinstance(raw, dict):
		return state
	for list_id, played in (raw.get("played") if isinstance(raw.get("played"), dict) else {}).items():
		if isinstance(played, list):
			state["played"][list_id] = [p for p in played if isinstance(p, dict) and isinstance(p.get("index"), int) and isinstance(p.get("time"), str)]
	for key, value in (raw.get("rotation") if isinstance(raw.get("rotation"), dict) else {}).items():
		if isinstance(value, int):
			state["rotation"][key] = value
	return state


def rollback(state, after):
	for list_id, played in state.get("played", {}).items():
		played[:] = [p for p in played if datetime.fromisoformat(p["time"]) <= after]


def read_plan(data):
	events = []
	for path in data.plan_dir.glob("*.json"):
		try:
			events += [event_from_dict(d) for d in data.read(path, [])]
		except (TypeError, KeyError, ValueError):
			# a plan file in an unknown format is replaced at the next replan
			continue
	return sorted(events, key=lambda e: e.start)


def _continue_fill(kept, on_air, events):
	# keep the running fill on air when the new plan has the same fill next, so a replan does not flash a scene
	lead = 0
	while lead < len(events) and events[lead].kind not in ("programme", "scene"):
		lead += 1
	for i in range(lead):
		match = events[i].kind == on_air.kind
		if on_air.kind == "ident":
			match = match and events[i].end == on_air.end
		if match:
			kept.append(replace(on_air, end=events[i].end))
			return events[i + 1:]
	if on_air.kind == "ident" and lead < len(events) and events[lead].start == on_air.end:
		kept.append(on_air)
		return events[lead:]
	return events


def plan(data, settings, now, rng=None):
	rng = rng or random.Random()
	today = now.date()
	horizon_end = datetime.combine(today + timedelta(days=settings.plan_days), time.min)
	schedule = data.read(data.schedule_path, {})
	with data.lock():
		kept = [e for e in read_plan(data) if e.start <= now and e.end > now - timedelta(days=1)]
		on_air = kept[-1] if kept and kept[-1].end > now else None
		slots = []
		last_started = None
		if on_air and on_air.kind == "scene":
			kept.pop()
			cursor, prev_is_programme = now, False
			# a running scene continues until the next slot, so it is planned again
			slots.append(Slot(on_air.start, scene=on_air.scene))
			last_started = on_air.start
		elif on_air and on_air.kind == "programme":
			cursor, prev_is_programme = on_air.end, True
		elif on_air:
			kept.pop()
			cursor, prev_is_programme = now, False
		else:
			cursor, prev_is_programme = now, False
		if last_started is None:
			started = [e for e in kept if e.kind in ("programme", "scene")]
			last_started = started[-1].start if started else None
		pending = False
		for offset in range(settings.plan_days):
			day = today + timedelta(days=offset)
			for s in slots_for(schedule, day):
				start = datetime.combine(day, time.fromisoformat(s["start"]))
				# a slot that is due but has not started yet (previous programme overran) stays planned
				if start > now or (last_started is not None and start > last_started):
					slots.append(Slot(start, tuple(s.get("lists", ())), s.get("scene", "")))
					pending = pending or start <= now
		state = clean_state(data.read(data.state_path, {}))
		rollback(state, last_started if pending else now)
		events = build_events(slots, cursor, prev_is_programme, horizon_end, Picker(data, settings, state, rng), settings.ident_seconds)
		if on_air and on_air.kind not in ("programme", "scene"):
			events = _continue_fill(kept, on_air, events)
		if kept and events and kept[-1].end > events[0].start:
			kept[-1] = replace(kept[-1], end=events[0].start)
		everything = kept + events
		by_day = {today + timedelta(days=n): [] for n in range(settings.plan_days)}
		for e in everything:
			by_day.setdefault(e.start.date(), []).append(event_to_dict(e))
		for day, items in by_day.items():
			data.write(data.plan_path(day), items)
		wanted = {data.plan_path(day) for day in by_day}
		for path in data.plan_dir.glob("*.json"):
			if path not in wanted:
				path.unlink()
		data.write(data.state_path, state)
		write_epg(data, settings, everything, now)
	return everything
