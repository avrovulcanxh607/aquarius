import argparse
from pathlib import Path

from .settings import load_settings
from .store import Data


def main():
	parser = argparse.ArgumentParser(prog="aquarius")
	parser.add_argument("command", choices=["play", "web", "import"])
	parser.add_argument("source", nargs="?", help="folder with old programme json files (import only)")
	parser.add_argument("--data", default="data")
	args = parser.parse_args()

	data = Data(Path(args.data))
	settings = load_settings(data)
	if args.command == "import":
		from datetime import datetime
		from .importer import import_old
		from .planner import plan
		from .probe import probe_duration
		if not args.source or not settings.media_root:
			raise SystemExit("usage: python -m aquarius import <folder with json files>  (media_root must be set in Settings)")
		# a trailing backslash before the closing quote leaves a stray quote on Windows
		source = Path(args.source.strip('"'))
		if not source.is_dir():
			raise SystemExit(f"not a folder: {source} (do not end the path with a backslash)")
		if not import_old(data, Path(settings.media_root), source, probe_duration):
			raise SystemExit(f"no .json files in {source}")
		plan(data, settings, datetime.now())
	elif args.command == "play":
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
