"""This module tests JSON-stat 2.0 parsing, period codes and the tidy and wide shapes."""

from __future__ import annotations  # For postponed evaluation of annotations

import pandas as pd  # For expected timestamps
import pytest  # For parametrising and expected errors

from pxweb.jsonstat import (
    column_names,  # For the reserved name check
    parse_jsonstat2,  # For the parser under test
    period_date,  # For period code dates
    time_dimension,  # For finding the time dimension
    to_tidy,  # For the tidy shape
    to_wide,  # For the wide pivot
)
from tests.conftest import load  # For loading fixture answers


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("2024", "2024-01-01"),
        ("2024M03", "2024-03-01"),
        ("2024m3", "2024-03-01"),
        ("2024Q2", "2024-04-01"),
        ("2024K4", "2024-10-01"),
        ("2024H2", "2024-07-01"),
        ("2024T3", "2024-09-01"),
        ("2024W01", "2024-01-01"),
        ("2024U10", "2024-03-04"),
        ("2026V50", "2026-12-07"),
        ("2025V01", "2024-12-30"),
        ("2024M03D15", "2024-03-15"),
        ("2024D0315", "2024-03-15"),
        ("2015-2016", "2015-01-01"),
        ("2015/2016", "2015-01-01"),
        ("2024/25", "2024-01-01"),
        ("1999/00", "1999-01-01"),
    ],
)
def test_period_date(code, expected):
    """This function checks that PxWeb time codes map to the first day of their period."""
    assert period_date(code) == pd.Timestamp(expected)


@pytest.mark.parametrize(
    "code",
    [
        "2024M13",
        "2024M02D30",
        "2024W54",
        "2021W53",
        "2021V53",
        "2023D0229",
        "2024D045",
        "2024/12",
        "2024/30",
        "2011-12",
        "2008K5",
        "total",
        "",
    ],
)
def test_period_date_unknown(code):
    """This function checks that codes that are not one certain period give None."""
    assert period_date(code) is None


def test_parse_scb_v2():
    """This function checks that a v2 answer unpacks to codes, labels, values and units."""
    long = parse_jsonstat2(load("scb_data_TAB6596"))
    assert list(long.columns) == [
        "ContentsCode",
        "ContentsCode_label",
        "Tid",
        "Tid_label",
        "value",
        "status",
        "unit",
    ]
    assert len(long) == 6
    assert long.loc[0, "value"] == pytest.approx(125.94)
    assert long.loc[3, "ContentsCode_label"] == "Annual changes"
    assert long["unit"].eq("index").all()
    assert long.attrs["time"] == "Tid"


def test_tidy_and_wide_statfin():
    """This function checks that the v1 answer becomes the tidy shape and a wide pivot with labels."""
    tidy = to_tidy(parse_jsonstat2(load("statfin_data_11xs")))
    assert list(tidy.columns) == [
        "date",
        "period",
        "contentscode",
        "contentscode_label",
        "value",
        "unit",
        "status",
    ]
    assert len(tidy) == 33
    first = tidy.iloc[0]
    assert first["date"] == pd.Timestamp("2026-08-01")
    assert first["contentscode"] == "ip_0_1972"
    assert first["value"] == pytest.approx(927.11)
    wide = to_wide(tidy)
    assert list(wide.columns[:3]) == ["date", "period", "Point figure, 1972=100"]
    assert wide["period"].tolist() == ["2026M08", "2026M09", "2026M10"]
    assert wide.loc[2, "Point figure, 2025=100"] == pytest.approx(103.08)


def test_status_symbols_and_sparse_values():
    """This function checks that missing cells keep the service's symbol; sparse values are spread."""
    payload = {
        "class": "dataset",
        "id": ["Region", "Tid"],
        "size": [1, 3],
        "role": {"time": ["Tid"]},
        "dimension": {
            "Region": {"label": "region", "category": {"label": {"01": "Stockholm"}}},
            "Tid": {"label": "year", "category": {"index": ["2022", "2023", "2024"]}},
        },
        "value": {"0": 1.5, "2": 3},
        "status": {"1": ".."},
    }
    tidy = to_tidy(parse_jsonstat2(payload))
    assert tidy["value"].isna().tolist() == [False, True, False]
    assert tidy["status"].tolist()[1] == ".."
    assert tidy["Region_label"].unique().tolist() == ["Stockholm"]
    assert tidy["unit"].isna().all()


def test_single_status_applies_to_all():
    """This function checks that a one-item status array applies to every cell."""
    payload = {
        "class": "dataset",
        "id": ["A"],
        "size": [2],
        "dimension": {"A": {"category": {"index": {"x": 0, "y": 1}}}},
        "value": [None, None],
        "status": ["..."],
    }
    long = parse_jsonstat2(payload)
    assert long["status"].tolist() == ["...", "..."]


def test_value_array_of_wrong_length():
    """This function checks that a value array that does not match the size is an error."""
    payload = {
        "class": "dataset",
        "id": ["A"],
        "size": [2],
        "dimension": {"A": {"category": {"index": {"x": 0, "y": 1}}}},
        "value": [1, 2, 3],
    }
    with pytest.raises(ValueError, match="3 items, expected 2"):
        parse_jsonstat2(payload)


def test_not_a_dataset():
    """This function checks that anything but a JSON-stat dataset is refused."""
    with pytest.raises(ValueError, match="not a JSON-stat"):
        parse_jsonstat2({"class": "collection"})


def test_no_time_dimension_and_reserved_names():
    """This function checks that without a time role, date and period are empty; clashes get _dim."""
    payload = {
        "class": "dataset",
        "id": ["value", "Sex"],
        "size": [1, 2],
        "dimension": {
            "value": {
                "category": {"index": {"v": 0}, "unit": {"v": {"base": "persons"}}}
            },
            "Sex": {
                "category": {
                    "index": {"1": 0, "2": 1},
                    "label": {"1": "men", "2": "women"},
                }
            },
        },
        "value": [10, 12],
    }
    assert time_dimension(payload) is None
    tidy = to_tidy(parse_jsonstat2(payload))
    assert "value_dim" in tidy.columns
    assert tidy["date"].isna().all()
    assert tidy["period"].isna().all()
    assert tidy["unit"].eq("persons").all()
    wide = to_wide(tidy)
    assert len(wide) == 1
    assert wide.loc[0, "v | women"] == 12


def test_column_names():
    """This function checks that reserved ids are renamed, others kept."""
    assert column_names(["Date", "Tid"]) == {"Date": "Date_dim", "Tid": "Tid"}


def test_unknown_periods_keep_their_code():
    """This function checks that a time code that is not a known period keeps its row, with NaT."""
    payload = {
        "class": "dataset",
        "id": ["Tid"],
        "size": [2],
        "role": {"time": ["Tid"]},
        "dimension": {"Tid": {"category": {"index": {"2024": 0, "2024 prel": 1}}}},
        "value": [1, 2],
    }
    tidy = to_tidy(parse_jsonstat2(payload))
    assert tidy["date"].isna().tolist() == [False, True]
    wide = to_wide(tidy)
    assert wide["period"].tolist() == ["2024", "2024 prel"]
    assert wide["value"].tolist() == [1.0, 2.0]


def _by_period(codes, unit="index"):
    """
    This function builds a made-up answer with one value per time code.

    Args:
        codes: The time codes.
        unit: The unit of the one contents code.

    Returns:
        The JSON-stat 2.0 dataset.
    """
    return {
        "class": "dataset",
        "id": ["ContentsCode", "Tid"],
        "size": [1, len(codes)],
        "role": {"time": ["Tid"], "metric": ["ContentsCode"]},
        "dimension": {
            "ContentsCode": {
                "category": {"index": {"c": 0}, "unit": {"c": {"base": unit}}}
            },
            "Tid": {"category": {"index": {c: i for i, c in enumerate(codes)}}},
        },
        "value": list(range(len(codes))),
    }


@pytest.mark.parametrize(
    ("codes", "dates"),
    [
        (["2024V52", "2025V01"], ["2024-12-23", "2024-12-30"]),
        (["2024D1231", "2025D0101"], ["2024-12-31", "2025-01-01"]),
        (["1998/99", "1999/00"], ["1998-01-01", "1999-01-01"]),
    ],
)
def test_swedish_weeks_days_and_split_years_are_dated(codes, dates):
    """This function checks that Statistics Sweden's week, day and split-year codes have dates."""
    tidy = to_tidy(parse_jsonstat2(_by_period(codes)))
    assert tidy["period"].tolist() == codes
    assert tidy["date"].tolist() == [pd.Timestamp(d) for d in dates]
    assert to_wide(tidy)["date"].tolist() == [pd.Timestamp(d) for d in dates]


def test_empty_dates_of_a_stored_file_can_be_filled(tmp_path):
    """This function checks that period_date dates a file stored without dates like a new fetch."""
    fresh = to_tidy(parse_jsonstat2(_by_period(["2024V52", "2025V01"])))
    path = tmp_path / "weekly.csv"
    fresh.assign(date="").to_csv(path, index=False)
    stored = pd.read_csv(path)
    assert stored["date"].isna().all()
    stored["date"] = pd.to_datetime(stored["period"].map(period_date))
    assert stored["date"].dt.strftime("%Y-%m-%d").tolist() == [
        "2024-12-23",
        "2024-12-30",
    ]
    both = pd.concat([stored, fresh]).drop_duplicates(["date", "period"])
    assert len(both) == len(fresh)


def test_padding_of_a_unit_is_dropped():
    """This function checks that a unit padded with ordinary or non-breaking spaces is stripped."""
    padded = parse_jsonstat2(_by_period(["2024"], "SEK million \xa0\xa0"))
    assert padded["unit"].tolist() == ["SEK million"]
    blank = parse_jsonstat2(_by_period(["2024"], "\xa0"))
    assert blank["unit"].isna().all()


def test_wide_uses_codes_when_labels_repeat():
    """This function checks that two series with the same labels are told apart by their codes."""
    payload = {
        "class": "dataset",
        "id": ["S", "Tid"],
        "size": [2, 1],
        "role": {"time": ["Tid"]},
        "dimension": {
            "S": {
                "category": {
                    "index": {"a": 0, "b": 1},
                    "label": {"a": "same", "b": "same"},
                }
            },
            "Tid": {"category": {"index": {"2024": 0}}},
        },
        "value": [1, 2],
    }
    wide = to_wide(to_tidy(parse_jsonstat2(payload)))
    assert list(wide.columns) == ["date", "period", "a", "b"]


def test_empty_dataset():
    """This function checks that a dataset with no cells gives empty tidy and wide frames."""
    payload = {
        "class": "dataset",
        "id": ["S", "Tid"],
        "size": [0, 0],
        "role": {"time": ["Tid"]},
        "dimension": {
            "S": {"category": {"index": {}}},
            "Tid": {"category": {"index": []}},
        },
        "value": [],
    }
    tidy = to_tidy(parse_jsonstat2(payload))
    assert tidy.empty
    assert list(tidy.columns) == [
        "date",
        "period",
        "S",
        "S_label",
        "value",
        "unit",
        "status",
    ]
    assert list(to_wide(tidy).columns) == ["date", "period"]


def test_metric_from_units_without_role():
    """This function checks that without a metric role, the dimension carrying units is the metric."""
    payload = {
        "class": "dataset",
        "id": ["C"],
        "size": [1],
        "dimension": {
            "C": {"category": {"index": {"x": 0}, "unit": {"x": {"base": ""}}}}
        },
        "value": [1],
    }
    assert parse_jsonstat2(payload)["unit"].isna().all()
