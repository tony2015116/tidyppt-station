"""定时删除系统关注: closing the tasks, also those this program has no record of.

Every site has its own task. A task can be in Windows and not in config.json: it could not be
deleted at the time, its site is gone, or it was made in tidypptsdd.exe (Task Scheduler folder
\\tidypptsdd). Such a task goes on deleting alerts, so 所有定时任务… asks Windows and lists it too.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading

from tidypptsdd import gui as sdd_gui
from tidypptsdd import schedule

from . import theme, zone

PREFIX = sdd_gui.ALERT_TASK_PREFIX
OLD_FOLDER = "tidypptsdd"      # the tasks of tidypptsdd.exe


def _minutes(interval: str) -> str:
    """The minutes of an ISO 8601 interval: PT3M -> 3, PT1H30M -> 90."""
    found = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", interval or "")
    if not found:
        return ""
    days, hours, minutes = (int(n or 0) for n in found.groups())
    return str(days * 1440 + hours * 60 + minutes)


def parse(text: str) -> list[dict]:
    """The 系统关注 tasks in the JSON that _SCRIPT prints."""
    rows = json.loads(text) if text.strip() else []
    tasks = []
    for row in rows if isinstance(rows, list) else [rows]:
        if not str(row.get("name", "")).startswith(PREFIX):
            continue
        browser = re.search(r"--browser (\w+)", row.get("arguments") or "")
        tasks.append({"name": row["name"], "folder": row["folder"].strip("\\"), "profile": row["name"][len(PREFIX):],
                      "minutes": _minutes(row.get("interval") or ""), "browser": browser[1] if browser else "edge",
                      "paused": row.get("state") == "Disabled", "next": zone.shown(row.get("next") or ""),
                      "last": zone.shown(row.get("last") or "")})
    return tasks


_SCRIPT = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $ErrorActionPreference = 'Stop'; "
    "$all = @(Get-ScheduledTask -ErrorAction SilentlyContinue); if (-not $all) { exit 1 }; "     # Windows always has some
    "$t = @($all | Where-Object { @(%s) -contains $_.TaskPath }); "
    "ConvertTo-Json -Compress -InputObject @($t | ForEach-Object { "
    "$i = $_ | Get-ScheduledTaskInfo -ErrorAction SilentlyContinue; "
    "[pscustomobject]@{ name = $_.TaskName; folder = $_.TaskPath; state = [string]$_.State; "
    "interval = [string](@($_.Triggers)[0].Repetition.Interval); arguments = [string](@($_.Actions)[0].Arguments); "
    "next = $(if ($i.NextRunTime) { $i.NextRunTime.ToString('yyyy-MM-dd HH:mm') } else { '' }); "
    "last = $(if ($i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { $i.LastRunTime.ToString('yyyy-MM-dd HH:mm') } else { '' }) } })"
)


def in_windows() -> list[dict] | None:
    """The 系统关注 tasks that Windows has, of this program and of tidypptsdd.exe; None: it did not say."""
    if os.name != "nt":
        return []
    folders = ", ".join(f"'\\{f}\\'" for f in dict.fromkeys((schedule.TASK_FOLDER, OLD_FOLDER)))
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT % folders],
                             capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return parse(out.stdout.decode("utf-8", errors="replace")) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def remove(name: str, folder: str | None = None) -> bool:
    """Delete a task from Windows. False: there was none. RuntimeError: it is still there."""
    if os.name != "nt":
        return False
    path = f"\\{folder or schedule.TASK_FOLDER}\\{name}"
    result = schedule._schtasks(["/Delete", "/F", "/TN", path])
    if result.returncode == 0:
        return True
    problem = (result.stderr or result.stdout).strip()
    denied = re.search("拒绝访问|access is denied", problem, re.I)
    if denied or schedule._schtasks(["/Query", "/TN", path]).returncode == 0:
        raise RuntimeError(f"“{name}”没有关掉，它还在运行：{problem}"
                           + ("\n请右键本程序选“以管理员身份运行”，再删除一次。" if denied else ""))
    return False


class TaskDialog(sdd_gui.AlertTaskDialog):
    """所有定时任务…, with the tasks that only Windows knows, and several deleted at once."""

    HINT = "按住 Ctrl 或 Shift 可以选几个一起删除。"

    def __init__(self, panel):
        self.strays: dict[str, dict] = {}       # row -> a task that is not in config.json
        self.buttons: dict = {}
        super().__init__(panel)
        ttk = self.app.ttk
        self.tree.configure(selectmode="extended", height=6)
        edit = self.run_button.master
        self.buttons = {b.cget("text"): b for b in edit.winfo_children() if b.winfo_class() == "TButton"}
        self.all_button = ttk.Button(edit, text="全部删除", command=self.delete_all)
        self.all_button.pack(side="left", padx=(8, 0))
        self.hint = ttk.Label(self.runs.master.master, text=self.HINT, style="Muted.TLabel")
        self.hint.grid(row=5, column=0, sticky="w", pady=(8, 0))
        self.win.geometry("1040x640")
        self.win.minsize(980, 540)
        theme.align_headings(self.tree, self.runs)
        self.show()

    def reload(self, status=None):
        """The tasks of config.json at once, then what Windows says."""
        if status is not None:
            return self.fill(status)
        self.fill(None)
        self.status_request += 1
        request, answer = self.status_request, []
        thread = threading.Thread(target=lambda: answer.append(in_windows()), daemon=True)
        thread.start()

        def wait():
            if request != self.status_request or not self.win.winfo_exists():
                return
            if thread.is_alive():
                self.win.after(100, wait)
            elif answer and answer[0] is not None:
                self.fill_tasks(answer[0])
            else:
                self.hint.configure(text="没有读到 Windows 计划任务，这里只列出本程序记录的任务。点“刷新”再试一次。")

        self.win.after(50, wait)

    def fill_tasks(self, tasks: list[dict]):
        own = {t["name"]: t for t in tasks if t["folder"].casefold() == schedule.TASK_FOLDER.casefold()}
        known = {s["name"] for s in self.config.alert_schedules}
        self.strays = {f"{i}/{t['folder']}/{t['name']}": t for i, t in enumerate(tasks)
                       if t["name"] not in known or t not in own.values()}
        self.fill(own)
        self.hint.configure(text=self.HINT + ("　灰色“记录外”的任务不在本程序的记录里，但仍会在后台删除警报，可以在这里删除。"
                                              if self.strays else ""))

    def fill(self, status):
        keep = self.tree.selection()
        super().fill(status)
        for row, t in self.strays.items():
            source = "记录外：旧程序 tidypptsdd 开的" if t["folder"].casefold() == OLD_FOLDER != schedule.TASK_FOLDER \
                else "记录外：以前留下的"
            self.tree.insert("", "end", iid=row, tags=("paused",), values=(
                t["profile"], f"每 {t['minutes']} 分钟" if t["minutes"] else "", "Chrome" if t["browser"] == "chrome" else "Edge",
                "已暂停" if t["paused"] else t["next"], t["last"], source))
        rows = self.tree.get_children()
        chosen = [row for row in keep if row in rows] or list(rows[:1])
        if chosen:
            self.tree.selection_set(chosen)
        self.show()

    def selected(self):
        chosen = self.tree.selection()
        return self.strays.get(chosen[0]) if chosen and chosen[0] in self.strays else super().selected()

    def show(self):
        super().show()
        chosen = self.tree.selection()
        one = len(chosen) == 1 and chosen[0] not in self.strays      # the rest needs one task of our own
        for text, button in self.buttons.items():
            if text == "删除":
                button.configure(state="normal" if chosen else "disabled")
            elif not one:
                button.configure(state="disabled")
            elif button is not self.run_button and button is not self.pause_button:
                button.configure(state="normal")
        if self.buttons:
            self.all_button.configure(state="normal" if self.tree.get_children() else "disabled")

    def delete(self):
        self.delete_rows(self.tree.selection())

    def delete_all(self):
        self.delete_rows(self.tree.get_children())

    def delete_rows(self, rows):
        from tkinter import messagebox

        if not rows:
            return
        sites = "、".join(str(self.tree.set(row, "站点")) for row in rows)
        if not messagebox.askyesno("删除定时任务", f"删除这 {len(rows)} 个定时删除任务？\n\n{sites}", parent=self.win):
            return
        problems = []
        for row in rows:
            stray = self.strays.get(row)
            try:
                remove(stray["name"] if stray else row, stray["folder"] if stray else None)
            except (RuntimeError, OSError) as error:      # still there: keep it in the list
                problems.append(str(error))
                continue
            if stray:
                del self.strays[row]
            else:
                self.config.remove_alert_schedule(row)
        self.config.save()
        self.reload()
        self.panel.refresh()
        if problems:
            messagebox.showwarning("有任务没有删除", "\n\n".join(problems), parent=self.win)
