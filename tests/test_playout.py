from datetime import date, datetime, timedelta

import pytest

from aquarius.planner import Event, event_to_dict
from aquarius.playout import Playout
from aquarius.settings import Settings, save_settings
from aquarius.store import Data

DAY = date(2026, 11, 28)


class FakeObs:
	def __init__(self):
		self.calls = []
		self.fail = False

	def _rec(self, call):
		if self.fail:
			raise RuntimeError("obs down")
		self.calls.append(call)

	def program(self, scene):
		self._rec(("program", scene))

	def load(self, file):
		self._rec(("load", file))

	def seek(self, seconds):
		self._rec(("seek", seconds))


class Clock:
	def __init__(self, now):
		self.now = now

	def __call__(self):
		return self.now


def ev(kind, start, end, **kw):
	return Event(datetime.combine(DAY, start), datetime.combine(DAY, end), kind, **kw)


def t(h, m=0, s=0):
	from datetime import time
	return time(h, m, s)


@pytest.fixture
def setup(tmp_path):
	data = Data(tmp_path / "d")
	settings = Settings()
	save_settings(data, settings)
	obs = FakeObs()
	clock = Clock(datetime.combine(DAY, t(10, 0, 1)))
	playout = Playout(data, settings, obs, clock, log=lambda m: None)

	def write_plan(events):
		for n in range(3):
			data.write(data.plan_path(DAY + timedelta(days=n)), [])
		data.write(data.plan_path(DAY), [event_to_dict(e) for e in events])

	return data, obs, clock, playout, write_plan


def test_fires_event_once(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev("clock", t(10), t(10, 10))])
	playout.tick()
	playout.tick()
	assert obs.calls == [("program", "Clock")]


def test_preloads_next_programme_during_fill(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev("clock", t(10), t(10, 5)), ev("programme", t(10, 5), t(10, 30), file="f.mp4")])
	playout.tick()
	assert obs.calls == [("program", "Clock"), ("load", "f.mp4")]
	clock.now = datetime.combine(DAY, t(10, 5, 0))
	playout.tick()
	assert obs.calls[2:] == [("program", "Media 1")]


def test_scene_event_uses_its_scene_name(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev("scene", t(10), t(12), scene="Live feed")])
	playout.tick()
	assert obs.calls == [("program", "Live feed")]


@pytest.mark.parametrize("kind,scene", [("clock", "Clock"), ("teletext", "OS 1"), ("breakfiller", "Breakfiller"), ("ident", "Ident")])
def test_kind_to_scene_mapping(setup, kind, scene):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev(kind, t(10), t(11))])
	playout.tick()
	assert obs.calls == [("program", scene)]


def test_join_programme_midway_seeks(setup):
	data, obs, clock, playout, write_plan = setup
	clock.now = datetime.combine(DAY, t(10, 10))
	write_plan([ev("programme", t(10), t(10, 30), file="f.mp4")])
	playout.tick()
	assert obs.calls == [("load", "f.mp4"), ("program", "Media 1"), ("seek", 600.0)]


def test_programme_on_time_does_not_seek(setup):
	data, obs, clock, playout, write_plan = setup
	clock.now = datetime.combine(DAY, t(10, 0, 0))
	write_plan([ev("programme", t(10), t(10, 30), file="f.mp4")])
	playout.tick()
	assert ("seek", 0.0) not in obs.calls and obs.calls[-1] == ("program", "Media 1")


def test_join_mid_fill_programs_fill_scene(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev("teletext", t(9, 50), t(10, 20)), ev("programme", t(10, 20), t(10, 50), file="f.mp4")])
	playout.tick()
	assert obs.calls == [("program", "OS 1"), ("load", "f.mp4")]


def test_plans_when_no_plan(setup):
	data, obs, clock, playout, write_plan = setup
	data.write(data.schedule_path, {"weekdays": {"saturday": [{"start": "10:30", "lists": ["a"]}]}})
	data.write(data.programme_path("a"), {"title": "A", "episodes": [{"file": "x.mp4", "duration": 1500}]})
	playout.tick()
	assert len(list(data.plan_dir.glob("*.json"))) == 3
	assert obs.calls and obs.calls[0][0] == "program"


def test_plans_on_new_day(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([])
	playout.tick()
	assert not data.plan_path(DAY + timedelta(days=3)).exists()
	clock.now = datetime.combine(DAY + timedelta(days=1), t(0, 0, 5))
	playout.tick()
	assert data.plan_path(DAY + timedelta(days=3)).exists()


def test_picks_up_replanned_files(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev("clock", t(10), t(10, 10))])
	playout.tick()
	write_plan([ev("ident", t(10), t(10, 10))])
	playout.tick()
	assert obs.calls == [("program", "Clock"), ("program", "Ident")]


def test_obs_error_does_not_raise_and_retries(setup):
	data, obs, clock, playout, write_plan = setup
	write_plan([ev("clock", t(10), t(10, 10))])
	playout.connected = True
	obs.fail = True
	playout.tick()
	assert playout.connected is False
	obs.fail = False
	playout.tick()
	assert obs.calls == [("program", "Clock")]
