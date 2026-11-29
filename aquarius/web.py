import json
import math
import mimetypes
import re
import threading
import traceback
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from .epg import build_epg
from .planner import plan, read_plan
from .probe import probe_duration, scan_folder
from .schedule import validate_schedule
from .settings import Settings, load_settings, save_settings, validate_settings

MAX_BODY = 5 * 1024 * 1024
MAX_DURATION = 86400
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_PROGRAMME = re.compile(r"/api/programmes/([^/]+)")
_SCAN = re.compile(r"/api/programmes/([^/]+)/scan")


class ApiError(Exception):
	def __init__(self, status, message):
		super().__init__(message)
		self.status = status


def _is_relative(path):
	for flavour in (PurePosixPath, PureWindowsPath):
		pure = flavour(path)
		if pure.is_absolute() or pure.drive or pure.root or ".." in pure.parts:
			return False
	return "\0" not in path


def validate_programme(p):
	if not isinstance(p, dict):
		return ["programme must be an object"]
	errors = []
	if not isinstance(p.get("title"), str) or not p["title"].strip():
		errors.append("title: must not be empty")
	if not isinstance(p.get("description", ""), str):
		errors.append("description: must be text")
	episodes = p.get("episodes")
	if not isinstance(episodes, list):
		return errors + ["episodes: must be a list"]
	for i, ep in enumerate(episodes):
		if not isinstance(ep, dict):
			errors.append(f"episodes[{i}]: must be an object")
			continue
		if not isinstance(ep.get("file"), str) or not ep["file"].strip():
			errors.append(f"episodes[{i}]: file must not be empty")
		elif not _is_relative(ep["file"]):
			errors.append(f"episodes[{i}]: file must be a relative path inside the media root")
		duration = ep.get("duration")
		if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or not 0 < duration <= MAX_DURATION:
			errors.append(f"episodes[{i}]: duration must be between 0 and {MAX_DURATION} seconds")
		for key in ("title", "description"):
			if key in ep and not isinstance(ep[key], str):
				errors.append(f"episodes[{i}]: {key} must be text")
	return errors


def make_server(data, host, port, web_root, clock=datetime.now, probe=probe_duration):
	web_root = web_root.resolve()
	known_settings = {f.name for f in fields(Settings)}
	write_lock = threading.Lock()
	host_is_local = host in LOCAL_HOSTS

	def replan():
		try:
			plan(data, load_settings(data), clock())
		except TimeoutError:
			raise ApiError(503, "saved, but the planner is busy: save again to replan")

	def programme_id(raw):
		try:
			data.programme_path(raw)
		except ValueError:
			raise ApiError(400, "invalid programme id")
		return raw

	def read_programme(pid):
		programme = data.read(data.programme_path(pid), None)
		if programme is None:
			raise ApiError(404, "unknown programme")
		return programme

	def handle(method, path, body):
		if path == "/api/settings":
			if method == "GET":
				return {**asdict(load_settings(data)), "obs_password": ""}
			if method == "PUT":
				if not isinstance(body, dict):
					raise ApiError(400, "settings must be an object")
				settings = Settings(**{k: v for k, v in body.items() if k in known_settings})
				if settings.obs_password == "":
					# an empty password means unchanged
					settings.obs_password = load_settings(data).obs_password
				errors = validate_settings(settings)
				if errors:
					raise ApiError(400, "; ".join(errors))
				save_settings(data, settings)
				replan()
				return {**asdict(settings), "obs_password": ""}
		elif path == "/api/schedule":
			if method == "GET":
				return data.read(data.schedule_path, {"weekdays": {}, "dates": {}})
			if method == "PUT":
				errors = validate_schedule(body, set(data.programme_ids()))
				if errors:
					raise ApiError(400, "; ".join(errors))
				data.write(data.schedule_path, body)
				replan()
				return body
		elif path == "/api/programmes" and method == "GET":
			result = []
			for pid in data.programme_ids():
				p = data.read(data.programme_path(pid), {})
				result.append({"id": pid, "title": p.get("title", pid), "episodes": len(p.get("episodes", []))})
			return result
		elif path == "/api/epg" and method == "GET":
			now = clock()
			return build_epg(read_plan(data), now)
		elif _SCAN.fullmatch(path) and method == "POST":
			pid = programme_id(_SCAN.fullmatch(path).group(1))
			programme = read_programme(pid)
			folder = body.get("folder") if isinstance(body, dict) else None
			if not isinstance(folder, str) or not folder.strip():
				raise ApiError(400, "folder is required")
			existing = {ep["file"] for ep in programme.get("episodes", [])}
			try:
				found = scan_folder(load_settings(data).media_root, folder, existing, probe)
			except ValueError as e:
				raise ApiError(400, str(e))
			with write_lock:
				programme = read_programme(pid)
				have = {e["file"] for e in programme.get("episodes", [])}
				programme.setdefault("episodes", []).extend(ep for ep in found if ep["file"] not in have)
				data.write(data.programme_path(pid), programme)
				replan()
			return programme
		elif _PROGRAMME.fullmatch(path):
			pid = programme_id(_PROGRAMME.fullmatch(path).group(1))
			if method == "GET":
				return read_programme(pid)
			if method == "PUT":
				errors = validate_programme(body)
				if errors:
					raise ApiError(400, "; ".join(errors))
				data.write(data.programme_path(pid), body)
				replan()
				return body
			if method == "DELETE":
				read_programme(pid)
				data.programme_path(pid).unlink()
				replan()
				return {}
		raise ApiError(404, "not found")

	class Handler(BaseHTTPRequestHandler):
		def log_message(self, *args):
			pass

		def _send(self, status, payload, content_type="application/json"):
			if content_type == "application/json":
				payload = json.dumps(payload).encode()
			self.send_response(status)
			self.send_header("Content-Type", content_type)
			self.send_header("Content-Length", str(len(payload)))
			self.send_header("X-Content-Type-Options", "nosniff")
			self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:")
			self.end_headers()
			self.wfile.write(payload)

		def _static(self, path):
			relative = "index.html" if path == "/" else unquote(path).lstrip("/")
			try:
				target = (web_root / relative).resolve()
			except ValueError:
				return self._send(404, {"error": "not found"})
			if web_root not in target.parents or not target.is_file():
				return self._send(404, {"error": "not found"})
			kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
			if kind.startswith("text/") or kind.endswith("javascript"):
				kind += "; charset=utf-8"
			self._send(200, target.read_bytes(), kind)

		def _check_origin(self):
			# on a loopback bind only local host names are served (DNS rebinding)
			host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
			if host_is_local and host not in LOCAL_HOSTS:
				raise ApiError(403, "unknown host")
			origin = self.headers.get("Origin")
			if origin and urlparse(origin).netloc != self.headers.get("Host"):
				raise ApiError(403, "cross-origin request refused")

		def _dispatch(self, method):
			path = urlparse(self.path).path
			if not path.startswith("/api/"):
				if method == "GET":
					return self._static(path)
				return self._send(405, {"error": "method not allowed"})
			try:
				self._check_origin()
				body = None
				if method != "GET":
					# a JSON content type cannot be sent cross-site without a preflight
					kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
					if kind != "application/json":
						raise ApiError(415, "Content-Type must be application/json")
					try:
						length = int(self.headers.get("Content-Length") or 0)
					except ValueError:
						raise ApiError(400, "invalid Content-Length")
					if length < 0:
						raise ApiError(400, "invalid Content-Length")
					if length > MAX_BODY:
						raise ApiError(413, "body too large")
					raw = self.rfile.read(length)
					try:
						body = json.loads(raw) if raw else None
					except ValueError:
						raise ApiError(400, "invalid JSON")
				if method == "GET" or _SCAN.fullmatch(path):
					# scanning probes many files and takes the lock itself only to write
					result = handle(method, path, body)
				else:
					with write_lock:
						result = handle(method, path, body)
				self._send(200, result)
			except ApiError as e:
				self._send(e.status, {"error": str(e)})
			except Exception as e:
				traceback.print_exc()
				self._send(500, {"error": f"internal error: {e}"})

		def do_GET(self):
			self._dispatch("GET")

		def do_PUT(self):
			self._dispatch("PUT")

		def do_POST(self):
			self._dispatch("POST")

		def do_DELETE(self):
			self._dispatch("DELETE")

	server = ThreadingHTTPServer((host, port), Handler)
	server.daemon_threads = True
	return server
