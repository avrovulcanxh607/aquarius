import time

from obswebsocket import obsws, requests


class Obs:
	def __init__(self, settings):
		self.settings = settings
		self.client = None

	def connect(self):
		s = self.settings
		client = obsws(s.obs_host, s.obs_port, s.obs_password)
		client.connect()
		self.client = client

	def _media(self, action):
		self.client.call(requests.TriggerMediaInputAction(
			inputName=self.settings.source_vt, mediaAction=f"OBS_WEBSOCKET_MEDIA_INPUT_ACTION_{action}"))

	def program(self, scene):
		self.client.call(requests.SetCurrentProgramScene(sceneName=scene))

	def load(self, file):
		name = self.settings.source_vt
		self.client.call(requests.SetInputSettings(inputName=name, inputSettings={"local_file": file}))
		self._media("STOP")
		time.sleep(1)  # let OBS open the file
		self._media("RESTART")
		time.sleep(1)  # let it start decoding
		self.client.call(requests.SetMediaInputCursor(inputName=name, mediaCursor=5000))
		self._media("PAUSE")

	def seek(self, seconds):
		self.client.call(requests.SetMediaInputCursor(inputName=self.settings.source_vt, mediaCursor=int(seconds * 1000)))
