"""Small updates of the exe.

The program folder has the runtime (tidyppt-station.exe and _internal: Python and the
libraries) and, apart from it, the program itself in app\\<version>. An update is a zip of
one such folder, well under 1 MB. It is put next to the version in use, checked file by
file, started once to see whether it works, and only then becomes the current one. The
version before it stays, and the exe goes back to it when the current one cannot be loaded.

Nothing is asked from the internet unless the user clicks 检查更新.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from ._version import __version__

RELEASES = "https://github.com/tony2015116/tidyppt-station/releases"
LATEST = RELEASES + "/latest"
ASSET = "tidyppt-station-update.zip"
DOWNLOAD = RELEASES + "/download/v{version}/" + ASSET
MAX_BYTES = 50_000_000
CHECK_SECONDS = 180


class UpdateError(Exception):
    """Shown to the user as it is. The program was not changed."""


class NeedsFullProgram(UpdateError):
    pass


@dataclass
class Release:
    version: str
    url: str = ""        # of the small update; "" when the release has none
    size: int = 0        # 0: not known


def numbers(version: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+){1,3}", version):
        raise UpdateError(f"不认识的版本号：{version}")
    return tuple(int(n) for n in version.split("."))


def app_root() -> Path | None:
    """The app folder of the exe; None when run as a Python package."""
    if not getattr(sys, "frozen", False):
        return None
    root = Path(sys.executable).parent / "app"
    return root if root.is_dir() else None


def runtime() -> str:
    return (Path(sys._MEIPASS) / "runtime.txt").read_text(encoding="utf-8").strip()


# --------------------------------------------------------------------------- GitHub


def _open(url: str, timeout: int):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "tidyppt-station"}),
                                  timeout=timeout)


def _reason(error: Exception) -> str:
    """Why GitHub could not be used, and what to do."""
    if isinstance(error, urllib.error.HTTPError) and error.code in (403, 429):
        why = f"GitHub 暂时不接受这个网络的访问（代码 {error.code}），通常是同一网络或代理访问得太多，过一会儿再试"
    elif isinstance(error, urllib.error.HTTPError):
        why = f"GitHub 没有正常回答（代码 {error.code}），请稍后再试"
    else:
        why = f"连不上 GitHub（{getattr(error, 'reason', None) or error}），请检查网络后再试"
    return f"{why}。也可以点“打开发布页”，用浏览器下载 {ASSET}，再点“从文件更新”。"


def latest() -> Release:
    """The newest release on GitHub.

    From the ordinary web addresses, not GitHub's API: the API allows 60 requests an hour for
    everybody behind one address together. releases/latest leads to releases/tag/v<version>."""
    try:
        with _open(LATEST, 20) as answer:
            found = re.search(r"/releases/tag/v?([^/?#]+)$", answer.geturl())
        if not found:
            raise UpdateError("在 GitHub 上没有找到发布的版本，请稍后再试，或点“打开发布页”查看。")
        release = Release(found[1])
        if not is_newer(release):
            return release
        url = DOWNLOAD.format(version=release.version)
        try:
            with _open(url, 20) as answer:      # only the size is read here
                release.url, release.size = url, int(answer.headers.get("Content-Length") or 0)
        except urllib.error.HTTPError as error:
            if error.code != 404:               # 404: the release has no small update
                raise
        return release
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise UpdateError(_reason(error)) from None


def is_newer(release: Release) -> bool:
    return numbers(release.version) > numbers(__version__)


def download(release: Release, folder: Path) -> Path:
    target = folder / ASSET
    total = 0
    try:
        with _open(release.url, 30) as answer, open(target, "wb") as handle:
            while chunk := answer.read(1 << 16):
                total += len(chunk)
                if total > MAX_BYTES:
                    raise UpdateError("更新包太大，没有更新。")
                handle.write(chunk)
    except (OSError, http.client.HTTPException) as error:
        raise UpdateError(f"更新包没有下载完。{_reason(error)}") from None
    if release.size and total != release.size:   # every file in it is checked when it is installed
        raise UpdateError("下载的更新包不完整，请再试一次。")
    return target


# --------------------------------------------------------------------------- installing


def _manifest(archive: zipfile.ZipFile) -> dict:
    try:
        manifest = json.loads(archive.read("manifest.json"))
        if manifest["name"] != "tidyppt-station" or not isinstance(manifest["files"], dict):
            raise KeyError
        numbers(manifest["version"])
        manifest["runtime"]
    except (KeyError, ValueError, TypeError):
        raise UpdateError(f"这不是 tidyppt-station 的更新包（{ASSET}）。") from None
    return manifest


def _unpack(archive: zipfile.ZipFile, manifest: dict, folder: Path) -> None:
    """Exactly the files of the manifest, each with its SHA-256."""
    names = [info.filename for info in archive.infolist() if not info.is_dir()]
    if sorted(names) != sorted(["manifest.json", *manifest["files"]]):
        raise UpdateError("更新包里的文件和清单不一致，没有更新。")
    if sum(info.file_size for info in archive.infolist()) > MAX_BYTES:
        raise UpdateError("更新包太大，没有更新。")
    for name in names:
        parts = name.split("/")
        if "\\" in name or ":" in name or any(part in ("", ".", "..") for part in parts):
            raise UpdateError("更新包里有不正常的文件名，没有更新。")
        data = archive.read(name)
        if name != "manifest.json" and hashlib.sha256(data).hexdigest() != manifest["files"][name]:
            raise UpdateError(f"更新包里的 {name} 已损坏，没有更新。")
        target = folder.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _starts(folder: Path) -> str:
    """Start the exe once with the new version; returns what went wrong, or ""."""
    with tempfile.TemporaryDirectory() as out:
        try:
            result = subprocess.run([sys.executable, "check", "--out", out], timeout=CHECK_SECONDS,
                                    env={**os.environ, "TIDYPPT_STATION_APP": str(folder)})
        except (OSError, subprocess.TimeoutExpired) as error:
            return str(error)
        if result.returncode == 0:
            return ""
        try:
            lines = Path(out, "tidyppt-station-selftest.txt").read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        return next((line for line in lines if "ERROR" in line or "FAILED" in line), f"代码 {result.returncode}")


def install(package: Path, root: Path, this_runtime: str, starts=_starts) -> str:
    """Install an update zip and make it the current version. Returns the version.

    Whatever goes wrong, the version in use stays as it is (UpdateError)."""
    try:
        archive = zipfile.ZipFile(package)
    except (OSError, zipfile.BadZipFile):
        raise UpdateError("更新包打不开，可能没有下载完整。") from None
    with archive:
        manifest = _manifest(archive)
        version = manifest["version"]
        if numbers(version) <= numbers(__version__):
            raise UpdateError(f"更新包是 {version}，现在用的是 {__version__}，不用更新。")
        if current_version(root) == version:
            raise UpdateError(f"已经更新到 {version}，重新打开程序就会使用它。")
        if manifest["runtime"] != this_runtime:
            raise NeedsFullProgram(f"{version} 换了运行环境，小更新包不能用，需要下载一次完整的程序。")
        new = root / f".new-{version}"
        try:
            shutil.rmtree(new, ignore_errors=True)
            new.mkdir()
            _unpack(archive, manifest, new)
            if problem := starts(new):
                raise UpdateError(f"新版本 {version} 在这台电脑上没能启动，继续用 {__version__}。（{problem}）")
            target = root / version
            if target.exists():  # left by an earlier try; it is not the one in use
                shutil.rmtree(target)
            os.replace(new, target)
            _write_current(root, version)
        except (OSError, zipfile.BadZipFile) as error:
            raise UpdateError(f"没有更新：{error}。请确认程序所在的文件夹可以写入。") from None
        finally:
            shutil.rmtree(new, ignore_errors=True)
    _remove_old(root, keep={version, __version__})
    return version


def current_version(root: Path) -> str:
    try:
        return (root / "current.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _write_current(root: Path, version: str) -> None:
    temporary = root / "current.tmp"
    temporary.write_text(version, encoding="utf-8")
    os.replace(temporary, root / "current.txt")


def _remove_old(root: Path, keep: set[str]) -> None:
    for folder in root.iterdir():
        if folder.is_dir() and folder.name not in keep and re.fullmatch(r"\d+(\.\d+)+", folder.name):
            shutil.rmtree(folder, ignore_errors=True)
