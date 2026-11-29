import argparse
from pathlib import Path

from .settings import load_settings
from .store import Data


def main():
	parser = argparse.ArgumentParser(prog="aquarius")
	parser.add_argument("command", choices=["play", "web"])
	parser.add_argument("--data", default="data")
	args = parser.parse_args()

	data = Data(Path(args.data))
	settings = load_settings(data)
	if args.command == "play":
		from .playout import run
		run(data, settings)
	else:
		from .web import make_server
		web_root = Path(__file__).parent.parent / "web"
		server = make_server(data, settings.web_host, settings.web_port, web_root)
		print(f"Web UI on http://{settings.web_host}:{settings.web_port}/")
		try:
			server.serve_forever()
		except KeyboardInterrupt:
			pass


if __name__ == "__main__":
	main()
