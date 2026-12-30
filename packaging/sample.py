"""A large farm for speed.py and startup.py: 72 stations in 3 houses, 75 days, some 14 pigs each."""

import json
import random

STATIONS, DAYS = [f"{house}{i:02d}" for house in "123" for i in range(1, 25)], 75


def results(daily: bool) -> dict:
    """监控结果 of its last monitor, as results.save() leaves it; daily: as from 0.3.22 on."""
    rnd = random.Random(1)
    rows = [["严重", "新", STATIONS[i % 72], f"2605000261{i:04d}", "没有访问", "当天没有访问（最后体重 35.0 kg）；确认后写进换耳标.txt"]
            for i in range(43)]
    found = {"at": "2026-12-30T01:25:00", "day": "2026-12-28", "rows": rows, "stations": 72, "pigs": 1000, "feed": 2.31,
             "report": "x", "folder": "x"}
    if daily:
        import datetime as dt

        days = [str(dt.date(2026, 12, 28) - dt.timedelta(days=n)) for n in range(DAYS)]
        station = lambda name: {"name": name, "days": [[rnd.choice((11, 13, 14, 15, 15, 16)), round(rnd.uniform(28, 34), 3),  # noqa: E731
                                                        round(rnd.uniform(2, 2.5), 3)] for _ in days],
                                "weights": [[round(100 - n * 0.9 + rnd.gauss(0, 3), 2), 14, 150, 9, 0] for n in range(DAYS)]}
        total = lambda: [[72, 72, 1000, round(rnd.uniform(2200, 2300), 3), 2.31] for _ in days]  # noqa: E731
        found["daily"] = {"days": days, "farm": total(), "houses": [
            {"name": house, "days": total(), "stations": [station(name) for name in STATIONS if name[0] == house]} for house in "123"]}
    return found


def save(farm: str) -> None:
    """For the version of the program that is on the path."""
    from importlib.util import find_spec

    from tidyppt_station import results as kept

    write(kept.file(farm), find_spec("tidyppt_station.weights") is not None)


def write(file, daily: bool) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(results(daily), ensure_ascii=False), encoding="utf-8")


def visits():
    """Its visits, as run_monitor() has them: about 830 000."""
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(1)
    n = len(STATIONS) * DAYS * 14 * 11
    station, day, pig = (x.ravel() for x in np.meshgrid(np.arange(72), np.arange(DAYS), np.arange(14 * 11), indexing="ij"))
    pig = pig % 14
    weight = 30 + day * 0.9 + pig * 1.5 + rng.normal(0, 0.4, n)
    weight = np.where(rng.random(n) < 0.05, weight * rng.uniform(0.3, 1.7, n), weight).round(2)
    read = rng.random(n) > 0.01
    names = pd.Series([f"26050002{s:03d}{p:03d}" for s in range(72) for p in range(14)], dtype="str")
    date = pd.Timestamp("2026-10-15") + pd.to_timedelta(day, unit="D")
    return pd.DataFrame({"location": pd.Series(STATIONS, dtype="str").to_numpy()[station], "date": date,
                         "responder": names.where(names != "").to_numpy()[station * 14 + pig], "identified": read,
                         "entry_time": date + pd.to_timedelta(rng.integers(0, 86400, n), unit="s"),
                         "weight": weight, "feed_intake": rng.uniform(50, 400, n).round(), "duration": rng.uniform(60, 900, n).round()})
