"""Small updates: what is installed, what is refused, and that the version in use stays."""

import hashlib
import json
import zipfile

import pytest

from conftest import has_display
from tidyppt_station import __version__, update


def package(path, version="99.1.0", runtime="r1", files=None, spoil=None, extra=None):
    files = files or {"tidyppt_station/__init__.py": b"x = 1\n", "tidypptsdm/data/a.csv": b"1,2\n"}
    manifest = {"name": "tidyppt-station", "version": version, "runtime": runtime,
                "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", json.dumps(manifest))
        for name, data in {**files, **(extra or {})}.items():
            archive.writestr(name, b"changed" if name == spoil else data)
    return path


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "app"
    for version in ("0.0.1", "0.0.2", __version__):
        (root / version).mkdir(parents=True)
    (root / "current.txt").write_text(__version__, encoding="utf-8")
    return root


def names(root):
    return sorted(path.name for path in root.iterdir())


def test_install(root, tmp_path):
    started = []
    version = update.install(package(tmp_path / "u.zip"), root, "r1", starts=lambda folder: started.append(folder) or "")
    assert version == "99.1.0" == update.current_version(root)
    assert (root / "99.1.0/tidypptsdm/data/a.csv").read_bytes() == b"1,2\n"
    assert started and names(root) == sorted([__version__, "99.1.0", "current.txt"])  # one version to go back to
    with pytest.raises(update.UpdateError, match="重新打开"):
        update.install(tmp_path / "u.zip", root, "r1", starts=lambda folder: "")


@pytest.mark.parametrize("options, message", [
    ({"runtime": "r2"}, "完整的程序"), ({"version": "0.0.3"}, "不用更新"), ({"version": __version__}, "不用更新"),
    ({"spoil": "tidypptsdm/data/a.csv"}, "已损坏"), ({"extra": {"other.py": b""}}, "清单不一致"),
    ({"files": {"../../evil.py": b""}}, "不正常的文件名"), ({"files": {"C:/evil.py": b""}}, "不正常的文件名"),
    ({"version": "../9"}, "版本号"),
])
def test_refused(root, tmp_path, options, message):
    before = names(root)
    with pytest.raises(update.UpdateError, match=message):
        update.install(package(tmp_path / "u.zip", **options), root, "r1", starts=lambda folder: "")
    assert names(root) == before and update.current_version(root) == __version__


def test_not_a_package(root, tmp_path):
    (tmp_path / "half.zip").write_bytes(package(tmp_path / "u.zip").read_bytes()[:200])
    with zipfile.ZipFile(tmp_path / "other.zip", "w") as archive:
        archive.writestr("a.txt", "a")
    for name in ("half.zip", "other.zip"):
        with pytest.raises(update.UpdateError):
            update.install(tmp_path / name, root, "r1", starts=lambda folder: "")


def test_a_version_that_does_not_start_is_not_used(root, tmp_path):
    before = names(root)
    with pytest.raises(update.UpdateError, match="没能启动.*ERROR x"):
        update.install(package(tmp_path / "u.zip"), root, "r1", starts=lambda folder: "ERROR x")
    assert names(root) == before and update.current_version(root) == __version__


def test_latest_and_download(tmp_path, monkeypatch):
    data = package(tmp_path / "u.zip").read_bytes()
    (tmp_path / "answer.json").write_text(json.dumps({"tag_name": "v99.1.0", "assets": [{
        "name": update.ASSET, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
        "browser_download_url": (tmp_path / "u.zip").as_uri()}]}), encoding="utf-8")
    monkeypatch.setattr(update, "LATEST", (tmp_path / "answer.json").as_uri())
    release = update.latest()
    assert release.version == "99.1.0" and update.is_newer(release)
    (tmp_path / "to").mkdir()
    assert update.download(release, tmp_path / "to").read_bytes() == data
    release.sha256 = "0" * 64
    with pytest.raises(update.UpdateError, match="不完整"):
        update.download(release, tmp_path / "to")
    monkeypatch.setattr(update, "LATEST", (tmp_path / "missing.json").as_uri())
    with pytest.raises(update.UpdateError, match="从文件更新"):
        update.latest()


@pytest.mark.skipif(not has_display(), reason="no display")
def test_check_command_and_dialog(appdata, tmp_path, monkeypatch, root):
    from tidyppt_station import cli, gui

    assert cli.main(["check", "--out", str(tmp_path / "out")]) == 0
    monkeypatch.setattr(update, "app_root", lambda: root)
    monkeypatch.setattr(update, "latest", lambda: update.Release("99.1.0", "file:///x", "", 700_000))
    seen = []

    def ready(app):
        dialog = gui.UpdateDialog(app)
        app.root.after(500, lambda: seen.append((dialog.text.get(), str(dialog.main.cget("state")))))

    gui.run_gui(autoclose_ms=900, on_ready=ready)
    assert "99.1.0" in seen[0][0] and "0.7 MB" in seen[0][0] and seen[0][1] == "normal"
