"""This module tests table metadata, selections and query splitting."""

from __future__ import annotations  # For postponed evaluation of annotations

from dataclasses import replace  # For changing a variable's labels

import pytest  # For fixtures and expected errors

from pxweb.selection import (
    cells,  # For the cell count
    chunk,  # For splitting queries
    expand,  # For expanding one value
    meta_from_v1,  # For reading v1 metadata
    meta_from_v2,  # For reading v2 metadata
    parse_selection,  # For parsing command-line selections
    resolve,  # For resolving selections
)
from tests.conftest import load  # For loading fixture answers


@pytest.fixture
def statfin_meta():
    """This function returns the StatFin 11xs metadata."""
    return meta_from_v1("khi/11xs.px", load("statfin_metadata_11xs"))


@pytest.fixture
def scb_meta():
    """This function returns the SCB TAB6596 metadata."""
    return meta_from_v2("TAB6596", load("scb_metadata_TAB6596"))


def test_v1_metadata(statfin_meta):
    """This function checks that v1 metadata gives codes, labels and the time flag."""
    time, contents = statfin_meta.variables
    assert time.code == "timeperiod_m"
    assert time.time
    assert not time.elimination
    assert contents.value_labels[0] == "Point figure, 1972=100"
    assert statfin_meta.title.startswith("Consumer Price Indices")


def test_v1_metadata_without_variables():
    """This function checks that a level listing is not a table."""
    with pytest.raises(ValueError, match="no variables"):
        meta_from_v1("khi", {"title": "x"})


def test_v1_metadata_of_a_folder():
    """This function checks that a folder, which answers a list, is refused as not a table."""
    with pytest.raises(ValueError, match="khi has no variables; is it a table"):
        meta_from_v1("khi", load("statfin_level_khi"))


def test_v1_value_texts_of_wrong_length_fall_back_to_codes():
    """This function checks that mismatched valueTexts are replaced by the codes."""
    meta = meta_from_v1(
        "t",
        {
            "variables": [
                {
                    "code": "A",
                    "values": ["1", "2"],
                    "valueTexts": ["x"],
                    "elimination": True,
                }
            ]
        },
    )
    assert meta.variables[0].value_labels == ("1", "2")
    assert meta.variables[0].elimination


def test_v2_metadata(scb_meta):
    """This function checks that v2 metadata reads the JSON-stat roles, order and elimination flags."""
    contents, tid = scb_meta.variables
    assert contents.values == ("00000808", "00000807", "00000804", "00000806")
    assert tid.time
    assert tid.values[-1] == "2026M11"
    assert not contents.elimination


def test_v2_metadata_list_index():
    """This function checks that a category index given as a list works too."""
    meta = meta_from_v2(
        "t",
        {
            "id": ["A"],
            "dimension": {
                "A": {
                    "category": {"index": ["x", "y"]},
                    "extension": {"elimination": True},
                }
            },
        },
    )
    assert meta.variables[0].values == ("x", "y")
    assert meta.variables[0].elimination


def test_v2_metadata_not_jsonstat():
    """This function checks that a v2 answer without dimensions is refused."""
    with pytest.raises(ValueError, match="not a JSON-stat"):
        meta_from_v2("t", {"label": "x"})


def test_variable_lookup(scb_meta):
    """This function checks that variables are found by code, label or "time", without case."""
    assert scb_meta.variable("tid").code == "Tid"
    assert scb_meta.variable("Month").code == "Tid"
    assert scb_meta.variable("observations").code == "ContentsCode"
    assert scb_meta.variable("time").code == "Tid"
    with pytest.raises(ValueError, match="has no variable 'Region'"):
        scb_meta.variable("Region")


def test_expand(scb_meta):
    """This function checks that codes, labels, wildcards, * and top/bottom resolve in table order."""
    tid = scb_meta.variable("Tid")
    assert expand(tid, "2026M11,2026m10", "t") == ["2026M10", "2026M11"]
    assert expand(tid, ["2026M09"], "t") == ["2026M09"]
    assert expand(tid, "*", "t") == list(tid.values)
    assert expand(tid, "2026M1*", "t") == ["2026M10", "2026M11"]
    assert expand(tid, "top(2)", "t") == ["2026M10", "2026M11"]
    assert expand(tid, "BOTTOM(1)", "t") == ["2026M06"]
    assert expand(tid, "top(0)", "t") == []
    contents = scb_meta.variable("ContentsCode")
    assert expand(contents, "annual changes", "t") == ["00000804"]
    with pytest.raises(ValueError, match="has no value '1999M01'"):
        expand(tid, "1999M01", "t")
    with pytest.raises(ValueError, match="no value '1999\\*'"):
        expand(tid, "1999*", "t")


@pytest.fixture
def shared_labels():
    """This function returns made-up metadata with repeated, padded and case-only different names."""
    return meta_from_v1(
        "t",
        {
            "variables": [
                {
                    "code": "Region",
                    "text": " Area",
                    "values": ["03", "0301", "99", "a", "A"],
                    "valueTexts": ["Oslo", "oslo ", " 1 year", "Low", "High"],
                },
                {"code": "From", "text": "Place", "values": ["1"]},
                {"code": "To", "text": "Place", "values": ["1"]},
            ]
        },
    )


def test_expand_refuses_a_label_several_codes_share(shared_labels):
    """This function checks that an ambiguous label raises, naming its codes."""
    region = shared_labels.variable("Region")
    with pytest.raises(ValueError, match=r"'OSLO' names several values .*: 03, 0301"):
        expand(region, "OSLO", "t")
    assert expand(region, "Oslo", "t") == ["03"]
    assert expand(region, ["0301"], "t") == ["0301"]
    same = replace(region, value_labels=("Oslo", "Oslo", "x", "y", "z"))
    with pytest.raises(ValueError, match=r"'Oslo' names several values .*: 03, 0301"):
        expand(same, "Oslo", "t")


def test_expand_ignores_the_spaces_around_a_label(shared_labels):
    """This function checks that a padded label is found, stripped or copied as it is."""
    region = shared_labels.variable("Region")
    assert expand(region, "1 year", "t") == ["99"]
    assert expand(region, " 1 year", "t") == ["99"]


@pytest.fixture
def comma_labels():
    """This function returns a made-up variable whose labels hold commas."""
    meta = meta_from_v1(
        "t",
        {
            "variables": [
                {
                    "code": "Item",
                    "values": ["1", "2", "3", "4", "5", "6"],
                    "valueTexts": [
                        "Index",
                        "Annual change, %",
                        "1,2",
                        "Food",
                        "drink",
                        "Food, drink",
                    ],
                }
            ]
        },
    )
    return meta.variable("Item")


def test_expand_takes_a_label_with_a_comma(comma_labels):
    """This function checks that a label with a comma works as a string and in a list."""
    assert expand(comma_labels, "Annual change, %", "t") == ["2"]
    assert expand(comma_labels, " annual change, % ", "t") == ["2"]
    assert expand(comma_labels, ["Annual change, %", "Index"], "t") == ["1", "2"]
    with pytest.raises(ValueError, match="no value 'Annual change'"):
        expand(comma_labels, "Annual change, %,Index", "t")


def test_expand_reads_a_list_of_codes_before_a_label(comma_labels):
    """This function checks that codes and labels separated by commas still make a list."""
    assert expand(comma_labels, "1,2", "t") == ["1", "2"]
    assert expand(comma_labels, "4, 5,", "t") == ["4", "5"]
    assert expand(comma_labels, "Index,drink", "t") == ["1", "5"]
    assert expand(comma_labels, "2,Food", "t") == ["2", "4"]


def test_expand_refuses_a_label_that_is_also_a_list_of_labels(comma_labels):
    """This function checks that text with two readings raises, naming the codes of both."""
    with pytest.raises(ValueError, match=r"'Food, drink' .*\(6\).*\(4, 5\)\. Give the"):
        expand(comma_labels, "Food, drink", "t")
    assert expand(comma_labels, ["Food, drink"], "t") == ["6"]
    assert expand(comma_labels, ["Food", "drink"], "t") == ["4", "5"]


def test_expand_tells_codes_apart_by_case(shared_labels):
    """This function checks that a code written exactly wins over one in the other case."""
    region = shared_labels.variable("Region")
    assert expand(region, "a", "t") == ["a"]
    assert expand(region, "A", "t") == ["A"]


def test_variable_by_shared_or_padded_label(shared_labels):
    """This function checks that a variable label is stripped, and refused when two share it."""
    assert shared_labels.variable("area").code == "Region"
    with pytest.raises(ValueError, match=r"'Place' names several variables .*From, To"):
        shared_labels.variable("Place")


def test_resolve(statfin_meta):
    """This function checks that unselected mandatory variables are fully selected."""
    resolved = resolve(statfin_meta, {"time": "top(2)"})
    assert resolved["timeperiod_m"] == ["2026M09", "2026M10"]
    assert len(resolved["contentscode"]) == 11
    with pytest.raises(ValueError, match="is empty"):
        resolve(statfin_meta, {"time": "top(0)"})


@pytest.mark.parametrize("other", ["time", "month", "tid", "Tid "])
def test_resolve_refuses_a_variable_given_twice(scb_meta, other):
    """This function checks that one variable under two names raises instead of keeping the last."""
    with pytest.raises(ValueError, match=f"Tid of table TAB6596 .*'Tid' and '{other}'"):
        resolve(scb_meta, {"Tid": "2026M10", other: "2026M11"})


def test_resolve_eliminates_and_never_sends_nothing():
    """This function checks that optional variables are left out; with none chosen, time is selected."""
    meta = meta_from_v1(
        "t",
        {
            "variables": [
                {"code": "Region", "values": ["a", "b"], "elimination": True},
                {
                    "code": "Year",
                    "values": ["2023", "2024"],
                    "time": True,
                    "elimination": True,
                },
            ]
        },
    )
    assert resolve(meta, None) == {"Year": ["2023", "2024"]}
    assert resolve(meta, {"Region": "a"}) == {"Region": ["a"]}
    no_time = meta_from_v1(
        "t", {"variables": [{"code": "R", "values": ["a"], "elimination": True}]}
    )
    assert resolve(no_time, {}) == {"R": ["a"]}


def test_cells():
    """This function checks that the cell count is the product of the counts."""
    assert cells({"a": ["1", "2"], "b": ["x", "y", "z"]}) == 6
    assert cells({}) == 1


def test_chunk_fits():
    """This function checks that a query under the cap is one request."""
    query = {"a": ["1", "2"], "t": ["x", "y"]}
    assert chunk(query, 4) == [query]


def test_chunk_splits_time_first():
    """This function checks that the preferred variable is cut into as few pieces as fit."""
    query = {"c": ["1", "2"], "t": [str(y) for y in range(10)]}
    parts = chunk(query, 8, prefer="t")
    assert [p["t"] for p in parts] == [
        ["0", "1", "2", "3"],
        ["4", "5", "6", "7"],
        ["8", "9"],
    ]
    assert all(p["c"] == ["1", "2"] for p in parts)
    assert all(list(p) == ["c", "t"] for p in parts)


def test_chunk_splits_again_when_one_value_is_too_big():
    """This function checks that a split variable whose one value is over the cap is split further."""
    query = {"a": ["1", "2", "3"], "b": ["x", "y", "z"], "t": ["2023", "2024"]}
    parts = chunk(query, 2, prefer="t")
    assert all(cells(p) <= 2 for p in parts)
    covered = {(a, b, t) for p in parts for a in p["a"] for b in p["b"] for t in p["t"]}
    assert len(covered) == 18
    assert len(parts) == 12


def test_chunk_rejects_bad_cap():
    """This function checks that the cap must be positive."""
    with pytest.raises(ValueError, match="positive"):
        chunk({"a": ["1"]}, 0)


def test_parse_selection():
    """This function checks that command-line selections are split on ; and =."""
    assert parse_selection("Tid=top(3); ContentsCode=a,b;") == {
        "Tid": "top(3)",
        "ContentsCode": "a,b",
    }
    with pytest.raises(ValueError, match="variable=values"):
        parse_selection("Tid")


def test_parse_selection_refuses_a_variable_given_twice():
    """This function checks that a repeated variable raises and shows the form with a comma."""
    with pytest.raises(ValueError, match=r"Tid twice; write Tid=2026M10,2026M11 to"):
        parse_selection("Tid=2026M10;ContentsCode=a; Tid = 2026M11")
