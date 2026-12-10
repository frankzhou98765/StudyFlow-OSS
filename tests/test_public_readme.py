from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

from backend.planner import sample_state
from scripts.windows_demo.build import VERSION


ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text("utf-8")


def test_readme_links_to_the_windows_asset_local_files_and_headings():
    links = re.findall(r"\]\(([^)]+)\)", README)
    headings = re.findall(r"^#{1,6} (.+)$", README, re.MULTILINE)
    anchors = {re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-") for heading in headings}
    assert (
        f"https://github.com/frankzhou98765/StudyFlow-OSS/releases/download/v{VERSION}/"
        f"StudyFlow-v{VERSION}-Windows-x64.zip"
    ) in links
    for link in links:
        parsed = urlsplit(link)
        if parsed.scheme:
            continue
        if parsed.path:
            assert (ROOT / parsed.path).is_file(), link
        elif parsed.fragment:
            assert unquote(parsed.fragment) in anchors, link


def test_readme_example_matches_the_bundled_python_plan():
    tasks = sample_state()["tasks"]
    days = {task["date"] for task in tasks}
    assert f"{len(days)} 天" in README
    assert f"{len(tasks)} 项任务" in README

    cited_exercises = re.findall(r"「(动手练习 · [^」]+)」", README)
    available_exercises = {task["title"] for task in tasks if task["kind"] == "practice"}
    assert cited_exercises
    assert set(cited_exercises) <= available_exercises
