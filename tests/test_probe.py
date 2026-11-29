import pytest

from aquarius.probe import probe_duration, scan_folder


@pytest.fixture
def media(tmp_path):
	root = tmp_path / "media"
	(root / "show" / "s1").mkdir(parents=True)
	for name in ("show/b.mp4", "show/a.mkv", "show/s1/c.mp4", "show/readme.txt"):
		(root / name).write_bytes(b"x")
	(tmp_path / "outside").mkdir()
	return root


def fake_probe(path):
	return None if path.name == "b.mp4" else 60.0


def test_scan_returns_new_files_sorted(media):
	found = scan_folder(media, "show", set(), probe=lambda p: 10.0)
	assert [f["file"] for f in found] == ["show/a.mkv", "show/b.mp4", "show/s1/c.mp4"]
	assert all(f["duration"] == 10.0 for f in found)


def test_scan_skips_existing(media):
	found = scan_folder(media, "show", {"show/a.mkv"}, probe=lambda p: 10.0)
	assert "show/a.mkv" not in [f["file"] for f in found]


def test_scan_skips_probe_failures(media):
	assert [f["file"] for f in scan_folder(media, "show", set(), probe=fake_probe)] == ["show/a.mkv", "show/s1/c.mp4"]


@pytest.mark.parametrize("folder", ["..", "../outside", "show/../../outside", "/etc", "C:\\Windows"])
def test_scan_rejects_traversal(media, folder):
	with pytest.raises(ValueError):
		scan_folder(media, folder, set(), probe=lambda p: 1.0)


def test_scan_not_a_directory(media):
	with pytest.raises(ValueError):
		scan_folder(media, "nope", set(), probe=lambda p: 1.0)
	with pytest.raises(ValueError):
		scan_folder("", "show", set(), probe=lambda p: 1.0)


def test_probe_duration_none_when_ffprobe_missing(monkeypatch, tmp_path):
	monkeypatch.setenv("PATH", str(tmp_path))
	assert probe_duration(tmp_path / "x.mp4") is None
