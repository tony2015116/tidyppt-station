"""体重中位数: the weights that are wrong do not count."""

import pytest


def visits(rows):
    """rows: (station, day, pig, weights). pig None: no tag."""
    import pandas as pd

    flat = [(station, pd.Timestamp("2026-01-01") + pd.Timedelta(days=day), pig, kg)
            for station, day, pig, weights in rows for kg in weights]
    made = pd.DataFrame(flat, columns=["location", "date", "responder", "weight"])
    return made.assign(identified=made["responder"].notna())


def herd(wrong=None, days=8, pigs=5):
    """Pigs of 40, 42, ... kg that grow 1 kg a day, weighed 5 times a day; wrong: {(pig, day): weights}."""
    wrong = wrong or {}
    return [("101", d, f"p{i}", wrong.get((i, d), [40 + 2 * i + d + e for e in (-0.2, -0.1, 0, 0.1, 0.2)]))
            for i in range(pigs) for d in range(days)]


def test_a_pig_counts_once_however_often_it_comes():
    from tidyppt_station.weights import medians

    found = medians(visits([("101", 0, "a", [30] * 20), ("101", 0, "b", [50]), ("101", 0, "c", [60]),
                            ("101", 0, None, [150] * 9)]), 1.5)
    assert found == {("101", "2026-01-01"): [50.0, 3, 22, 0, 0]}        # without a tag: not counted


def test_a_weighing_that_is_off_is_left_out():
    from tidyppt_station.weights import medians

    clean, dirty = medians(visits(herd()), 1.5), medians(visits(herd({(2, 4): [47.8, 47.9, 48, 48, 48, 48.1, 48.2, 12, 110]})), 1.5)
    assert clean["101", "2026-01-05"] == [48.0, 5, 25, 0, 0]
    assert dirty["101", "2026-01-05"] == [48.0, 5, 29, 2, 0]


@pytest.mark.parametrize("day", [0, 4, 7])
def test_a_pig_that_weighs_wrong_all_day_is_replaced(day):
    from tidyppt_station.weights import medians

    clean = medians(visits(herd()), 1.5)
    for weights in ([90], [90, 91, 92, 90, 91]):      # Tukey sees nothing in either
        found = medians(visits(herd({(0, day): weights})), 1.5)
        key = "101", f"2026-01-{day + 1:02d}"
        assert found[key][0] == pytest.approx(clean[key][0], abs=0.01) and found[key][1] == 5
        assert found[key][3:] == [len(weights), 1]
        assert all(found[other] == clean[other] for other in clean if other != key)


def test_a_scale_that_is_wrong_for_most_pigs_gives_no_number():
    from tidyppt_station.weights import medians

    found = medians(visits(herd({(i, 4): [5, 5, 5, 5] for i in range(3)})), 1.5)
    assert found["101", "2026-01-05"][0] is None and found["101", "2026-01-05"][4] == 3
    assert found["101", "2026-01-04"][0] == 47.0


def test_a_scale_that_is_a_little_off_stays_visible():
    """That is for the alert 体重秤异常; the numbers are shown as they are."""
    from tidyppt_station.weights import medians

    found = medians(visits(herd({(i, 7): [1.06 * (47 + 2 * i)] * 5 for i in range(5)})), 1.5)
    assert found["101", "2026-01-08"][0] == pytest.approx(1.06 * 51)


def test_no_weights_at_all():
    from tidyppt_station.weights import medians

    assert medians(visits([("101", 0, None, [50]), ("101", 0, "a", [float("nan")])]), 1.5) == {}
    assert medians(visits([("101", 0, "a", [50])]).iloc[:0], 1.5) == {}


def test_the_first_check_is_that_of_the_monitor():
    from tidypptsdm import load_example, prep_visits
    from tidypptsdm._monitor import iqr_outlier

    from tidyppt_station.weights import pig_days

    seen = prep_visits(load_example("nedap"), verbose=0)
    kept = seen[seen["identified"] & seen["weight"].notna()]
    theirs = kept.groupby(["location", "date", "responder"])["weight"].agg(lambda x: iqr_outlier(x.to_numpy(), 1.5).sum())
    ours = pig_days(seen, 1.5).set_index(["location", "date", "responder"])
    mine = ours.loc[~ours["replaced"], "wrong"]
    assert len(mine) > 2000 and (mine - theirs.reindex(mine.index)).abs().sum() <= 5      # exactly at the fence
