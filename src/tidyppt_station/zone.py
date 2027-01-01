"""时区: the clock of the farms, when it is not the clock of this computer.

station.json keeps "zone": "" (the clock of the computer) or a name such as "Asia/Shanghai".
With a name, the whole process is set to that clock (use()), so that today, yesterday, the
times in logs and records and the dates of files mean the same everywhere, also in tidypptsdd
and tidypptsdm. Every start of the program does this again; Windows itself is not changed.

Windows Task Scheduler knows nothing of it. The start of a task is therefore written with its
offset (2027-01-01T07:30:00+08:00), which Windows takes as that moment, and the times that
Windows tells are converted (shown()). A clock with summer time gets one trigger for each
stretch of days with the same offset, so that 07:30 stays 07:30.
"""

from __future__ import annotations

import datetime as dt
import functools
import os
import re
import time as _time

COMPUTER = "跟随电脑"
BEIJING = "+08:00"            # times with a mark such as Z in the exports: Beijing unless a zone is chosen
ZONES = {
    "北京": "Asia/Shanghai", "香港": "Asia/Hong_Kong", "台北": "Asia/Taipei", "新加坡": "Asia/Singapore",
    "马尼拉": "Asia/Manila", "首尔": "Asia/Seoul", "东京": "Asia/Tokyo", "曼谷": "Asia/Bangkok",
    "河内、胡志明市": "Asia/Ho_Chi_Minh", "金边": "Asia/Phnom_Penh", "雅加达": "Asia/Jakarta", "仰光": "Asia/Yangon",
    "达卡": "Asia/Dhaka", "新德里": "Asia/Kolkata", "阿拉木图": "Asia/Almaty", "迪拜": "Asia/Dubai",
    "莫斯科": "Europe/Moscow", "基辅": "Europe/Kyiv", "华沙": "Europe/Warsaw", "柏林": "Europe/Berlin",
    "巴黎": "Europe/Paris", "阿姆斯特丹": "Europe/Amsterdam", "哥本哈根": "Europe/Copenhagen",
    "马德里": "Europe/Madrid", "伦敦": "Europe/London", "约翰内斯堡": "Africa/Johannesburg",
    "内罗毕": "Africa/Nairobi", "拉各斯": "Africa/Lagos", "圣保罗": "America/Sao_Paulo",
    "布宜诺斯艾利斯": "America/Argentina/Buenos_Aires", "纽约、多伦多（东部）": "America/New_York",
    "芝加哥（中部）": "America/Chicago", "墨西哥城": "America/Mexico_City", "丹佛（山地）": "America/Denver",
    "洛杉矶（太平洋）": "America/Los_Angeles", "悉尼": "Australia/Sydney", "布里斯班": "Australia/Brisbane",
    "珀斯": "Australia/Perth", "奥克兰": "Pacific/Auckland", "UTC": "UTC",
}
YEARS, MOST = 6, 40           # of summer times in a task; Windows takes 48 triggers
MINUTE, DAY = dt.timedelta(minutes=1), dt.timedelta(days=1)

name = ""                     # the zone in use
_info = None                  # its ZoneInfo
_set = ""                     # what the C library was told: UTC-08:00
_ahead = None                 # how far the computer's clock is ahead of UTC (not Windows)


def use(chosen: str) -> bool:
    """Set the clock of this process. False: the zone is not known, the computer's clock is used."""
    global name, _info
    info = None
    if chosen:
        from zoneinfo import ZoneInfo

        try:
            info = ZoneInfo(chosen)
        except Exception:  # noqa: BLE001 - a name that was typed into the file, or no data
            chosen = ""
            known = False
        else:
            known = True
    else:
        known = True
    name, _info = chosen, info
    refresh()
    return known


def refresh() -> None:
    """Summer time may have begun or ended since use()."""
    global _set
    text = ""
    if _info:
        minutes = round(dt.datetime.now(_info).utcoffset().total_seconds() / 60)
        # the C library counts to the west: UTC-08:00 is 8 hours ahead
        text = f"UTC{'-' if minutes >= 0 else '+'}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"
    if text != _set:
        _set_clock(text)
        _set = text


def _c_libraries() -> list:
    """Every C library in this process. The exe can have two, that of Windows and a copy in its own
    folder, and ctypes.CDLL("ucrtbase") need not be the one that Python tells the time with."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    modules, size = (wintypes.HMODULE * 4096)(), wintypes.DWORD()
    if not kernel.K32EnumProcessModules(kernel.GetCurrentProcess(), modules, ctypes.sizeof(modules), ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    found, path = [], ctypes.create_unicode_buffer(32768)
    for module in modules[:size.value // ctypes.sizeof(wintypes.HMODULE)]:
        kernel.GetModuleFileNameW(module, path, len(path))
        if path.value.lower().endswith("\\ucrtbase.dll"):
            found.append(ctypes.CDLL(path.value, handle=module))
    return found


def _set_clock(text: str) -> None:
    global _ahead
    if os.name == "nt":
        _time.localtime()               # the C library reads TZ at the first use, later only when told to
        before = os.environ.get("TZ")
        if text:
            os.environ["TZ"] = text
        for library in _c_libraries():
            library._tzset()
        if text:                        # not for the browser and the other programs started from here
            if before is None:
                del os.environ["TZ"]
            else:
                os.environ["TZ"] = before
        return
    if not _set:
        _ahead = os.environ.get("TZ"), dt.datetime.now().astimezone().utcoffset()
    if text:
        os.environ["TZ"] = text
    elif _ahead and _ahead[0] is not None:
        os.environ["TZ"] = _ahead[0]
    else:
        os.environ.pop("TZ", None)
    _time.tzset()


# ---------------------------------------------------------------- texts

def offset_text(info, at: dt.datetime | None = None) -> str:
    """+08:00"""
    minutes = round(((at.replace(tzinfo=info) if at else dt.datetime.now(info)).utcoffset()).total_seconds() / 60)
    return f"{'+' if minutes >= 0 else '-'}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def choices() -> dict[str, str]:
    """{北京（UTC+08:00）: Asia/Shanghai}, and the one in use when it is not in the list."""
    from zoneinfo import ZoneInfo

    out = {COMPUTER: ""}
    zones = dict(ZONES)
    if name and name not in zones.values():
        zones[name] = name
    for label, zone in zones.items():
        try:
            out[f"{label}（UTC{offset_text(ZoneInfo(zone))}）" if zone != "UTC" else label] = zone
        except Exception:  # noqa: BLE001 - this zone is not in the data of the computer
            continue
    return out


def for_data() -> str:
    """time_zone of tidypptsdm: only for times in the exports that carry a zone themselves."""
    return name or BEIJING


# ---------------------------------------------------------------- Windows Task Scheduler

def stamp(at: dt.datetime) -> str:
    """A time of the chosen clock for a task."""
    return f"{at:%Y-%m-%dT%H:%M:%S}" + (offset_text(_info, at) if _info else "")


def _stretches(first: dt.datetime) -> list[tuple[dt.datetime, dt.datetime | None]]:
    """(first run, no run after this) for each stretch of days with the same offset."""
    starts = [first]
    for n in range(1, YEARS * 366):
        at = first + n * DAY
        if offset_text(_info, at) != offset_text(_info, at - DAY):
            starts.append(at)
    starts, out = starts[:MOST], []
    for start, after in zip(starts, [*starts[1:], None]):
        if after is None:
            out.append((start, None))
            continue
        utc = lambda at: at.replace(tzinfo=_info).astimezone(dt.timezone.utc)  # noqa: E731
        last = after - DAY
        # the day after the last run this trigger would run again, maybe an hour before the next one
        span = min(utc(last) + DAY, utc(after)) - utc(last) - MINUTE
        out.append((start, last + span))
    return out


def _wrap_task_xml(original):
    @functools.wraps(original)
    def task_xml(time: str, *args, **kwargs) -> str:
        xml = original(time, *args, **kwargs)
        if not _info:
            return xml
        found = re.search(r"<StartBoundary>(.*?)</StartBoundary>", xml)
        first = dt.datetime.fromisoformat(found[1])
        daily = re.search(r"<CalendarTrigger>.*?</CalendarTrigger>", xml, re.S)
        if not daily:
            return xml.replace(found[0], f"<StartBoundary>{stamp(first)}</StartBoundary>")
        triggers = []
        for start, end in _stretches(first):
            # the offset of `start`, also when the clock changes in between
            until = f"<EndBoundary>{end:%Y-%m-%dT%H:%M:%S}{offset_text(_info, start)}</EndBoundary>" if end else ""
            triggers.append(daily[0].replace(found[0], f"<StartBoundary>{stamp(start)}</StartBoundary>{until}"))
        return xml.replace(daily[0], "\n    ".join(triggers))

    task_xml.zoned = True
    return task_xml


def _wrap_status(original):
    @functools.wraps(original)
    def task_status() -> dict[str, dict]:
        status = original()
        for row in status.values():
            row.update({key: shown(row[key]) for key in ("next", "last") if row.get(key)})
        return status

    task_status.zoned = True
    return task_status


def patch(schedule) -> None:
    """The tasks of tidypptsdd in the chosen zone."""
    for key, wrap in (("task_xml", _wrap_task_xml), ("task_status", _wrap_status)):
        if not hasattr(getattr(schedule, key), "zoned"):
            setattr(schedule, key, wrap(getattr(schedule, key)))


# ---------------------------------------------------------------- the computer's clock

def _computer_utc(at: dt.datetime) -> dt.datetime:
    """The moment of a time on the computer's own clock."""
    if os.name != "nt":
        return (at - _ahead[1]).replace(tzinfo=dt.timezone.utc)
    import ctypes
    from ctypes import wintypes

    local, utc = wintypes.WORD * 8, (wintypes.WORD * 8)()
    given = local(at.year, at.month, 0, at.day, at.hour, at.minute, at.second, 0)
    if not ctypes.windll.kernel32.TzSpecificLocalTimeToSystemTime(None, given, utc):
        raise OSError("TzSpecificLocalTimeToSystemTime")
    return dt.datetime(utc[0], utc[1], utc[3], utc[4], utc[5], utc[6], tzinfo=dt.timezone.utc)


def shown(text: str) -> str:
    """"2027-01-01 07:30" of Windows, on the chosen clock."""
    if not _info or not text:
        return text
    try:
        return f"{_computer_utc(dt.datetime.fromisoformat(text)).astimezone(_info):%Y-%m-%d %H:%M}"
    except (ValueError, OSError):
        return text


def moment(record: dict) -> float:
    """When something of 运行记录 was. Records without "t" are older than the choice of a zone:
    they have the computer's clock."""
    if "t" in record:
        return record["t"]
    at = dt.datetime.fromisoformat(record["at"])
    return _computer_utc(at).timestamp() if _info else at.timestamp()


def works() -> str:
    """For the self-test of the exe: "" or what is wrong. Another clock, and back again."""
    before = name
    try:
        for zone in ("America/New_York", "Asia/Kolkata", "Asia/Shanghai"):
            from zoneinfo import ZoneInfo

            if not use(zone):
                return f"no data for {zone}"
            want = dt.datetime.now(ZoneInfo(zone)).replace(tzinfo=None)
            if abs(dt.datetime.now() - want) > dt.timedelta(seconds=5):
                return f"{zone}: {dt.datetime.now()} instead of {want}"
        return ""
    except Exception as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"
    finally:
        use(before)
