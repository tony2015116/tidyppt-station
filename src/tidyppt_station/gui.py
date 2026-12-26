"""The window: three tabs on the window of tidypptsdd, in the same plain look.

1. 系统关注   tidypptsdd's AlertPanel, for the site chosen on 数据下载
2. 数据下载   tidypptsdd's download page, with 所属场, one 数据文件夹 and 下载完自动监控
3. 数据监控   tidypptsdm's desktop app, for one farm; the folders follow 数据下载

When a download in the window is done, the monitor of the site's farm runs and its tab
opens; the daily scheduled downloads do the same (see cli.run).
"""

from __future__ import annotations

import queue
import tempfile
import threading
from pathlib import Path

from tidypptsdd import gui as sdd_gui
from tidypptsdd.config import Config
from tidypptsdm import gui as sdm_gui

from ._version import __version__
from . import settings, update

TITLE = "测定站一站式软件"
ALERTS, DOWNLOAD, MONITOR = 0, 1, 2


class MonitorPanel(sdm_gui.App):
    """tidypptsdm's window inside the 数据监控 tab, for the farm chosen at the top.

    Its 导出文件夹 / 结果文件夹 are no longer picked: they are the farm's 原始数据 and
    监控结果 in the data folder of 数据下载. The monitor reads the NonEmptyCSVs of
    every site of the farm."""

    def __init__(self, holder, station: "StationApp"):
        # tidypptsdm's App calls root.title() and root.minsize(), which a frame does not have
        holder.title = lambda *a, **k: None
        holder.minsize = lambda *a, **k: None
        self.station = station
        style = station.ttk.Style()
        theme = style.theme_use()
        super().__init__(holder)
        style.theme_use(theme)          # keep the look of the other two tabs
        self._rebuild(holder.winfo_children()[0])

    def _rebuild(self, main):
        tk, ttk, st = self.tk, self.ttk, self.station
        boxes = [w for w in main.winfo_children() if w.winfo_class() == "TLabelframe"]
        data_box = next(w for w in boxes if str(w.cget("text")) == "数据")
        for child in data_box.winfo_children():
            child.destroy()
        data_box.configure(text="数据（跟随“数据下载”页签的数据文件夹，每个场一个文件夹）")
        pad = dict(padx=6, pady=4)
        self.farm = tk.StringVar(value=st.station["monitor_farm"])
        ttk.Label(data_box, text="场").grid(row=0, column=0, sticky="w", **pad)
        top = ttk.Frame(data_box)
        top.grid(row=0, column=1, columnspan=2, sticky="ew")
        self.farm_box = ttk.Combobox(top, textvariable=self.farm, state="readonly", width=14)
        self.farm_box.pack(side="left", padx=6)
        self.farm_box.bind("<<ComboboxSelected>>", lambda e: self.show_farm())
        # 下载完自动监控 is set on 数据下载 only; here it is shown, with what the farm waits for
        self.auto_text = tk.StringVar()
        ttk.Label(top, textvariable=self.auto_text, style="Muted.TLabel").pack(side="left", padx=(16, 0))
        st.auto_monitor.trace_add("write", lambda *_: self.show_farm())
        self.sites_text = tk.StringVar()
        ttk.Label(data_box, textvariable=self.sites_text, style="Muted.TLabel").grid(
            row=3, column=0, columnspan=3, sticky="w", **pad)
        for row, (label, var) in enumerate((("原始数据", self.v_data), ("监控结果", self.v_out)), 1):
            ttk.Label(data_box, text=label).grid(row=row, column=0, sticky="w", **pad)
            ttk.Entry(data_box, textvariable=var, state="readonly").grid(row=row, column=1, sticky="ew", **pad)
            ttk.Button(data_box, text="打开", command=lambda v=var: self.open_dir(v.get())).grid(
                row=row, column=2, **pad)
        data_box.columnconfigure(1, weight=1)

        # The daily scheduled download runs the monitor; tidypptsdm's own task is not needed.
        sched = next((w for w in boxes if str(w.cget("text")) == "每天定时运行"), None)
        if sched is not None:
            box = ttk.LabelFrame(main, text="每天定时运行", padding=8)
            box.pack(fill="x", pady=(10, 0), before=sched)
            sched.destroy()
            ttk.Label(box, text="在“数据下载”页签添加每天定时下载，并勾选“全场下载完自动监控”：同一个场的"
                                "所有定时下载当天都完成后，按这里的设置监控一次这个场。",
                      style="Muted.TLabel", wraplength=760, justify="left").pack(side="left", anchor="w")
        # 用示例数据试一下 would point the folders elsewhere
        for frame in main.winfo_children():
            for button in frame.winfo_children():
                if button.winfo_class() == "TButton" and str(button.cget("text")) == "用示例数据试一下":
                    button.destroy()
        self.status.set("选择场，然后点“运行监控”；下载完成后也会自动运行。")

    # ------------------------------------------------------------------ farm
    def show_farm(self, farm: str | None = None):
        st = self.station
        names = st.farm_names()
        self.farm_box.configure(values=names)
        farm = farm or self.farm.get() or (names[0] if names else "")
        self.farm.set(farm)
        st.station["monitor_farm"] = farm
        root = st.data_root()
        if not farm or not root:
            self.v_data.set("")
            self.v_out.set("")
            self.sites_text.set("先在“数据下载”页签保存站点并选数据文件夹")
            return
        sites = settings.sites_of(farm, st.profile_names(), st.station) or [farm]
        self.v_data.set(str(Path(root) / farm / settings.RAW))
        self.v_out.set(str(settings.results_folder(root, farm)))
        self.auto_text.set("全场下载完自动监控：" + ("已开启" if st.auto_monitor.get() else "未开启")
                           + "（在“数据下载”页签设置）")
        paused = settings.paused_sites(st.config.schedules)
        self.sites_text.set("同一个场的站点一起监控，今天的下载：" + "　".join(
            f"{site} " + ("✓ 已下载" if settings.downloaded_today("site", site) else
                          "○ 定时已暂停" if site in paused else "○ 还没下载") for site in sites))

    @staticmethod
    def open_dir(path: str):
        if path and Path(path).is_dir():
            sdd_gui.open_path(Path(path))

    def _settings(self) -> dict:
        from tidypptsdm._messages import Abort

        self.show_farm()
        if not self.farm.get():
            raise Abort("还没有站点。请先在“数据下载”页签保存站点并选数据文件夹。")
        if not Path(self.v_data.get()).is_dir():
            raise Abort(f"场“{self.farm.get()}”还没有下载过数据：{self.v_data.get()} 不存在。")
        settings.save(self.station.station)
        return super()._settings()

    def _work(self, s: dict) -> None:
        st = self.station
        files, clashes = settings.farm_files(st.data_root(), self.farm.get(), st.profile_names(), st.station)
        if clashes:
            self.q.put(("line", "⚠ 这些测定站在同一个场的多个站点都有数据，没有放进监控："
                        + settings.clash_text(clashes), "warn"))
        if not files:
            self.q.put(("line", f"场“{self.farm.get()}”的原始数据里还没有数据文件（NonEmptyCSVs）。", "bad"))
            self.q.put(("done", False, None, None, 0, 0))
            return
        super()._work({**s, "data": files})


class StationApp(sdd_gui.App):
    def __init__(self, root, config: Config):
        self.station = settings.load()
        super().__init__(root, config)
        self.alerts.auto_refresh = self._alerts_auto_refresh
        self._add_monitor()
        self.tabs.insert(0, self.alerts_tab)     # 系统关注 first, opened at the start
        self.tabs.select(ALERTS)
        self.on_tab()
        if update.app_root():            # the exe; a Python package is updated with pip
            self.ttk.Button(root, text="检查更新", command=lambda: UpdateDialog(self)).place(
                in_=self.tabs, relx=1.0, y=1, anchor="ne")

    # ------------------------------------------------------------------ layout
    def _build(self):
        super()._build()
        tk, ttk, v = self.tk, self.ttk, self.v
        form = self.profile_box.master.master
        # 所属场, on the right of the site's buttons (instead of the hint 如 一场、二场)
        for hint in form.grid_slaves(row=0, column=2):
            hint.destroy()
        self.farm = tk.StringVar()
        farm_box = ttk.Frame(form)
        farm_box.grid(row=0, column=2, sticky="w", padx=(8, 0))
        ttk.Label(farm_box, text="所属场").pack(side="left")
        ttk.Entry(farm_box, textvariable=self.farm, width=10).pack(side="left", padx=(4, 0))
        # 保存到 -> 数据文件夹, with where the chosen site's files go
        for label in form.grid_slaves(row=8, column=0):
            label.configure(text="数据文件夹")
        for row in range(form.grid_size()[1] - 1, 8, -1):   # one row further down, the last one first
            for widget in form.grid_slaves(row=row):
                widget.grid(row=row + 1)
        self.layout_text = tk.StringVar()
        ttk.Label(form, textvariable=self.layout_text, style="Hint.TLabel").grid(
            row=9, column=1, columnspan=2, sticky="w", pady=(0, 3))
        for name in ("profile", "download_path"):
            v[name].trace_add("write", lambda *_: self.update_layout())
        self.farm.trace_add("write", lambda *_: self.update_layout())
        # 按场定时: the daily task downloads this site only, or every site of its farm in turn
        sched = self.schedule_button.master
        self.schedule_scope = tk.StringVar(value="site")
        scope = ttk.Frame(sched)
        scope.pack(side="bottom", fill="x", pady=(8, 0), before=sched.winfo_children()[0])
        ttk.Label(scope, text="范围").pack(side="left")
        self.scope_site = ttk.Radiobutton(scope, value="site", variable=self.schedule_scope)
        self.scope_site.pack(side="left", padx=(6, 12))
        self.scope_farm = ttk.Radiobutton(scope, value="farm", variable=self.schedule_scope)
        self.scope_farm.pack(side="left")
        for name in ("profile", "locations"):
            v[name].trace_add("write", lambda *_: self.update_scope())
        self.farm.trace_add("write", lambda *_: self.update_scope())
        self.schedule_scope.trace_add("write", lambda *_: self.scope_name())
        # 下载完自动监控, on the right of 开始下载 / 停止 / 打开保存文件夹
        self.auto_monitor = tk.BooleanVar(value=bool(self.station["monitor_after_download"]))
        ttk.Checkbutton(self.start_button.master, text="全场下载完自动监控", variable=self.auto_monitor,
                        command=self.save_station).pack(side="right")

    def _add_monitor(self):
        self.monitor_tab = self.ttk.Frame(self.tabs)
        self.tabs.add(self.monitor_tab, text="  数据监控  ")
        self.monitor = MonitorPanel(self.monitor_tab, self)
        self.monitor.show_farm()

    def on_tab(self):
        """系统关注 shows the site chosen on 数据下载; 数据监控 that site's farm."""
        if not getattr(self, "alerts", None):
            return
        current = self.tabs.index("current")
        if current == ALERTS:
            self.alerts.show_site(self.v["profile"].get().strip())
        elif current == MONITOR and getattr(self, "monitor", None) and not self.monitor.busy:
            self.monitor.show_farm(self.site_farm())

    def _alerts_auto_refresh(self):
        """tidypptsdd refreshes 系统关注 each minute while it is the second tab; here it is the first."""
        alerts = self.alerts
        try:
            if self.tabs.index("current") == ALERTS and not alerts.busy:
                alerts.refresh()
        except Exception:  # noqa: BLE001 - the window is closing
            return
        alerts.win.after(60_000, alerts.auto_refresh)

    # ------------------------------------------------------------------ farms and folders
    def data_root(self) -> str:
        return self.v["download_path"].get().strip()

    def site_farm(self, site: str | None = None) -> str:
        site = (site if site is not None else self.v["profile"].get()).strip()
        if site == self.v["profile"].get().strip() and self.farm.get().strip():
            return self.farm.get().strip()
        return settings.farm_of(site, self.station) if site else ""

    def farm_names(self) -> list[str]:
        return settings.farms(self.profile_names(), self.station)

    def site_folder(self, site: str) -> str:
        root = self.data_root()
        return str(settings.raw_folder(root, site, self.station)) if root and site else root

    def update_layout(self):
        site, root = self.v["profile"].get().strip(), self.data_root()
        if not site or not root:
            self.layout_text.set("每个场一个文件夹：原始数据（下载的 CSV）和监控结果（报告）")
            return
        farm = self.farm.get().strip() or site
        s = {**self.station, "farms": {**self.station.get("farms", {}), site: farm}}
        raw = settings.raw_folder(root, site, s).relative_to(root)
        results = settings.results_folder(root, farm).relative_to(root)
        self.layout_text.set(f"“{site}”下载到 {raw}，监控结果在 {results}（都在数据文件夹里）")

    def update_scope(self):
        site = self.v["profile"].get().strip()
        farm = self.farm.get().strip() or site
        s = {**self.station, "farms": {**self.station.get("farms", {}), site: farm}}
        sites = settings.sites_of(farm, self.profile_names(), s) if farm else []
        if site and site not in sites:
            sites.append(site)
        self.scope_site.configure(text=f"当前站点“{site}”" if site else "当前站点")
        order = " → ".join(sites)
        self.scope_farm.configure(text=f"整个场“{farm}”（{order}，依次下载，全部下完后监控）" if farm
                                  else "整个场（依次下载场里的每个站点）")

    def scope_name(self):
        """The task's default name: 一场全场 for the whole farm, else the first station or group."""
        if self.schedule_scope.get() == "farm":
            self.v["schedule_name"].set(f"{self.site_farm()}全场")
        else:
            self.v["schedule_name"].set(self.v["locations"].get().strip().split(" ")[0])

    def make_schedule(self):
        if self.schedule_scope.get() != "farm":
            return super().make_schedule()
        from tkinter import messagebox

        from . import farmtask

        site = self.v["profile"].get().strip()
        if not site or self.config.profile(site) is None:
            messagebox.showwarning("没有设置定时", "请先保存站点。", parent=self.root)
            return
        if not self.save_profile(quiet=True):
            return
        self.remember_choices()
        self.config.save()
        farm = self.site_farm(site)
        name = self.v["schedule_name"].get().strip() or f"{farm}全场"
        return farmtask.AddFarmTask(self, farm, name, self.v["schedule_time"].get().strip())

    def manage_schedules(self):
        from . import farmtask

        return farmtask.schedule_dialog_class()(self)

    def save_station(self):
        self.station["monitor_after_download"] = bool(self.auto_monitor.get())
        settings.save(self.station)

    # ------------------------------------------------------------------ sites
    def load_profile(self, name: str):
        super().load_profile(name)
        if hasattr(self, "farm") and self.config.profile(name) is not None:
            self.farm.set(settings.farm_of(name, self.station))

    def new_profile(self):
        super().new_profile()
        self.farm.set("")

    def save_profile(self, quiet: bool = False) -> bool:
        from tkinter import messagebox

        site = self.v["profile"].get().strip()
        try:
            farm = settings.check_farm_name(self.farm.get()) or site
        except ValueError as error:
            messagebox.showwarning("没有保存", str(error), parent=self.root)
            return False
        if not super().save_profile(quiet):
            return False
        farms = self.station.setdefault("farms", {})
        if farm == site:
            farms.pop(site, None)
        else:
            farms[site] = farm
        self.save_station()
        self.farm.set(farm)
        if getattr(self, "monitor", None):
            self.monitor.show_farm()
        return True

    def delete_profile(self):
        site = self.v["profile"].get().strip()
        super().delete_profile()
        if self.config.profile(site) is None and site in self.station.get("farms", {}):
            self.station["farms"].pop(site)
            self.save_station()

    # ------------------------------------------------------------------ download -> monitor
    def checked_job(self, need_dates: bool = True):
        job, total = super().checked_job(need_dates)
        site = self.v["profile"].get().strip()
        if not site:
            raise ValueError("请先选择或保存站点：数据按站点所属的场存放。")
        job.download_path = self.site_folder(site)
        return job, total

    downloading_site = ""

    def start(self):
        self.downloading_site = self.v["profile"].get().strip()
        super().start()

    def start_monitor(self, site: str):
        farm = self.site_farm(site)
        self.append(f"→ 接着运行数据监控：场“{farm}”（结果见“数据监控”页签）…")
        self.tabs.select(MONITOR)
        self.monitor.show_farm(farm)
        self.monitor.v_end.set("")      # up to the last day that was downloaded
        self.monitor.run()

    def after_download(self, site: str) -> list[str] | None:
        """A download in the window is done. With 全场下载完自动监控 the farm is monitored
        once all its sites are downloaded today. Returns what the farm still waits for,
        [] when the monitor started, None when there is no monitor this time."""
        settings.mark_downloaded(site)
        farm = self.site_farm(site)
        if self.monitor.farm.get() == farm and not self.monitor.busy:
            self.monitor.show_farm(farm)
        if not self.auto_monitor.get():
            return None
        waiting = settings.still_waiting(farm, self.profile_names(), self.config.schedules, self.station)
        if waiting:
            self.append(settings.waiting_text(farm, waiting))
            return None
        if self.monitor.busy:
            self.append("数据监控正在运行，这次下载完不再另外监控。")
            return None
        self.start_monitor(site)
        return []

    def pump(self):
        from tkinter import messagebox

        while True:
            try:
                kind, payload = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.append(payload)
            elif kind == "done":
                self.start_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
                title, body, ok = payload
                downloaded = title != "下载未完成" and not self.stop_event.is_set()
                waiting = self.after_download(self.downloading_site) if downloaded else None
                if waiting is None:
                    (messagebox.showinfo if ok else messagebox.showwarning)(title, body, parent=self.root)
                elif not ok:
                    messagebox.showwarning(title, body, parent=self.root)
        self.root.after(150, self.pump)


class UpdateDialog:
    """检查更新: the newest version on GitHub, and a small update from there or from a file."""

    def __init__(self, app: StationApp):
        tk, ttk = app.tk, app.ttk
        self.app, self.release, self.answers = app, None, queue.Queue()
        self.window = win = tk.Toplevel(app.root)
        win.title("更新程序")
        win.transient(app.root)
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        self.text = tk.StringVar()
        ttk.Label(body, textvariable=self.text, wraplength=460, justify="left").pack(anchor="w", fill="x")
        ttk.Label(body, text="更新不会改动站点、密码、定时任务和已下载的数据。", style="Muted.TLabel").pack(
            anchor="w", pady=(8, 12))
        row = ttk.Frame(body)
        row.pack(fill="x")
        self.main = ttk.Button(row, text="更新", command=self.update, state="disabled")
        self.main.pack(side="left")
        self.file = ttk.Button(row, text="从文件更新…", command=self.from_file)
        self.file.pack(side="left", padx=8)
        ttk.Button(row, text="打开发布页", command=self.open_page).pack(side="left")
        ttk.Button(row, text="关闭", command=win.destroy).pack(side="right", padx=(24, 0))
        self.run("正在检查有没有新版本……", update.latest, self.found)

    def run(self, text: str, work, then) -> None:
        """work() in the background, then `then(result)` here."""
        self.text.set(text)
        self.main.configure(state="disabled")
        self.file.configure(state="disabled")

        def background():
            try:
                self.answers.put((then, work()))
            except update.UpdateError as error:
                self.answers.put((self.failed, error))
            except Exception as error:  # noqa: BLE001
                self.answers.put((self.failed, f"没有更新：{type(error).__name__}: {error}"))

        threading.Thread(target=background, daemon=True).start()
        self.wait()

    def wait(self) -> None:
        if not self.window.winfo_exists():
            return
        try:
            then, result = self.answers.get_nowait()
        except queue.Empty:
            self.window.after(100, self.wait)
            return
        self.file.configure(state="normal")
        then(result)

    def failed(self, error) -> None:
        self.text.set(str(error))

    def found(self, release: update.Release) -> None:
        if not update.is_newer(release):
            self.text.set(f"现在用的 {__version__} 已经是最新版本。")
        elif not release.url:
            self.text.set(f"有新版本 {release.version}（现在是 {__version__}），没有找到小更新包。刚发布的版本请过半小时再试，或从发布页下载完整的程序。")
        else:
            self.release = release
            size = f"需要下载 {release.size / 1e6:.1f} MB" if release.size else "只需下载小更新包"
            self.text.set(f"有新版本 {release.version}（现在是 {__version__}），{size}。")
            self.main.configure(state="normal")

    def update(self) -> None:
        def work():
            with tempfile.TemporaryDirectory() as folder:
                return self.install(update.download(self.release, Path(folder)))

        self.run(f"正在下载并检查 {self.release.version}，大约需要半分钟……", work, self.done)

    def from_file(self) -> None:
        from tkinter import filedialog

        name = filedialog.askopenfilename(parent=self.window, title="选择更新包", filetypes=[("更新包", "*.zip")])
        if name:
            self.run("正在检查更新包，大约需要半分钟……", lambda: self.install(Path(name)), self.done)

    @staticmethod
    def install(package: Path) -> str:
        return update.install(package, update.app_root(), update.runtime())

    def done(self, version: str) -> None:
        self.text.set(f"已更新到 {version}。关闭程序再打开就会使用新版本，定时任务下次运行时自动使用。")

    @staticmethod
    def open_page() -> None:
        import webbrowser

        webbrowser.open(update.RELEASES)


def _schedule_folder(app: StationApp):
    """所有定时任务's 同首页: the folder of the task's site, as the main window would use."""

    def main_folder(dialog) -> str:
        site = dialog.v["profile"].get().strip()
        return app.site_folder(site) if site else app.data_root()

    sdd_gui.ScheduleDialog.main_folder = main_folder


def set_icon(root) -> bool:
    """The program's icon for this window and every dialog. In the package, not in the exe,
    so that a small update brings it too."""
    import tkinter as tk

    folder = Path(__file__).parent
    try:
        if root.tk.call("tk", "windowingsystem") == "win32":
            root.iconbitmap(default=str(folder / "icon.ico"))  # Windows picks the size it needs
        else:
            root.iconphoto(True, tk.PhotoImage(master=root, file=str(folder / "icon.png")))
    except tk.TclError:  # the program works without its icon
        return False
    return True


def run_gui(autoclose_ms: int | None = None, on_ready=None, hidden: bool = False) -> None:
    """Open the window. autoclose_ms closes it again (self-test of the exe); hidden: never shown."""
    import tkinter as tk

    settings.use_own_folder()
    root = tk.Tk()
    if hidden:
        root.withdraw()
    root.title(f"tidyppt-station {__version__} - {TITLE}")
    set_icon(root)
    StationApp.base_font, StationApp.mono_font = sdd_gui.apply_style(root)
    root.geometry("880x930")
    root.minsize(820, 820)
    app = StationApp(root, Config.load())
    _schedule_folder(app)
    if on_ready:
        on_ready(app)
    if autoclose_ms:
        root.after(autoclose_ms, root.destroy)
    root.mainloop()


def main() -> None:
    from tidypptsdd._tkcheck import setup_tcl_tk

    setup_tcl_tk()
    run_gui()
