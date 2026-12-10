from io import BytesIO
import hashlib
import os
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from scripts.windows_demo import build, launch


def test_demo_uses_its_own_store_and_ignores_live_configuration(tmp_path):
    with patch.object(os, "environ", {
        "PLANNER_MODE": "llm", "PLANNER_DB": "private.db", "PLANNER_AUTH_MODE": "accounts",
        "PLANNER_FRONTEND_DIR": "private-site", "PLANNER_WORKER_PARENT_PID": "123",
        "DEEPSEEK_SEARCH_API_KEY": "test", "LLM_API_KEY_FILE": "private.key",
        "ACCOUNT_ENCRYPTION_KEY_FILE": "private.key", "SMTP_PASSWORD": "test",
    }):
        launch.configure(tmp_path)
        assert os.environ["PLANNER_MODE"] == "demo"
        assert os.environ["PLANNER_AUTH_MODE"] == "local"
        assert Path(os.environ["PLANNER_DB"]) == tmp_path / "demo-data/planner.db"
        assert Path(os.environ["PLANNER_AUTH_ROOT"]) == tmp_path / "demo-data/accounts"
        assert Path(os.environ["PLANNER_FRONTEND_DIR"]) == tmp_path / "dist"
        assert os.environ["PYTHON_DOTENV_DISABLED"] == "1"
        assert not {"LLM_API_KEY_FILE", "DEEPSEEK_SEARCH_API_KEY", "SMTP_PASSWORD",
                    "ACCOUNT_ENCRYPTION_KEY_FILE", "PLANNER_WORKER_PARENT_PID"} & os.environ.keys()


def test_runtime_uses_only_verified_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "HERE", tmp_path)
    data = BytesIO()
    with ZipFile(data, "w") as package:
        package.writestr("demo_module.py", b"")
    blob = data.getvalue()
    dep = "public_module-1-py3-none-any.whl"
    cache = tmp_path / "cache"
    cache.mkdir()
    (tmp_path / "windows-x64.sha256").write_text(f"{hashlib.sha256(blob).hexdigest()} {dep}\n")
    (cache / dep).write_bytes(blob)
    (cache / ".env").write_text("private fixture")
    (cache / "accounts.db").write_bytes(b"private fixture")
    assert list(build.bundled_runtime(cache)) == [("runtime/Lib/site-packages/demo_module.py", b"")]
    (cache / dep).write_bytes(b"unexpected")
    with pytest.raises(ValueError, match="checksum"):
        list(build.bundled_runtime(cache))


@pytest.mark.parametrize("name", ["../data/planner.db", "/secrets", "C:/secrets", "dir\\x"])
def test_rejects_paths_outside_the_package(name):
    with pytest.raises(ValueError):
        build.safe_path(name)


def test_release_does_not_overwrite_an_existing_zip(tmp_path):
    output = tmp_path / "release.zip"
    output.write_bytes(b"previous")
    with pytest.raises(FileExistsError):
        build.build("HEAD", tmp_path, output)
    assert output.read_bytes() == b"previous"


def test_private_files_never_reach_the_frontend_build(tmp_path, monkeypatch):
    archive = BytesIO()
    with ZipFile(archive, "w") as source:
        source.writestr("backend/main.py", b"example program")
        source.writestr("backend/backup.sqlite", b"private")
        source.writestr("public/assets/notes-share.json", b"{}")
        source.writestr("public/assets/private-export.js", b"private")
        source.writestr("public/.env", b"private")
        source.writestr("index.html", b"public entry")
    monkeypatch.setattr(build.subprocess, "check_output", lambda *args, **kwargs: archive.getvalue())

    def frontend(command, **kwargs):
        if command[1].endswith("frontend.mjs"):
            assert not (tmp_path / "public/.env").exists()
            assert not (tmp_path / "public/assets/private-export.js").exists()
            assert (tmp_path / "public/assets/notes-share.json").is_file()
            (tmp_path / "dist").mkdir()
            (tmp_path / "dist/index.html").write_bytes(b"public entry")

    monkeypatch.setattr(build.subprocess, "run", frontend)
    assert dict(build.app_files("HEAD", tmp_path)) == {
        "backend/main.py": b"example program", "dist/index.html": b"public entry"
    }
