import pytest

from aquarius.obs import Obs
from aquarius.settings import Settings


class Response:
	def __init__(self, status, datain=None):
		self.status, self.datain = status, datain


class FakeClient:
	def __init__(self, ok):
		self.ok, self.calls = ok, []

	def call(self, request):
		self.calls.append(type(request).__name__)
		return Response(self.ok, {"comment": "No input was found"})


def test_failed_request_raises_with_reason():
	obs = Obs(Settings())
	obs.client = FakeClient(False)
	with pytest.raises(RuntimeError, match="SetCurrentProgramScene failed"):
		obs.program("Clock")


def test_successful_calls_pass():
	obs = Obs(Settings())
	obs.client = FakeClient(True)
	obs.program("Clock")
	obs.seek(3)
	assert obs.client.calls == ["SetCurrentProgramScene", "SetMediaInputCursor"]
