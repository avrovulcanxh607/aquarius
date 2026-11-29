import random
from datetime import date, datetime, timedelta

import pytest

from aquarius.planner import Picker, Slot, build_events, plan, read_plan, rollback
from aquarius.settings import Settings
from aquarius.store import Data

NOW = datetime(2026, 11, 28, 9, 0, 0)  # a Saturday


def make_programme(data, pid, episodes=3, duration=1500):
	data.write(data.programme_path(pid), {
		"title": pid.upper(),
		"description": f"about {pid}",
		"episodes": [{"file": f"{pid}/e{i}.mp4", "duration": duration} for i in range(episodes)],
	})


@pytest.fixture
def data(tmp_path):
	d = Data(tmp_path / "d")
	make_programme(d, "a")
	make_programme(d, "b", episodes=2)
	return d


@pytest.fixture
def settings():
	return Settings(media_root="/media")


def set_schedule(data, schedule):
	data.write(data.schedule_path, schedule)


DAILY = [{"start": "10:00", "lists": ["a"]}]


def daily_schedule():
	days = ("saturday", "sunday", "monday")
	return {"weekdays": {d: list(DAILY) for d in days}}


def make_picker(data, settings, state=None, seed=1):
	return Picker(data, settings, state if state is not None else {}, random.Random(seed))


def test_picker_no_repeat_until_all_played(data, settings):
	p = make_picker(data, settings)
	picks = [p(("a",), NOW).index for _ in range(3)]
	assert sorted(picks) == [0, 1, 2]


def test_picker_resets_when_exhausted(data, settings):
	p = make_picker(data, settings)
	for _ in range(4):
		assert p(("b",), NOW) is not None


def test_picker_rotates_lists(data, settings):
	p = make_picker(data, settings)
	assert [p(("a", "b"), NOW).list_id for _ in range(4)] == ["a", "b", "a", "b"]


def test_picker_missing_list_returns_none(data, settings):
	assert make_picker(data, settings)(("nope",), NOW) is None
	assert make_picker(data, settings)(("../x",), NOW) is None


def test_picker_skips_unusable_episodes(data, settings):
	data.write(data.programme_path("c"), {"title": "C", "episodes": [{"file": "x.mp4"}, {"file": "y.mp4", "duration": 0}]})
	assert make_picker(data, settings)(("c",), NOW) is None
	assert make_picker(data, settings)(("a", "c"), NOW).list_id == "a"


def test_picker_episode_fields(data, settings):
	ep = make_picker(data, settings)(("a",), NOW)
	assert ep.title == "A" and ep.description == "about a" and ep.duration == 1500
	assert ep.file.replace("\\", "/") == f"/media/a/e{ep.index}.mp4"


def test_rollback_drops_future_history():
	state = {"played": {"a": [{"index": 0, "time": "2026-11-28T08:00:00"}, {"index": 1, "time": "2026-11-28T10:00:00"}]}}
	rollback(state, NOW)
	assert [p["index"] for p in state["played"]["a"]] == [0]


def test_plan_covers_plan_days(data, settings):
	set_schedule(data, daily_schedule())
	events = plan(data, settings, NOW)
	assert {e.start.date() for e in events if e.kind == "programme"} == {date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30)}
	assert sorted(p.stem for p in data.plan_dir.glob("*.json")) == ["2026-11-28", "2026-11-29", "2026-11-30"]
	assert events == read_plan(data)


def test_plan_writes_empty_files_for_empty_days(data, settings):
	set_schedule(data, {"weekdays": {}})
	plan(data, settings, NOW)
	assert len(list(data.plan_dir.glob("*.json"))) == 3


def test_plan_uses_date_override(data, settings):
	set_schedule(data, {"weekdays": {"saturday": [{"start": "10:00", "lists": ["a"]}]}, "dates": {"2026-11-28": [{"start": "15:00", "lists": ["b"]}]}})
	progs = [e for e in plan(data, settings, NOW) if e.kind == "programme"]
	assert [(e.title, e.start.hour) for e in progs] == [("B", 15)]


def test_plan_writes_epg(data, settings):
	set_schedule(data, daily_schedule())
	plan(data, settings, NOW)
	assert len(data.read(data.root / "epg.json", None)) == 3


def test_replan_keeps_started_events(data, settings):
	set_schedule(data, daily_schedule())
	first = plan(data, settings, NOW)
	on_air = next(e for e in first if e.kind == "programme")
	later = datetime(2026, 11, 28, 10, 5)
	second = plan(data, settings, later)
	assert on_air in second
	assert [e for e in second if e.start <= later][-1] == on_air


def test_replan_rolls_back_unaired_episodes(data, settings):
	set_schedule(data, daily_schedule())
	plan(data, settings, NOW)
	plan(data, settings, datetime(2026, 11, 28, 9, 0, 30))
	state = data.read(data.state_path, {})
	assert len(state["played"]["a"]) == 3
	assert len({p["index"] for p in state["played"]["a"]}) == 3


def test_replan_while_fill_on_air_continues_fill(data, settings):
	set_schedule(data, daily_schedule())
	plan(data, settings, NOW)
	later = datetime(2026, 11, 28, 9, 30)
	events = plan(data, settings, later)
	fill = [e for e in events if e.start <= later < e.end]
	assert len(fill) == 1 and fill[0].kind == "teletext" and fill[0].start < later
	assert events == sorted(events, key=lambda e: e.start)
	assert all(a.end <= b.start for a, b in zip(events, events[1:]))


def test_replan_keeps_running_scene(data, settings):
	set_schedule(data, {"weekdays": {"saturday": [{"start": "08:00", "scene": "Live"}, {"start": "12:00", "lists": ["a"]}]}})
	plan(data, settings, datetime(2026, 11, 28, 7, 0))
	events = plan(data, settings, NOW)
	scene = [e for e in events if e.kind == "scene"]
	assert [(e.start.hour, e.end.hour) for e in scene] == [(8, 12)]
	assert [e for e in events if e.start <= NOW < e.end] == scene


def test_scene_slot_after_edit_cuts_running_programme(data, settings):
	set_schedule(data, daily_schedule())
	plan(data, settings, NOW)
	set_schedule(data, {"weekdays": {"saturday": [{"start": "10:00", "lists": ["a"]}, {"start": "10:10", "scene": "Live"}]}})
	events = plan(data, settings, datetime(2026, 11, 28, 10, 5))
	prog = next(e for e in events if e.kind == "programme" and e.start.hour == 10)
	assert prog.end == datetime(2026, 11, 28, 10, 10)


def test_plan_midnight_continuity(data, settings):
	make_programme(data, "long", episodes=1, duration=3 * 3600)
	set_schedule(data, {"weekdays": {
		"saturday": [{"start": "22:00", "lists": ["long"]}],
		"sunday": [{"start": "10:00", "lists": ["a"]}],
	}})
	events = plan(data, settings, NOW)
	progs = [e for e in events if e.kind == "programme"]
	assert progs[0].end == datetime(2026, 11, 29, 1, 0)
	assert progs[1].start == datetime(2026, 11, 29, 10, 0)
	assert read_plan(data) == events


def test_replan_during_overrun_keeps_slipped_programme(data, settings):
	make_programme(data, "long", episodes=1, duration=3780)
	set_schedule(data, {"weekdays": {d: [{"start": "19:00", "lists": ["long"]}, {"start": "20:00", "lists": ["a"]}] for d in ("saturday", "sunday", "monday")}})
	plan(data, settings, datetime(2026, 11, 28, 9, 0))
	again = plan(data, settings, datetime(2026, 11, 28, 20, 1))
	titles = [e.title for e in again if e.kind == "programme" and e.start.date() == datetime(2026, 11, 28).date()]
	assert titles == ["LONG", "A"]


def test_replan_during_ident_keeps_full_ident(data, settings):
	set_schedule(data, daily_schedule())
	first = plan(data, settings, NOW)
	ident = next(e for e in first if e.kind == "ident")
	later = ident.start + timedelta(seconds=5)
	second = plan(data, settings, later)
	assert [e for e in second if e.start <= later < e.end] == [ident]
	assert next(e for e in second if e.kind == "programme").start == ident.end


def test_plan_survives_foreign_state_and_plan_files(data, settings):
	set_schedule(data, daily_schedule())
	data.write(data.state_path, {"played": {"a": ["x", "y"]}, "rotation": {"a": "z"}})
	data.write(data.plan_path(date(2026, 11, 28)), ["junk"])
	assert plan(data, settings, NOW)


def test_skip_message_names_the_problem(data, settings):
	data.write(data.programme_path("old"), {"title": "Old", "episodes": [{"url": "a.mp4"}]})
	set_schedule(data, {"weekdays": {"saturday": [{"start": "10:00", "lists": ["old"]}]}})
	messages = []
	build_events([Slot(datetime(2026, 11, 28, 10, 0), ("old",))], datetime(2026, 11, 28, 9, 0), False, datetime(2026, 11, 29), make_picker(data, settings), 12, log=messages.append)
	assert "none has both file and duration" in messages[0]
