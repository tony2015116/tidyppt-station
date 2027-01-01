"""Command line. Without arguments the window opens.

    tidyppt-station.exe                         打开窗口
    tidyppt-station.exe run --profile 一场       下载昨天的数据；这个站点所属的场今天全部下载完后，运行数据监控
                                                （每天的定时下载任务用这个）
    tidyppt-station.exe run --start 2024-02-18 --end 2024-02-19 --no-monitor
    tidyppt-station.exe alerts --profile 一场    删除系统关注并记入历史（每 N 分钟的定时任务用这个）
    tidyppt-station.exe monitor --farm 一场      只运行数据监控
    tidyppt-station.exe update FILE.zip         用小更新包更新程序
    tidyppt-station.exe selftest --out DIR      检查 exe 能否正常启动（打包后自测用）
    tidyppt-station.exe check --out DIR         同上，但不显示窗口（更新时检查新版本用）

The options of run and alerts are those of tidypptsdd.
"""

from __future__ import annotations

import os
import sys
from contextlib import nullcontext
from pathlib import Path

from ._version import __version__
from . import fill, groups, notify, results, retry, runlog, settings


def _monitor(farm: str | None, site: str | None, config_file: str | None, log_name: str | None,
             append: bool, after_download: bool = False, how: str = "手动", got=()) -> int:
    """Monitor a farm. after_download: a download of `site` just finished (as the task
    `log_name`, if that is a daily task); the farm is monitored only when all of it
    has been downloaded today."""
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config

    config = Config.load(Path(config_file) if config_file else None)
    s = settings.load()
    site = site or config.active_profile
    farm = farm or settings.farm_of(site, s)
    sites = [p.name for p in config.profiles]
    handle, log = sdd_cli._open_log(log_name, append=append)
    with handle:
        if after_download:
            task = log_name if config.schedule(log_name or "") else None
            waiting = settings.still_waiting(farm, sites, config.schedules, s, task=task, got=[site, *got])
            if waiting:
                log(settings.waiting_text(farm, waiting))
                return 0
        if not config.download_path or not farm:
            log("数据监控：还没有设置数据文件夹或站点，不运行监控。")
            return 3
        for text in settings.given_up_lines(farm, config, s):
            log(text)
        lines: list[str] = []
        result = settings.monitor_farm(config.download_path, farm, sites, s, runlog.tee(log, lines), config=config)
        runlog.monitor_done(how, farm, lines, *settings.monitored_days(result), ok=result is not None)
        if result is None:
            return 3
        log(f"数据监控完成。报告：{result['report']}")
        summary = results.save(farm, result, settings.not_downloaded(config.download_path, farm, sites, s))
        message = notify.monitor_alerts(farm, summary) \
            if summary and how == "自动" and s["notify"] and not settings.all_over(result) else None
        if message:
            problem = notify.show(*message, link=Path(summary["report"]).resolve().as_uri())
            log(f"没有显示通知：{problem}" if problem else f"已在右下角通知：{message[0]}。")
    return 0


def notify_failure(task: str, ended: dict, tried: int) -> None:
    """A daily task that is not tried again today: say so at the lower right of the screen."""
    from tidypptsdd import cli as sdd_cli

    if not settings.load()["notify"]:
        return
    title, lines = notify.download_failed(task, ended, tried)
    problem = notify.show(title, lines)
    handle, log = sdd_cli._open_log(task, append=True)
    with handle:
        log(f"没有显示通知：{problem}" if problem else "已在右下角通知。")


def run(argv: list[str]) -> int:
    """A download (tidypptsdd's run, or every site of a farm), then the monitor of the farm
    once all of it is downloaded today, in the same log. What came of it is recorded for
    运行统计; a daily task that failed is tried again an hour later (retry.py)."""
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config

    from . import farmtask

    argv, tried = retry.take(argv)
    name = argv[argv.index("--log") + 1] if "--log" in argv[:-1] else None
    config = Config.load(Path(argv[argv.index("--config") + 1]) if "--config" in argv[:-1] else None)
    task = config.schedule(name or "")
    if tried and (task is None or task.get("paused")):
        return 0                     # deleted or paused since the run that failed
    runlog.note_plan(config, settings.load())
    try:
        return (farmtask.run if farmtask.FARM_ARG in argv else _run_site)(argv, tried)
    finally:
        try:
            lines = sdd_cli.log_path(name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        runlog.keep_log(f"{'定时下载' if task else '命令行下载'} {name or ''}{f'（第 {tried} 次重试）' if tried else ''}",
                        lines)


def _run_site(argv: list[str], tried: int = 0) -> int:
    from tidypptsdd import cli as sdd_cli
    from tidypptsdd.config import Config

    given = list(argv)
    monitor = settings.load()["monitor_after_download"]
    if "--no-monitor" in argv:
        argv, monitor = [a for a in argv if a != "--no-monitor"], False
    if "--monitor" in argv:
        argv, monitor = [a for a in argv if a != "--monitor"], True
    daily = "--catch-up" not in argv and "--start" not in argv
    if daily:
        argv = [*argv, "--catch-up", str(settings.CATCH_UP_DAYS)]
    args = sdd_cli._parser().parse_args(argv)
    config = Config.load(Path(args.config) if args.config else None)
    task = args.log if config.schedule(args.log or "") else ""
    if task and args.out:      # the data folder or the farm may have changed since the task was made
        folder = settings.task_folder(args.out, config.download_path, args.profile or config.active_profile, settings.load())
        if folder != args.out:
            argv = [*argv, "--out", folder]      # the last one counts
            args = sdd_cli._parser().parse_args(argv)
    record = _record(args, config, task, tried)
    site = args.profile or config.active_profile
    more = fill.make(site, config, settings.load(), _day(args)) if daily else None
    with more.first() if more else nullcontext():
        code = sdd_cli.main(argv)
    try:
        lines = sdd_cli.log_path(args.log).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    again = _retry(args.log, given, tried) if task and code in (1, 2) else ""
    ended = (record.end(lines, retry=again) if record else None) or {}
    if task and code in (1, 2) and not again:
        notify_failure(task, ended, tried)
    if code not in (0, 1):   # 2: nothing was downloaded (no password, no site, ...)
        if task and not again:      # the last try: the farm is monitored without it
            settings.mark_gave_up(task, [site])
            if monitor and config.profile(site) is not None:
                _monitor(None, args.profile, args.config, args.log, append=True, after_download=True, how="自动")
        return code
    _mark_downloaded(args)
    farm, result = settings.farm_of(site, settings.load()), 0
    if monitor and not (tried and not needs_monitor(farm, ended)):
        result = _monitor(None, args.profile, args.config, args.log, append=True, after_download=True,
                          how="自动" if task else "手动")
    if more and more.later:
        job = _job(args, config)
        handle, log = sdd_cli._open_log(args.log, append=True)
        with handle:
            more.rest(job, log, fill.record("重试" if tried else "定时" if task else "手动", task, farm, site, job, again),
                      fill.until(again))
    return code or result


def _day(args) -> str:
    import datetime as dt

    return (dt.date.today() - dt.timedelta(days=args.days_ago)).isoformat()


def _job(args, config):
    """What tidypptsdd's run downloads with these arguments."""
    import os

    config.active_profile = args.profile or config.active_profile
    config.locations = args.locations or config.locations
    config.download_path = args.out or config.download_path
    config.browser = args.browser or config.browser
    config.headless = not args.show_browser
    return config.job(_day(args), _day(args), password=os.environ.get("NEDAP_PASSWORD") or None)


def needs_monitor(farm: str, ended: dict) -> bool:
    """After a retry the farm is monitored again only when there is something new."""
    return any(state != "fail" for state, _ in ended.get("files", {}).values()) or not runlog.monitored_today(farm)


@runlog.quiet
def _record(args, config, task: str, tried: int):
    from tidypptsdd.downloader import date_range

    site = args.profile or config.active_profile
    s = settings.load()
    start = args.start or _day(args)
    stations = runlog.expand(args.locations or config.locations, groups.for_site(site, config, s))
    return runlog.Download("重试" if tried else "定时" if task else "手动", task, settings.farm_of(site, s),
                           {site: (args.out or config.download_path, stations)},
                           date_range(start, args.end or start))


def _retry(log_name: str, argv: list[str], tried: int) -> str:
    from tidypptsdd import cli as sdd_cli

    handle, log = sdd_cli._open_log(log_name, append=True)
    with handle:
        return retry.plan(log_name, argv, tried, log)


def _mark_downloaded(args) -> None:
    from tidypptsdd.config import Config

    config = Config.load(Path(args.config) if args.config else None)
    site = args.profile or config.active_profile
    if not settings.covers_yesterday(args.end or args.start or "9999"):
        return
    settings.mark_downloaded(site, args.log if config.schedule(args.log or "") else None)


def monitor_only(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="tidyppt-station monitor", description="只运行数据监控")
    parser.add_argument("--farm", help="场（默认是窗口里最后选的站点所属的场）")
    parser.add_argument("--config", help="设置文件（默认是窗口保存的设置）")
    parser.add_argument("--log", help="日志名（日志写到 logs\\名字.log）")
    args = parser.parse_args(argv)
    return _monitor(args.farm, None, args.config, args.log, append=False)


def selftest(out: str) -> int:
    """The window opens, Chrome or Edge is found, and the monitor writes a report."""
    from tidypptsdd import cli as sdd_cli

    code = sdd_cli.selftest(out)            # Tk and the browsers; also opens our window (see main)
    lines = [f"tidyppt-station {__version__}", f"tidypptsdd selftest: {'ok' if code == 0 else 'FAILED'}"]
    try:
        lines += Path(out, "tidypptsdd-selftest.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        pass
    return _check_monitor(out, lines, code == 0)


def check(out: str) -> int:
    """Everything loads, the window can be built (it is not shown), and the monitor writes a report."""
    lines, ok = [f"tidyppt-station {__version__}"], True
    try:
        from .gui import run_gui

        run_gui(autoclose_ms=300, hidden=True)
        lines.append("app window built")
    except Exception as error:  # noqa: BLE001
        ok = False
        lines.append(f"ERROR window: {type(error).__name__}: {error}")
    return _check_monitor(out, lines, ok)


def _check_monitor(out: str, lines: list[str], ok: bool) -> int:
    import tempfile

    from . import zone

    problem = zone.works()
    lines.append(f"ERROR time zones: {problem}" if problem else "time zones: ok")
    ok = ok and not problem
    try:
        from tidypptsdm.datasets import write_example

        with tempfile.TemporaryDirectory() as tmp:
            write_example(Path(tmp) / "一场" / settings.RAW / "NonEmptyCSVs" / "1", "nedap")
            seen: list[str] = []
            result = settings.monitor_farm(tmp, "一场", ["一场"], settings.load(), seen.append)
            written = result is not None and Path(result["report"]).exists()
            lines.append(f"monitor on the example data: {'report written' if written else 'FAILED'}")
            if not written:
                lines += seen[-10:]
            ok = ok and written
    except Exception as error:  # noqa: BLE001
        ok = False
        lines.append(f"ERROR monitor: {type(error).__name__}: {error}")
    Path(out).mkdir(parents=True, exist_ok=True)
    Path(out, "tidyppt-station-selftest.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0 if ok else 1


def update_from(package: str) -> int:
    from tidypptsdd import cli as sdd_cli

    from . import update

    handle, log = sdd_cli._open_log("update", append=True)
    with handle:
        root = update.app_root()
        if root is None:
            log("只有 tidyppt-station.exe 能用更新包；Python 包请用 pip 更新。")
            return 2
        try:
            log(f"已更新到 {update.install(Path(package), root, update.runtime())}。")
            return 0
        except update.UpdateError as error:
            log(str(error))
            return 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    settings.use_own_folder()
    _use_our_window()
    if not argv:
        from . import single

        if single.may_open():
            from .gui import run_gui

            run_gui()
        return 0
    if sys.stdout is None:  # windowed exe: argparse needs somewhere to print
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    command, rest = argv[0], argv[1:]
    if command in ("--version", "-V"):
        print(f"tidyppt-station {__version__}")
        return 0
    if command == "run":
        return run(argv)
    if command == "alerts":
        from tidypptsdd import cli as sdd_cli

        return sdd_cli.main(argv)
    if command == "monitor":
        return monitor_only(rest)
    if command in ("selftest", "check"):
        out = rest[rest.index("--out") + 1] if "--out" in rest[:-1] else "."
        return (selftest if command == "selftest" else check)(out)
    if command == "update" and len(rest) == 1:
        return update_from(rest[0])
    print(__doc__)
    return 0


def _use_our_window() -> None:
    """tidypptsdd's selftest opens its window through tidypptsdd.gui.run_gui: open ours."""
    from tidypptsdd import gui as sdd_gui

    from . import gui

    sdd_gui.run_gui = gui.run_gui
