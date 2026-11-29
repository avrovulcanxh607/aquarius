import os
import time

import pytest

from aquarius.store import Data


@pytest.fixture
def data(tmp_path):
	return Data(tmp_path / "d")


def test_read_default_when_missing(data):
	assert data.read(data.settings_path, {"a": 1}) == {"a": 1}


def test_write_then_read_roundtrip(data):
	data.write(data.schedule_path, {"x": [1, 2], "ü": "é"})
	assert data.read(data.schedule_path, None) == {"x": [1, 2], "ü": "é"}


def test_write_leaves_no_temp_files(data):
	data.write(data.schedule_path, {})
	assert [p.name for p in data.root.iterdir() if p.name.endswith(".tmp")] == []


@pytest.mark.parametrize("pid", ["../x", "A b", "", "a/b", None])
def test_programme_path_rejects_bad_id(data, pid):
	with pytest.raises(ValueError):
		data.programme_path(pid)


def test_programme_ids_sorted(data):
	for pid in ("b", "a"):
		data.write(data.programme_path(pid), {})
	assert data.programme_ids() == ["a", "b"]


def test_lock_is_exclusive(data):
	with data.lock():
		with pytest.raises(TimeoutError):
			with data.lock(timeout=0.2):
				pass


def test_lock_released(data):
	with data.lock():
		pass
	with data.lock(timeout=0.2):
		pass


def test_stale_lock_is_taken_over(data):
	data.lock_path.write_text("")
	old = time.time() - 200
	os.utime(data.lock_path, (old, old))
	with data.lock(timeout=0.5):
		pass
