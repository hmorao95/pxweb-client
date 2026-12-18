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
        ("2024M03D15", "2024-03-15"),
        ("2015-2016", "2015-01-01"),
        ("2015/2016", "2015-01-01"),
    ],
)
def test_period_date(code, expected):
    """This function checks that PxWeb time codes map to the first day of their period."""
    assert period_date(code) == pd.Timestamp(expected)


@pytest.mark.parametrize(
    "code", ["2024M13", "2024M02D30", "2024W54", "2021W53", "total", ""]
)
def test_period_date_unknown(code):
    """This function checks that codes that are not periods give None."""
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
