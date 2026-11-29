import json
import subprocess
from pathlib import Path

EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".mpg", ".mpeg", ".ts", ".m4v"}


def probe_duration(path):
	try:
		result = subprocess.run(
			["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
			capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
		)
		duration = float(json.loads(result.stdout)["format"]["duration"])
	except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
		return None
	return duration if duration > 0 else None


def scan_folder(media_root, folder, existing, probe=probe_duration):
	if not media_root:
		raise ValueError("media_root is not set")
	root = Path(media_root).resolve()
	target = (root / folder).resolve()
	if target != root and root not in target.parents:
		raise ValueError("folder is outside media_root")
	if not target.is_dir():
		raise ValueError("folder does not exist")
	found = []
	for path in sorted(target.rglob("*")):
		if path.suffix.lower() not in EXTENSIONS or not path.is_file():
			continue
		relative = path.relative_to(root).as_posix()
		if relative in existing:
			continue
		duration = probe(path)
		if duration:
			found.append({"file": relative, "duration": duration})
	return found
