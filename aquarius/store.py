import json
import os
import re
import threading
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

_ID = re.compile(r"[a-z0-9_]+")
LOCK_STALE_SECONDS = 120


class Data:
	def __init__(self, root):
		self.root = Path(root)
		self.programmes_dir = self.root / "programmes"
		self.plan_dir = self.root / "plan"
		self.programmes_dir.mkdir(parents=True, exist_ok=True)
		self.plan_dir.mkdir(parents=True, exist_ok=True)
		self.settings_path = self.root / "settings.json"
		self.schedule_path = self.root / "schedule.json"
		self.state_path = self.root / "state.json"
		self.lock_path = self.root / "plan.lock"

	def read(self, path, default):
		try:
			with open(path, encoding="utf-8") as f:
				return json.load(f)
		except FileNotFoundError:
			return default

	def write(self, path, obj):
		path = Path(path)
		# unique temp name so two writers never share a temp file
		tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
		with open(tmp, "w", encoding="utf-8") as f:
			json.dump(obj, f, indent=2, ensure_ascii=False)
		os.replace(tmp, path)

	def programme_path(self, pid):
		if not isinstance(pid, str) or not _ID.fullmatch(pid):
			raise ValueError(f"invalid programme id: {pid!r}")
		return self.programmes_dir / f"{pid}.json"

	def programme_ids(self):
		return sorted(p.stem for p in self.programmes_dir.glob("*.json") if _ID.fullmatch(p.stem))

	def plan_path(self, day):
		return self.plan_dir / f"{day.isoformat()}.json"

	@contextmanager
	def lock(self, timeout=30.0):
		deadline = time.monotonic() + timeout
		while True:
			try:
				fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
				os.close(fd)
				break
			except FileExistsError:
				try:
					if time.time() - os.path.getmtime(self.lock_path) > LOCK_STALE_SECONDS:
						os.unlink(self.lock_path)
						continue
				except OSError:
					continue
				if time.monotonic() >= deadline:
					raise TimeoutError("plan lock is busy")
				time.sleep(0.05)
		try:
			yield
		finally:
			try:
				os.unlink(self.lock_path)
			except OSError:
				pass
