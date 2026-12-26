"""Tries the small update with a copy of the finished program (used by build-exe.yml).

    python packaging/try_update.py COPY_OF_PROGRAM tidyppt-station-update.zip
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

VERSION = "tidyppt_station/_version.py"


def variant(package: Path, version: str, changes: dict) -> Path:
    """The same update under another version number, with some files replaced."""
    changes = {VERSION: f'__version__ = "{version}"\n'.encode(), **changes}
    compiled = tuple(f"{name.rpartition('/')[0]}/__pycache__/{Path(name).stem}." for name in changes)
    with zipfile.ZipFile(package) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        files = {name: archive.read(name) for name in manifest["files"] if not name.startswith(compiled)}
    files.update(changes)
    manifest.update(version=version, files={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    target = package.with_name(f"update-{version}.zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, data in files.items():
            archive.writestr(name, data)
    return target


def main(program: Path, package: Path) -> None:
    exe = next(path for path in program.iterdir() if path.stem == "tidyppt-station" and path.is_file())
    current = program / "app" / "current.txt"
    first = current.read_text(encoding="utf-8")
    env = {**os.environ, "APPDATA": tempfile.mkdtemp()}
    log = Path(env["APPDATA"]) / "tidyppt-station" / "logs" / "update.log"

    def run(*args) -> int:
        return subprocess.run([str(exe), *map(str, args)], env=env, timeout=300).returncode

    try:
        broken = variant(package, "98.0.0", {"tidyppt_station/gui.py": b"import nothing_like_this\n"})
        begin = time.monotonic()
        assert run("update", broken) == 1, "a broken version was installed"
        assert time.monotonic() - begin < 90, "a broken version waited for somebody to close its error box"
        assert current.read_text(encoding="utf-8") == first
        assert run("update", variant(package, "99.0.0", {})) == 0, "the update was not installed"
        assert current.read_text(encoding="utf-8") == "99.0.0"
        assert run("check", "--out", log.parent) == 0
        report = (log.parent / "tidyppt-station-selftest.txt").read_text(encoding="utf-8")
        assert "tidyppt-station 99.0.0" in report, report
        # the version in use is damaged: the exe goes back to the one before it
        for name in (program / "app" / "99.0.0").glob("tidyppt_station/**/cli.*"):
            name.unlink()
        assert run("check", "--out", log.parent) == 0
        report = (log.parent / "tidyppt-station-selftest.txt").read_text(encoding="utf-8")
        assert f"tidyppt-station {first}" in report, report
    finally:
        if log.exists():
            print(log.read_text(encoding="utf-8").encode("ascii", "backslashreplace").decode())
    print("update tried: ok")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
