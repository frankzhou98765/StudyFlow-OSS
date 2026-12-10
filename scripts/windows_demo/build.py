"""Build the offline Windows demo from committed application files and pinned official binaries."""
import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
VERSION = "0.1.0"
ENTRY_FILES = ("launch.py", "启动知序.cmd", "快速开始.txt")
FRONTEND = ("src", "public", "index.html", "vite.config.ts", "tsconfig.json", "package.json")
PUBLIC_ASSETS = {"assets/notes-brand-192.png", "assets/notes-brand-512.png", "assets/notes-share.json"}


def official_inputs(cache):
    """Verify cached bytes too; an unrelated file in the cache can never enter the ZIP."""
    cache.mkdir(parents=True, exist_ok=True)
    for line in (HERE / "windows-x64.sha256").read_text("ascii").splitlines():
        expected, name = line.split()
        path = cache / name
        if path.is_file():
            body = path.read_bytes()
        else:
            if name.endswith(".whl"):
                project, version = name.split("-")[:2]
                with urlopen(f"https://pypi.org/pypi/{project}/{version}/json", timeout=30) as response:
                    files = json.load(response)["urls"]
                url = next(f["url"] for f in files if f["filename"] == name and f["digests"]["sha256"] == expected)
            else:
                version = name.split("-")[1]
                url = f"https://www.python.org/ftp/python/{version}/{name}"
            with urlopen(url, timeout=90) as response:
                body = response.read()
        if hashlib.sha256(body).hexdigest() != expected:
            raise ValueError(f"Official dependency checksum mismatch: {name}")
        if not path.exists():
            path.write_bytes(body)
        yield name, body


def safe_path(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or ":" in name or "\\" in name:
        raise ValueError(f"Unsafe archive member: {name}")
    return path


def archive_files(body):
    with ZipFile(BytesIO(body)) as archive:
        for entry in archive.infolist():
            if not entry.is_dir():
                yield safe_path(entry.filename), archive.read(entry)


def bundled_runtime(cache):
    for name, artifact in official_inputs(cache):
        wheel = name.endswith(".whl")
        prefix = "runtime/Lib/site-packages/" if wheel else "runtime/"
        for path, body in archive_files(artifact):
            if wheel and path.parts[0].endswith(".data"):
                raise ValueError(f"Wheel requires an install scheme: {name}")
            if not wheel and path.suffix == "._pth":
                body = b"python314.zip\r\n.\r\nLib/site-packages\r\n..\r\n"
            yield prefix + path.as_posix(), body


def app_files(source, stage):
    raw = subprocess.check_output(["git", "archive", "--format=zip", source, "backend", *FRONTEND], cwd=ROOT)
    for path, body in archive_files(raw):
        if path.parts[0] == "backend":
            if path.suffix == ".py" or path.as_posix() in {"backend/voice.ps1", "backend/extract_ocr.ps1"}:
                yield path.as_posix(), body
        else:
            if path.parts[0] == "public" and path.relative_to("public").as_posix() not in PUBLIC_ASSETS:
                continue
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(body)
    modules = ROOT / "node_modules"
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("VITE_", "DOTENV_", "NODE_OPTIONS"))}
    subprocess.run(["node", str(modules / "vue-tsc/bin/vue-tsc.js"), "--noEmit"], cwd=stage, env=env, check=True)
    subprocess.run(["node", str(HERE / "frontend.mjs"), str(stage)], cwd=stage, env=env, check=True)
    dist = stage / "dist"
    if not (dist / "index.html").is_file():
        raise ValueError("Frontend build is missing its entry")
    illustrations = {
        hashlib.sha256(image.read_bytes()).digest()
        for group in ("avatars", "models")
        for image in (stage / "src/assets" / group).glob("*")
        if image.suffix in {".png", ".svg"}
    }
    for path in sorted(dist.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(dist)
        body = path.read_bytes()
        if relative.as_posix() != "index.html" and not (
            relative.parts[0] == "assets" and (
                relative.suffix in {".js", ".css", ".woff", ".woff2", ".ttf"}
                or relative.suffix in {".png", ".svg"} and hashlib.sha256(body).digest() in illustrations
                or relative.as_posix() in PUBLIC_ASSETS
                or relative.as_posix() == "assets/third-party-licenses.txt"
            )
        ):
            raise ValueError(f"Unreviewed frontend asset: {relative}")
        yield "dist/" + relative.as_posix(), body


def build(source, cache, output):
    if output.exists():
        raise FileExistsError(output)
    revision = subprocess.check_output(["git", "rev-parse", "--verify", source + "^{commit}"], cwd=ROOT, text=True).strip()
    output.parent.mkdir(parents=True, exist_ok=True)
    # A fresh source root can resolve the project's installed JS dependencies without loading its .env.
    with tempfile.TemporaryDirectory(prefix=".demo-build-", dir=ROOT) as work, \
            tempfile.TemporaryDirectory(prefix="candidate-", dir=output.parent) as publish:
        candidate = Path(publish) / output.name
        with ZipFile(candidate, "w", compression=ZIP_DEFLATED) as bundle:
            names = set()

            def add(name, body):
                safe_path(name)
                if name.casefold() in names:
                    raise ValueError(f"Duplicate archive member: {name}")
                names.add(name.casefold())
                info = ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
                bundle.writestr(info, body, compress_type=ZIP_DEFLATED)

            for name, body in app_files(revision, Path(work)):
                add(name, body)
            for name, body in bundled_runtime(cache):
                add(name, body)
            for name in ENTRY_FILES:
                body = (HERE / name).read_bytes()
                if name.endswith(".cmd"):
                    body = body.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                add(name, body)
            add("release-manifest.json", json.dumps({
                "format": "studyflow-windows-demo", "version": VERSION, "commit": revision, "mode": "demo"
            }, indent=2).encode())
        with ZipFile(candidate) as finished:
            if broken := finished.testzip():
                raise ValueError(f"Damaged archive entry: {broken}")
        # On Windows renaming fails if another build has already published this filename.
        if os.name == "nt":
            candidate.rename(output)
        else:
            os.link(candidate, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="HEAD")
    parser.add_argument("--cache", type=Path, default=ROOT / ".runtime/windows-demo-downloads")
    parser.add_argument("--output", type=Path, default=ROOT / f".runtime/releases/StudyFlow-v{VERSION}-Windows-x64.zip")
    args = parser.parse_args()
    build(args.source, args.cache, args.output)
    print(args.output)
