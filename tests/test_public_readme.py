from pathlib import Path
import re
from urllib.parse import urlsplit

from scripts.windows_demo.build import VERSION


ROOT = Path(__file__).resolve().parents[1]


def test_readme_links_to_the_windows_asset_and_local_files():
    readme = (ROOT / "README.md").read_text("utf-8")
    links = re.findall(r"\]\(([^)]+)\)", readme)
    assert (
        f"https://github.com/frankzhou98765/StudyFlow-OSS/releases/download/v{VERSION}/"
        f"StudyFlow-v{VERSION}-Windows-x64.zip"
    ) in links
    for link in links:
        parsed = urlsplit(link)
        if not parsed.scheme:
            assert (ROOT / parsed.path).is_file(), link
