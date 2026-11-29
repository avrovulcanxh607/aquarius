import json
import threading
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from aquarius.settings import Settings, load_settings, save_settings
from aquarius.store import Data
from aquarius.web import make_server

NOW = datetime(2026, 11, 28, 9, 0, 0)


@pytest.fixture
def server(tmp_path):
	media = tmp_path / "media"
	(media / "show").mkdir(parents=True)
	(media / "show" / "e1.mp4").write_bytes(b"x")
	(media / "show" / "e2.mp4").write_bytes(b"x")
	web_root = tmp_path / "web"
	web_root.mkdir()
	(web_root / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
	(tmp_path / "secret.txt").write_text("secret")
	data = Data(tmp_path / "d")
	save_settings(data, Settings(media_root=str(media)))
	srv = make_server(data, "127.0.0.1", 0, web_root, clock=lambda: NOW, probe=lambda p: 60.0)
	threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
	srv.data = data
	yield srv
	srv.shutdown()
	srv.server_close()


def call(server, method, path, body=None, content_type="application/json"):
	req = Request(f"http://127.0.0.1:{server.server_port}{path}", method=method,
		data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": content_type})
	try:
		with urlopen(req) as r:
			return r.status, json.loads(r.read() or b"null")
	except HTTPError as e:
		return e.code, json.loads(e.read() or b"null")


def raw_get(server, path):
	try:
		with urlopen(f"http://127.0.0.1:{server.server_port}{path}") as r:
			return r.status, r.read()
	except HTTPError as e:
		return e.code, e.read()


def make_programme(server, pid="show"):
	return call(server, "PUT", f"/api/programmes/{pid}", {"title": "Show", "description": "d", "episodes": [{"file": "show/e1.mp4", "duration": 1500}]})


def test_settings_roundtrip(server):
	status, s = call(server, "GET", "/api/settings")
	assert status == 200 and s["ident_seconds"] == 12
	s["ident_seconds"] = 15
	assert call(server, "PUT", "/api/settings", s)[0] == 200
	assert call(server, "GET", "/api/settings")[1]["ident_seconds"] == 15


def test_settings_validation_400(server):
	status, body = call(server, "PUT", "/api/settings", {"ident_seconds": 0})
	assert status == 400 and "ident_seconds" in body["error"]


def test_schedule_roundtrip_and_replan(server):
	make_programme(server)
	schedule = {"weekdays": {"saturday": [{"start": "10:00", "lists": ["show"]}]}, "dates": {}}
	assert call(server, "PUT", "/api/schedule", schedule)[0] == 200
	assert call(server, "GET", "/api/schedule")[1] == schedule
	epg = call(server, "GET", "/api/epg")[1]
	assert epg and epg[0]["title"] == "Show" and epg[0]["start"] == "2026-11-28T10:00:00"
	assert (server.data.root / "epg.json").exists()


def test_schedule_unknown_list_400(server):
	status, body = call(server, "PUT", "/api/schedule", {"weekdays": {"monday": [{"start": "10:00", "lists": ["nope"]}]}})
	assert status == 400 and "nope" in body["error"]


def test_programme_crud(server):
	assert make_programme(server)[0] == 200
	assert call(server, "GET", "/api/programmes")[1] == [{"id": "show", "title": "Show", "episodes": 1}]
	assert call(server, "GET", "/api/programmes/show")[1]["title"] == "Show"
	assert call(server, "DELETE", "/api/programmes/show")[0] == 200
	assert call(server, "GET", "/api/programmes/show")[0] == 404
	assert call(server, "DELETE", "/api/programmes/show")[0] == 404


def test_programme_validation_400(server):
	assert call(server, "PUT", "/api/programmes/x", {"title": "", "episodes": [{"file": "a", "duration": 0}]})[0] == 400


@pytest.mark.parametrize("pid", ["A%20b", "..%2Fx", "x.y"])
def test_programme_bad_id_400(server, pid):
	assert call(server, "GET", f"/api/programmes/{pid}")[0] == 400


def test_scan_adds_episodes(server):
	make_programme(server)
	status, p = call(server, "POST", "/api/programmes/show/scan", {"folder": "show"})
	assert status == 200 and [e["file"] for e in p["episodes"]] == ["show/e1.mp4", "show/e2.mp4"]
	assert call(server, "POST", "/api/programmes/show/scan", {"folder": "show"})[1]["episodes"] == p["episodes"]


@pytest.mark.parametrize("folder", ["..", "../x", "/etc"])
def test_scan_traversal_400(server, folder):
	make_programme(server)
	assert call(server, "POST", "/api/programmes/show/scan", {"folder": folder})[0] == 400


def test_epg_endpoint_empty(server):
	assert call(server, "GET", "/api/epg") == (200, [])


def test_static_served_and_no_escape(server):
	assert raw_get(server, "/")[1] == b"<h1>hi</h1>"
	assert raw_get(server, "/index.html")[0] == 200
	assert raw_get(server, "/../secret.txt")[0] == 404
	assert raw_get(server, "/%2e%2e/secret.txt")[0] == 404
	assert raw_get(server, "/nope.js")[0] == 404


def test_json_content_type_required_for_changes(server):
	assert call(server, "PUT", "/api/settings", {"ident_seconds": 15}, content_type="text/plain")[0] == 415
	assert call(server, "DELETE", "/api/programmes/x", content_type="text/plain")[0] == 415


def test_invalid_json_400(server):
	req = Request(f"http://127.0.0.1:{server.server_port}/api/settings", method="PUT", data=b"{nope", headers={"Content-Type": "application/json"})
	with pytest.raises(HTTPError) as e:
		urlopen(req)
	assert e.value.code == 400


def raw(server, method, path, headers, body=b"{}"):
	req = Request(f"http://127.0.0.1:{server.server_port}{path}", method=method, data=body, headers=headers)
	try:
		with urlopen(req) as r:
			return r.status
	except HTTPError as e:
		return e.code


def test_csrf_content_type_must_be_exact(server):
	status = raw(server, "PUT", "/api/schedule", {"Content-Type": "text/plain;x=application/json"})
	assert status == 415


def test_foreign_host_and_origin_refused(server):
	assert raw(server, "GET", "/api/settings", {"Host": "evil.example"}, None) == 403
	assert raw(server, "PUT", "/api/schedule", {"Content-Type": "application/json", "Origin": "http://evil.example"}) == 403


def test_password_hidden_and_kept(server):
	data = server.data
	save_settings(data, Settings(media_root="/m", obs_password="hunter2"))
	status, body = call(server, "GET", "/api/settings")
	assert body["obs_password"] == ""
	call(server, "PUT", "/api/settings", body)
	assert load_settings(data).obs_password == "hunter2"


def test_programme_rejects_bad_files_and_durations(server):
	for episode in ({"file": "../x.mp4", "duration": 10}, {"file": "/abs.mp4", "duration": 10},
		{"file": "a.mp4", "duration": float("inf")}, {"file": "a.mp4", "duration": 1e12}):
		status, _ = call(server, "PUT", "/api/programmes/p", {"title": "P", "episodes": [episode]})
		assert status == 400


def test_bad_content_length_and_null_byte(server):
	assert raw(server, "PUT", "/api/schedule", {"Content-Type": "application/json", "Content-Length": "-5"}) == 400
	assert raw(server, "GET", "/%00", {}, None) == 404


def test_unhashable_list_name_is_400(server):
	status, _ = call(server, "PUT", "/api/schedule", {"weekdays": {"monday": [{"start": "10:00", "lists": [["a"]]}]}, "dates": {}})
	assert status == 400
