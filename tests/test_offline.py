import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PAGE_FILES = [
    path
    for folder in ("templates", "static")
    for path in (ROOT / folder).rglob("*")
    if path.suffix in {".html", ".js", ".css"}
]


@pytest.mark.parametrize("path", PAGE_FILES, ids=lambda path: path.name)
def test_pages_load_nothing_from_the_internet(path):
    text = path.read_text(encoding="utf-8")

    # "http://", "https://" and protocol-relative "//host" addresses.
    assert not re.findall(r"https?://\S+|[\"'(]//\w[^\"')\s]*", text)
