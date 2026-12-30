"""The median weight of the pigs at a station on each day, without the weights that are wrong.

A pig that steps on the scale with one foot, or two pigs at once, give a wrong weight. Two checks:

1. A weighing far from the others of the same pig on the same day (Tukey's fences, as everywhere in
   tidypptsdm; from four weighings on).
2. A day on which a pig weighs OFF more or less than on the days around it (NEAR before and after).
   The first check misses it when a pig is weighed seldom or nearly always wrong, as in its first
   days at the station: then the median of the day is wrong itself.

What is found by the second check is replaced by the median of the pig's days around it, not left
out: a station has some 14 pigs, and its median moves by 1 to 2 kg when one of them is missing. With a
wrong day put into the example data, the median of the station is then off by 0.1 kg on average,
by 0.6 to 1.7 kg when the pig is left out, and by 0.6 to 1.3 kg when nothing is done.

Visits without a tag are left out: nobody knows which pig it was, so neither check is possible.

Each pig counts once: the median of its day, then the median of the pigs. So a pig that comes often
does not count for more."""

from __future__ import annotations

OFF = 0.15          # of its weight; a pig grows less than this in NEAR days
NEAR, LEAST = 3, 3  # days on either side, and how many of them are needed


def pig_days(visits, iqr_k: float):
    """A row for each pig at a station on a day: "weight" (kg), "n" weighings, "wrong" of them, and
    whether the weight is "replaced" by that of the days around it."""
    import numpy as np

    w = visits.loc[visits["identified"] & visits["weight"].notna(), ["location", "date", "responder", "weight"]]
    by = ["location", "date", "responder"]
    group = w.groupby(by)["weight"]
    spread = group.quantile([0.25, 0.75]).unstack()
    fence = iqr_k * (spread[0.75] - spread[0.25]) + 1e-6
    pigs = group.size().rename("n").to_frame().assign(low=spread[0.25] - fence, high=spread[0.75] + fence)
    pigs.loc[pigs["n"] < 4, ["low", "high"]] = -np.inf, np.inf
    w = w.merge(pigs.reset_index(), on=by)
    good = w[(w["weight"] >= w["low"]) & (w["weight"] <= w["high"])]
    pigs["weight"] = good.groupby(by)["weight"].median()
    pigs["wrong"] = pigs["n"] - good.groupby(by).size()
    pigs = pigs.drop(columns=["low", "high"]).reset_index()

    usual = _usual(good)
    around = usual.reindex(pigs.set_index(["responder", "date"]).index).to_numpy(float)
    with np.errstate(invalid="ignore"):
        pigs["replaced"] = np.abs(pigs["weight"].to_numpy(float) / around - 1) > OFF
    pigs.loc[pigs["replaced"], "weight"] = around[pigs["replaced"]]
    pigs.loc[pigs["replaced"], "wrong"] = pigs["n"]
    return pigs


def _usual(good):
    """(pig, day) -> the median of its weights on the days around that day."""
    import numpy as np
    import pandas as pd

    days = good.groupby(["responder", "date"])["weight"].median().unstack("date")
    days = days.reindex(columns=pd.date_range(days.columns.min(), days.columns.max(), freq="D"))
    days.columns.name = "date"
    table = days.to_numpy(float)
    padded = np.pad(table, ((0, 0), (NEAR, NEAR)), constant_values=np.nan)
    width = table.shape[1]
    around = np.stack([padded[:, NEAR + s:NEAR + s + width] for s in range(-NEAR, NEAR + 1) if s])
    enough = np.isfinite(around).sum(axis=0) >= LEAST
    usual = np.full(table.shape, np.nan)
    usual[enough] = np.nanmedian(around[:, enough], axis=0)
    return pd.DataFrame(usual, index=days.index, columns=days.columns).stack()


def medians(visits, iqr_k: float) -> dict[tuple[str, str], list]:
    """(station, day) -> [median kg, pigs, weighings, wrong weighings, pigs that were replaced]. The
    median is None when more than half of the pigs had to be replaced: then the scale is wrong."""
    if not (visits["identified"] & visits["weight"].notna()).any():
        return {}
    pigs = pig_days(visits, iqr_k).groupby(["location", "date"])
    table = pigs["weight"].median().to_frame().assign(
        pigs=pigs.size(), n=pigs["n"].sum(), wrong=pigs["wrong"].sum(), replaced=pigs["replaced"].sum())
    return {(str(station), str(day)[:10]): [round(float(kg), 2) if 2 * replaced <= n else None,
                                            int(n), int(weighed), int(wrong), int(replaced)]
            for (station, day), kg, n, weighed, wrong, replaced in table.itertuples(name=None)}
