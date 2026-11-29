import time
from datetime import datetime, timedelta

from .planner import plan, read_plan
from .settings import load_settings

SEEK_AFTER_SECONDS = 2


class Playout:
	def __init__(self, data, settings, obs, clock, rng=None, log=print):
		self.data, self.settings, self.obs, self.clock, self.rng, self.log = data, settings, obs, clock, rng, log
		self.connected = False
		self.events = []
		self.fired = set()
		self.loaded = None
		self._signature = None

	def _scene_for(self, event):
		s = self.settings
		return {
			"programme": s.scene_media,
			"scene": event.scene,
			"clock": s.scene_clock,
			"teletext": s.scene_teletext,
			"breakfiller": s.scene_breakfiller,
			"ident": s.scene_ident,
		}[event.kind]

	def _ensure_plan(self, now):
		settings = load_settings(self.data)
		days = [now.date() + timedelta(days=n) for n in range(settings.plan_days)]
		if any(not self.data.plan_path(day).exists() for day in days):
			plan(self.data, settings, now, self.rng)

	def _reload(self):
		files = sorted(self.data.plan_dir.glob("*.json"))
		signature = tuple((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in files)
		if signature != self._signature:
			self.events = read_plan(self.data)
			self._signature = signature
			alive = {(e.start, e.kind) for e in self.events}
			self.fired &= alive

	def _preload_after(self, event):
		following = next((e for e in self.events if e.start >= event.end), None)
		if following and following.kind == "programme" and self.loaded != following.file:
			self.obs.load(following.file)
			self.loaded = following.file

	def _fire(self, event):
		if event.kind == "programme" and self.loaded != event.file:
			self.obs.load(event.file)
			self.loaded = event.file
		self.obs.program(self._scene_for(event))
		if event.kind == "programme":
			elapsed = (self.clock() - event.start).total_seconds()
			if elapsed >= SEEK_AFTER_SECONDS:
				# OBS restarts the source on activation, so the seek has to come after the switch
				self.obs.seek(elapsed)
		else:
			self._preload_after(event)

	def tick(self):
		now = self.clock()
		try:
			self._ensure_plan(now)
			self._reload()
		except Exception as e:
			self.log(f"planning failed: {e}")
		current = next((e for e in self.events if e.start <= now < e.end), None)
		if current is None or (current.start, current.kind) in self.fired:
			return
		try:
			self._fire(current)
		except Exception as e:
			self.log(f"OBS error: {e}")
			self.connected = False
			return
		self.fired.add((current.start, current.kind))
		self.log(f"{now:%H:%M:%S} {current.kind} {current.title or current.scene}")


def run(data, settings):
	from .obs import Obs

	obs = Obs(settings)
	playout = Playout(data, settings, obs, datetime.now)
	while True:
		if not playout.connected:
			try:
				obs.connect()
				playout.connected = True
				playout.loaded = None
				print("connected to OBS")
			except Exception as e:
				print(f"cannot connect to OBS: {e}")
				time.sleep(5)
				continue
		playout.tick()
		time.sleep(0.5)
