import re
from pathlib import Path

WEB = Path(__file__).parent.parent / "web"


def test_no_external_urls_or_inline_handlers():
	for name in ("index.html", "app.js", "style.css"):
		text = (WEB / name).read_text(encoding="utf-8")
		assert not re.search(r"https?://", text), name
	html = (WEB / "index.html").read_text(encoding="utf-8")
	assert not re.search(r"\son\w+=", html) and "style=" not in html


def test_vendor_files_present():
	for name in ("98.css", "LICENSE-98.css", "ms_sans_serif.woff2", "ms_sans_serif_bold.woff2"):
		assert (WEB / "vendor" / name).is_file(), name


def test_every_script_id_exists_in_html():
	html = (WEB / "index.html").read_text(encoding="utf-8")
	js = (WEB / "app.js").read_text(encoding="utf-8")
	ids = set(re.findall(r'\$\("#([\w-]+)"\)', js)) - {"s-${key}"}
	missing = [i for i in ids if f'id="{i}"' not in html]
	assert missing == []
