def build_epg(events, now):
	return [
		{
			"start": e.start.isoformat(timespec="seconds"),
			"end": e.end.isoformat(timespec="seconds"),
			"title": e.title,
			"description": e.description,
		}
		for e in events
		if e.kind == "programme" and e.end > now
	]


def write_epg(data, settings, events, now):
	path = data.root / settings.epg_path
	path.parent.mkdir(parents=True, exist_ok=True)
	data.write(path, build_epg(events, now))
