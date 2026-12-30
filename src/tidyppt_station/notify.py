"""A message of Windows at the lower right, from a task that runs without a window. It stays in
the notification centre until it is read. A click opens `link` (a file of this computer)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

APP_ID = "tidyppt-station"
_SCRIPT = (     # the text comes in a variable of the environment, so that nothing in it is read as a command
    "$ErrorActionPreference = 'Stop'; "
    "[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]; "
    "[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]; "
    "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:TIDYPPT_TOAST); "
    "$t = New-Object Windows.UI.Notifications.ToastNotification $x; "
    f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}').Show($t); "
    "Start-Sleep -Milliseconds 500"
)


def toast_xml(title: str, lines: list[str], link: str = "") -> str:
    """Windows shows a title and at most two more texts."""
    open_it = f" activationType=\"protocol\" launch={quoteattr(link)}" if link else ""
    texts = "".join(f"<text>{escape(t)}</text>" for t in [title, *lines][:3])
    return f'<toast{open_it}><visual><binding template="ToastGeneric">{texts}</binding></visual></toast>'


def _register() -> None:
    """The name and picture that Windows shows with the message (of this user only)."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "tidyppt-station")
        winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(Path(__file__).parent / "icon.png"))


def show(title: str, lines: list[str], link: str = "") -> str:
    """"" when Windows took the message, else why not. Never an error: a task goes on without it."""
    if os.name != "nt":
        return "只有 Windows 能显示通知。"
    try:
        _register()
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
                              env={**os.environ, "TIDYPPT_TOAST": toast_xml(title, lines, link)},
                              capture_output=True, timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as error:
        return str(error)
    problem = done.stderr.decode("mbcs", errors="replace").strip()
    return problem.splitlines()[0] if done.returncode and problem else f"错误 {done.returncode}" if done.returncode else ""


# ---------------------------------------------------------------- what is worth a message

def missing_files(ended: dict) -> list[tuple[str, str]]:
    """(station, why) of what a download did not get, from its record (runlog.Download.end)."""
    out = {}
    for key, (state, reason) in (ended.get("files") or {}).items():
        if state == "fail":
            out.setdefault(key.split("|")[1], reason)
    return list(out.items())


def _names(names: list[str], limit: int = 5) -> str:
    return "、".join(names[:limit]) + (f" 等 {len(names)} 台" if len(names) > limit else "")


def download_failed(task: str, ended: dict, tried: int) -> tuple[str, list[str]]:
    missing = missing_files(ended)
    what = f"测定站 {_names([station for station, _ in missing])} 没有下载到。" if missing else "这次没有下载到数据。"
    reason = next((why for _, why in missing if why), "")
    return (f"定时下载没有成功：{task}",
            [(f"重试 {tried} 次后，" if tried else "") + what + (f"原因：{reason}" if reason else ""),
             "打开程序，在“运行统计”里选中后点“补下选中的”。"])


def monitor_alerts(farm: str, summary: dict) -> tuple[str, list[str]] | None:
    """For the alerts of level 严重; None when there are none."""
    bad = [row for row in summary["rows"] if row[0] == "严重"]
    if not bad:
        return None
    who = [f"测定站 {station}" + (f" 猪 {pig}" if pig else "") + f"：{what}" for _, _, station, pig, what, _ in bad]
    return (f"场“{farm}”有 {len(bad)} 条严重警报",
            ["\n".join(who[:3]) + (f"\n还有 {len(who) - 3} 条" if len(who) > 3 else ""), "点这里打开监控报告。"])
