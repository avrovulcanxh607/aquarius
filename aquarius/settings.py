from dataclasses import asdict, dataclass, fields


@dataclass
class Settings:
	channel_name: str = "Aquarius"
	media_root: str = ""
	ident_seconds: int = 12
	plan_days: int = 3
	epg_path: str = "epg.json"
	obs_host: str = "localhost"
	obs_port: int = 4455
	obs_password: str = ""
	scene_media: str = "Media 1"
	source_vt: str = "VT 1"
	scene_clock: str = "Clock"
	scene_ident: str = "Ident"
	scene_breakfiller: str = "Breakfiller"
	scene_teletext: str = "OS 1"
	web_host: str = "127.0.0.1"
	web_port: int = 8080


_KNOWN = {f.name for f in fields(Settings)}
_MAY_BE_EMPTY = {"media_root", "obs_password"}


def load_settings(data):
	raw = data.read(data.settings_path, {})
	return Settings(**{k: v for k, v in raw.items() if k in _KNOWN})


def save_settings(data, settings):
	data.write(data.settings_path, asdict(settings))


def validate_settings(s):
	errors = []
	defaults = Settings()
	for f in fields(Settings):
		value = getattr(s, f.name)
		want = type(getattr(defaults, f.name))
		if not isinstance(value, want) or (want is int and isinstance(value, bool)):
			errors.append(f"{f.name}: must be {want.__name__}")
		elif want is str and not value.strip() and f.name not in _MAY_BE_EMPTY:
			errors.append(f"{f.name}: must not be empty")
	if errors:
		return errors
	if s.ident_seconds < 1:
		errors.append("ident_seconds: must be at least 1")
	if s.ident_seconds > 3600:
		errors.append("ident_seconds: must be at most 3600")
	if not 3 <= s.plan_days <= 30:
		errors.append("plan_days: must be 3-30")
	for name in ("obs_port", "web_port"):
		if not 1 <= getattr(s, name) <= 65535:
			errors.append(f"{name}: must be 1-65535")
	return errors
