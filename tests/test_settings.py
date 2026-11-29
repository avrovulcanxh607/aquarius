import pytest

from aquarius.settings import Settings, load_settings, save_settings, validate_settings
from aquarius.store import Data


def test_defaults_when_file_missing(tmp_path):
	s = load_settings(Data(tmp_path))
	assert s.ident_seconds == 12 and s.plan_days == 3 and s.web_host == "127.0.0.1"


def test_unknown_keys_ignored(tmp_path):
	d = Data(tmp_path)
	d.write(d.settings_path, {"ident_seconds": 15, "nonsense": 1})
	assert load_settings(d).ident_seconds == 15


def test_roundtrip(tmp_path):
	d = Data(tmp_path)
	save_settings(d, Settings(channel_name="X", plan_days=5))
	assert load_settings(d).channel_name == "X" and load_settings(d).plan_days == 5


def test_valid_defaults():
	assert validate_settings(Settings()) == []


@pytest.mark.parametrize("field,value", [
	("ident_seconds", 0), ("plan_days", 2), ("obs_port", 70000), ("web_port", 0),
	("scene_clock", " "), ("ident_seconds", "12"), ("plan_days", True), ("channel_name", 5),
])
def test_validate_rejects(field, value):
	assert validate_settings(Settings(**{field: value}))


def test_empty_media_root_and_password_allowed():
	assert validate_settings(Settings(media_root="", obs_password="")) == []


def test_upper_bounds():
	assert validate_settings(Settings(plan_days=31))
	assert validate_settings(Settings(ident_seconds=3601))
