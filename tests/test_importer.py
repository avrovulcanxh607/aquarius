import json
from pathlib import Path

from aquarius.importer import import_old
from aquarius.store import Data


def test_import_converts_url_and_probes(tmp_path):
	(tmp_path / "src").mkdir()
	(tmp_path / "src" / "show.json").write_text(json.dumps({"title": "Show", "episodes": [{"url": "Show/a.mp4", "title": "A"}, {"url": "Show/bad.mp4"}]}))
	data = Data(tmp_path / "d")
	probe = lambda p: None if p.name == "bad.mp4" else 600.0
	messages = []
	assert import_old(data, Path("/media"), tmp_path / "src", probe, log=messages.append) == 1
	programme = data.read(data.programme_path("show"), None)
	assert programme["episodes"] == [{"file": "Show/a.mp4", "duration": 600.0, "title": "A"}]
	assert any("bad.mp4" in m for m in messages)
