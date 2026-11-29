import json


def import_old(data, media_root, source_dir, probe, log=print):
	# convert programme files with "url" entries (no duration) to the current format
	count = 0
	for source in sorted(source_dir.glob("*.json")):
		old = json.loads(source.read_text(encoding="utf-8"))
		episodes = []
		total = len(old.get("episodes", []))
		log(f"{source.stem}: reading {total} episodes")
		for done, ep in enumerate(old.get("episodes", []), 1):
			if done % 25 == 0:
				log(f"  {done}/{total}")
			name = ep.get("file") or ep.get("url")
			duration = ep.get("duration") or probe(media_root / name)
			if not name or not duration:
				log(f"skipped (no duration): {name}")
				continue
			new = {"file": name, "duration": duration}
			new.update({k: ep[k] for k in ("title", "description") if k in ep})
			episodes.append(new)
		data.write(data.programme_path(source.stem), {"title": old["title"], "description": old.get("description", ""), "episodes": episodes})
		log(f"{source.stem}: {len(episodes)} episodes")
		count += 1
	return count
