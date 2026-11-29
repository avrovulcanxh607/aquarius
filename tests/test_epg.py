from datetime import datetime

from aquarius.epg import build_epg, write_epg
from aquarius.planner import Event
from aquarius.settings import Settings
from aquarius.store import Data

NOW = datetime(2026, 11, 28, 10, 0, 0)


def prog(h, title="T"):
	return Event(datetime(2026, 11, 28, h), datetime(2026, 11, 28, h, 30), "programme", title=title, description="d")


def test_only_future_programmes():
	events = [prog(9), prog(10), prog(11)]
	assert [e["start"] for e in build_epg(events, NOW)] == ["2026-11-28T10:00:00", "2026-11-28T11:00:00"]


def test_scene_and_fill_excluded():
	events = [Event(NOW, datetime(2026, 11, 28, 11), "scene", scene="x"), Event(NOW, datetime(2026, 11, 28, 11), "ident")]
	assert build_epg(events, NOW) == []


def test_iso_format_and_fields():
	assert build_epg([prog(11, "Show")], NOW) == [
		{"start": "2026-11-28T11:00:00", "end": "2026-11-28T11:30:00", "title": "Show", "description": "d"}
	]


def test_write_relative_and_absolute_path(tmp_path):
	data = Data(tmp_path / "d")
	write_epg(data, Settings(epg_path="out/epg.json"), [prog(11)], NOW)
	assert len(data.read(data.root / "out" / "epg.json", None)) == 1
	absolute = tmp_path / "elsewhere" / "e.json"
	write_epg(data, Settings(epg_path=str(absolute)), [prog(11)], NOW)
	assert len(data.read(absolute, None)) == 1
