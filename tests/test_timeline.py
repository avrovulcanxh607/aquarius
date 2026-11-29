from datetime import datetime, timedelta

from aquarius.planner import Episode, Slot, build_events

D = datetime(2026, 11, 28)
I = 12


def at(h, m=0, s=0):
	return D + timedelta(hours=h, minutes=m, seconds=s)


def picker(duration):
	def pick(lists, when):
		return Episode(lists[0], 0, f"{lists[0]}.mp4", duration, lists[0].upper(), "desc")
	return pick


def build(slots, duration=1500, cursor=None, prev=False, horizon=None, pick=None, log=lambda m: None):
	return build_events(slots, cursor or at(9), prev, horizon or at(23), pick or picker(duration), I, log)


def programmes(events):
	return [(e.title, e.start, e.end) for e in events if e.kind == "programme"]


def test_programme_on_slot_time_with_fill():
	events = build([Slot(at(10), ("a",)), Slot(at(11), ("b",))])
	assert programmes(events) == [("A", at(10), at(10, 25)), ("B", at(11), at(11, 25))]
	assert events[0].kind == "teletext" or events[0].kind == "clock"
	between = [e for e in events if at(10, 25) <= e.start < at(11)]
	assert between[0].start == at(10, 25) and between[-1].end == at(11)
	assert between[-1].kind == "ident" and between[-1].end - between[-1].start == timedelta(seconds=I)


def test_overrun_slips_next_programme():
	events = build([Slot(at(10), ("a",)), Slot(at(10, 30), ("b",)), Slot(at(12), ("c",))], duration=1900)
	progs = programmes(events)
	assert progs[0][1:] == (at(10), at(10, 31, 40))
	assert progs[1][1] == at(10, 31, 45)


def test_overrun_past_next_slot_skips_it():
	logs = []
	events = build([Slot(at(10), ("a",)), Slot(at(10, 30), ("b",)), Slot(at(10, 45), ("c",))], duration=2800, log=logs.append)
	assert [p[0] for p in programmes(events)] == ["A", "C"]
	assert len(logs) == 1 and "overran" in logs[0]


def test_gap_shorter_than_load_seconds_pushes_start():
	events = build([Slot(at(10), ("a",)), Slot(at(10, 30), ("b",))], duration=1798)
	progs = programmes(events)
	assert progs[1][1] == at(10, 29, 58) + timedelta(seconds=5)
	clock = [e for e in events if e.start == at(10, 29, 58)]
	assert clock[0].kind == "clock" and clock[0].end == progs[1][1]


def test_scene_cuts_running_programme():
	events = build([Slot(at(10), ("a",)), Slot(at(10, 20), scene="Live"), Slot(at(11), ("b",))])
	prog = next(e for e in events if e.kind == "programme")
	assert prog.end == at(10, 20)
	scene = next(e for e in events if e.kind == "scene")
	assert (scene.start, scene.end, scene.scene) == (at(10, 20), at(11), "Live")
	assert programmes(events)[1][1] == at(11)


def test_fill_before_scene_slot():
	events = build([Slot(at(10), ("a",)), Slot(at(11), scene="Live")])
	between = [e for e in events if at(10, 25) <= e.start < at(11)]
	assert between[-1].kind == "ident" and between[-1].end == at(11)


def test_pick_none_skips_slot_and_fills():
	events = build([Slot(at(10), ("a",)), Slot(at(11), ("none",))], pick=lambda l, w: None if l[0] == "none" else picker(1500)(l, w))
	assert [p[0] for p in programmes(events)] == ["A"]


def test_trailing_ident_then_teletext():
	events = build([Slot(at(10), ("a",))])
	assert [e.kind for e in events[-2:]] == ["ident", "teletext"]
	assert events[-1].end == at(23)


def test_empty_slots_gives_trailing_only():
	events = build([])
	assert [e.kind for e in events] == ["teletext"] and events[0].start == at(9)


def test_last_scene_has_no_trailing():
	events = build([Slot(at(10), scene="Live")])
	assert [e.kind for e in events if e.start >= at(10)] == ["scene"]


def test_events_never_overlap():
	import random
	rng = random.Random(7)
	for _ in range(200):
		slots = []
		for minute in sorted(rng.sample(range(0, 600, 5), rng.randint(1, 8))):
			slots.append(Slot(at(9) + timedelta(minutes=minute), ("a",)) if rng.random() < 0.8 else Slot(at(9) + timedelta(minutes=minute), scene="S"))
		events = build(slots, duration=rng.choice([600, 1500, 3000, 7000]), horizon=at(23))
		for a, b in zip(events, events[1:]):
			assert a.end <= b.start and a.start < a.end
