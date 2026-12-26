"""
This module parses JSON-stat 2.0 and PxWeb period codes into the tidy and wide shapes.

Both PxWeb API versions answer data queries in JSON-stat 2.0 (``json-stat2``):
a dataset with ``id`` (the dimension order), ``size``, ``dimension`` (each
with ``category.index`` and ``category.label``), a flat row-major ``value``
array and an optional ``status`` map of symbols. :func:`parse_jsonstat2`
unpacks it into one row per cell with codes and labels; :func:`to_tidy` and
:func:`to_wide` give the shared tidy shape and a pivot.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import re  # For the period code patterns
from datetime import date  # For building period start dates
from itertools import product  # For the cells of every code combination
from typing import TYPE_CHECKING, Any  # For type-only imports and JSON values

import pandas as pd  # For the parsed, tidy and wide frames
from wrapkit.frames import empty_tidy, tidy_frame  # For the shared tidy shape

if TYPE_CHECKING:
    from collections.abc import (
        Callable,  # For the period builders' type
        Iterable,  # For the dimension ids type hint
        Mapping,  # For the JSON object type hints
        Sequence,  # For the ids and rows type hints
    )

#: Columns the long and tidy frames use themselves; a dimension with one of
#: these ids gets a ``_dim`` suffix.
RESERVED = ("date", "period", "value", "unit", "status")


def _split_year(match: re.Match[str]) -> date:
    """
    This function returns the first day of a split year such as ``2024/25``.

    Args:
        match: The first year in full, then two digits.

    Returns:
        1 January of the first year.

    Raises:
        ValueError: If the two digits are not those of the next year.
    """
    first = int(match[1])
    if int(match[2]) != (first + 1) % 100:
        msg = f"{match[0]} does not name two years in a row."
        raise ValueError(msg)
    return date(first, 1, 1)


# PxWeb time codes: 2024, 2024M03, 2024Q1 (or K1, SSB and SCB), 2024H1, 2024T2
# (termin, a third of a year), 2024W05 (or U05, SSB weeks, or V05, SCB weeks),
# 2024M03D15 (or 2024D0315, SCB days), and year spans such as 2015-2016,
# 2015/2016 or 2015/16 (the first year is used). Each pattern has a builder of
# the period's first day, which raises ValueError for an impossible date
# (2024M13, 2021W53). Two digits after a slash must be the next year's, and
# after a hyphen they are not read: 2011-12 could be December 2011.
_PERIODS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], date]], ...] = (
    (re.compile(r"^(\d{4})$"), lambda m: date(int(m[1]), 1, 1)),
    (re.compile(r"^(\d{4})\s*[-/]\s*\d{4}$"), lambda m: date(int(m[1]), 1, 1)),
    (re.compile(r"^(\d{4})/(\d{2})$"), _split_year),
    (
        re.compile(r"^(\d{4})M(\d{2})D(\d{2})$", re.IGNORECASE),
        lambda m: date(int(m[1]), int(m[2]), int(m[3])),
    ),
    (
        re.compile(r"^(\d{4})D(\d{2})(\d{2})$", re.IGNORECASE),
        lambda m: date(int(m[1]), int(m[2]), int(m[3])),
    ),
    (
        re.compile(r"^(\d{4})M(\d{1,2})$", re.IGNORECASE),
        lambda m: date(int(m[1]), int(m[2]), 1),
    ),
    (
        re.compile(r"^(\d{4})[QK]([1-4])$", re.IGNORECASE),
        lambda m: date(int(m[1]), (int(m[2]) - 1) * 3 + 1, 1),
    ),
    (
        re.compile(r"^(\d{4})H([12])$", re.IGNORECASE),
        lambda m: date(int(m[1]), (int(m[2]) - 1) * 6 + 1, 1),
    ),
    (
        re.compile(r"^(\d{4})T([1-3])$", re.IGNORECASE),
        lambda m: date(int(m[1]), (int(m[2]) - 1) * 4 + 1, 1),
    ),
    (
        re.compile(r"^(\d{4})[WUV](\d{1,2})$", re.IGNORECASE),
        lambda m: date.fromisocalendar(int(m[1]), int(m[2]), 1),
    ),
)


def period_date(code: str) -> pd.Timestamp | None:
    """
    This function returns the first day of the period a PxWeb time code names.

    Args:
        code: A time code such as ``2024``, ``2024M03``, ``2024Q1``,
            ``2024K1``, ``2024H2``, ``2024T1``, ``2024W05``, ``2024U05``,
            ``2024V05``, ``2024M03D15``, ``2024D0315``, ``2015-2016`` or
            ``2015/16``.

    Returns:
        The period's first day: the Monday of an ISO week, the day itself,
        1 January of the first year of a year span or split year. ``None``
        when the code is not a period this client knows, or could be read in
        two ways, such as ``2011-12`` (it is kept as text in ``period``).
    """
    text = str(code).strip()
    for pattern, build in _PERIODS:
        if match := pattern.match(text):
            try:
                return pd.Timestamp(build(match))
            except ValueError:
                return None
    return None


def _codes(dimension: Mapping[str, Any]) -> list[str]:
    """
    This function returns a dimension's category codes in their index order.

    ``category.index`` is an object of code to position, or a list of codes;
    a dimension with one category may give only ``label``.

    Args:
        dimension: One entry of the dataset's ``dimension``.

    Returns:
        The codes, ordered by position.
    """
    category = dimension.get("category") or {}
    index = category.get("index")
    if isinstance(index, list):
        return [str(c) for c in index]
    if isinstance(index, dict):
        return [str(c) for c, _ in sorted(index.items(), key=lambda kv: int(kv[1]))]
    return [str(c) for c in (category.get("label") or {})]


def time_dimension(payload: Mapping[str, Any]) -> str | None:
    """
    This function returns the id of the dataset's time dimension, if it names one.

    Args:
        payload: A JSON-stat 2.0 dataset.

    Returns:
        The first ``role.time`` id, or ``None``.
    """
    times = (payload.get("role") or {}).get("time") or []
    return str(times[0]) if times else None


def _metric_dimension(payload: Mapping[str, Any]) -> str | None:
    """
    This function returns the id of the dataset's metric (contents) dimension, if any.

    Args:
        payload: A JSON-stat 2.0 dataset.

    Returns:
        The first ``role.metric`` id, or the first dimension whose categories
        carry units, or ``None``.
    """
    metrics = (payload.get("role") or {}).get("metric") or []
    if metrics:
        return str(metrics[0])
    for dim, body in (payload.get("dimension") or {}).items():
        if (body.get("category") or {}).get("unit"):
            return str(dim)
    return None


def _flat(values: object, total: int) -> list[Any]:
    """
    This function returns the dataset's values as a flat list of ``total`` items.

    JSON-stat allows a dense array or a sparse object of flat index to value.

    Args:
        values: The dataset's ``value`` (or ``status``) member.
        total: The number of cells.

    Returns:
        One item per cell; ``None`` where nothing is given.

    Raises:
        ValueError: If a dense array has neither one item nor ``total``.
    """
    if isinstance(values, list):
        if len(values) == total:
            return list(values)
        if len(values) == 1:
            # A single status applies to every cell.
            return list(values) * total
        msg = f"JSON-stat value array has {len(values)} items, expected {total}."
        raise ValueError(msg)
    flat: list[Any] = [None] * total
    if isinstance(values, dict):
        for key, item in values.items():
            flat[int(key)] = item
    return flat


def column_names(dims: Iterable[str]) -> dict[str, str]:
    """
    This function maps dimension ids to column names that avoid the reserved columns.

    Args:
        dims: The dimension ids.

    Returns:
        Id to column name; ``value`` becomes ``value_dim``, and so on.
    """
    return {d: f"{d}_dim" if d.lower() in RESERVED else d for d in dims}


def parse_jsonstat2(payload: Mapping[str, Any]) -> pd.DataFrame:
    """
    This function unpacks a JSON-stat 2.0 dataset into one row per cell.

    Args:
        payload: The decoded dataset (``class: dataset``).

    Returns:
        One column per dimension (codes, named by the dimension id), one
        ``<id>_label`` column per dimension, then ``value`` (``float64``),
        ``status`` (the cell's symbol, such as ``..``, or ``<NA>``) and
        ``unit`` (the metric category's unit, or ``<NA>``). Rows follow the
        dataset's order.

    Raises:
        ValueError: If the payload is not a JSON-stat 2.0 dataset.
    """
    if payload.get("class") != "dataset" or "id" not in payload:
        msg = "The answer is not a JSON-stat 2.0 dataset."
        raise ValueError(msg)
    ids = [str(d) for d in payload["id"]]
    dimensions = payload.get("dimension") or {}
    codes = [_codes(dimensions[d]) for d in ids]
    total = 1
    for dim_codes in codes:
        total *= len(dim_codes)
    names = column_names(ids)
    rows = list(product(*codes)) if total else []
    columns: dict[str, Any] = {}
    for position, dim in enumerate(ids):
        labels = (dimensions[dim].get("category") or {}).get("label") or {}
        column = [row[position] for row in rows]
        columns[names[dim]] = pd.Series(column, dtype="string")
        columns[f"{names[dim]}_label"] = pd.Series(
            [str(labels.get(c, c)) for c in column], dtype="string"
        )
    values = _flat(payload.get("value"), total)
    columns["value"] = pd.to_numeric(pd.Series(values, dtype="object"), errors="coerce")
    statuses = _flat(payload.get("status"), total)
    columns["status"] = pd.Series(statuses, dtype="object").astype("string")
    columns["unit"] = _units(payload, ids, rows)
    frame = pd.DataFrame(columns)
    frame["value"] = frame["value"].astype("float64")
    frame.attrs["time"] = time_dimension(payload)
    frame.attrs["dimensions"] = ids
    frame.attrs["label"] = payload.get("label")
    frame.attrs["source"] = payload.get("source")
    return frame


def _units(
    payload: Mapping[str, Any], ids: Sequence[str], rows: Sequence[tuple[str, ...]]
) -> pd.Series:
    """
    This function returns each cell's unit, from the metric dimension's ``category.unit``.

    Spaces around it are dropped: Statistics Sweden pads some units with
    non-breaking spaces.

    Args:
        payload: The dataset.
        ids: The dimension ids, in order.
        rows: The code tuples, one per cell.

    Returns:
        A ``string`` series; ``<NA>`` where no unit is given.
    """
    metric = _metric_dimension(payload)
    if metric is None or metric not in ids:
        return pd.Series([pd.NA] * len(rows), dtype="string")
    units = ((payload["dimension"][metric].get("category") or {}).get("unit")) or {}
    position = list(ids).index(metric)
    out: list[str | None] = []
    for row in rows:
        unit = units.get(row[position]) or {}
        base = unit.get("base") if isinstance(unit, dict) else None
        out.append((str(base).strip() or None) if base is not None else None)
    return pd.Series(out, dtype="string")


def to_tidy(long: pd.DataFrame) -> pd.DataFrame:
    """
    This function reshapes a parsed dataset into the tidy shape.

    Args:
        long: A frame from :func:`parse_jsonstat2` (several may be
            concatenated; their ``attrs`` must agree).

    Returns:
        ``date`` (the period's first day, ``NaT`` when the time code is not
        a known period or the table has no time dimension), ``period`` (the
        time code), then each other dimension's code and ``<id>_label``
        columns, ``value``, ``unit`` and ``status``. Sorted by the dimensions,
        then ``date``.
    """
    ids: list[str] = list(long.attrs.get("dimensions") or [])
    time = long.attrs.get("time")
    names = column_names(ids)
    dims = ["period"]
    for dim in ids:
        if dim != time:
            dims.extend([names[dim], f"{names[dim]}_label"])
    if long.empty:
        frame = empty_tidy(dims)
        frame["status"] = pd.Series(dtype="string")
        return frame
    work = long.copy()
    if time is not None:
        work["period"] = work[names[time]].astype("string")
        dates = [period_date(c) for c in work["period"]]
    else:
        work["period"] = pd.Series(pd.NA, index=work.index, dtype="string")
        dates = [None] * len(work)
    work["date"] = pd.to_datetime(pd.Series(dates, index=work.index, dtype="object"))
    for col in dims:
        work[col] = work[col].astype("string")
    # Sorted here the way tidy_frame sorts (stably), so its sort keeps this
    # order and the symbols, which it drops, can be put back row for row.
    work = work.sort_values([*dims, "date"], kind="stable").reset_index(drop=True)
    tidy = tidy_frame(work, dims)
    tidy["status"] = work["status"].astype("string")
    return tidy


def to_wide(tidy: pd.DataFrame) -> pd.DataFrame:
    """
    This function pivots a tidy frame to ``date``, ``period`` and one column per series.

    A series is a combination of the non-time dimensions; its column is named
    by their labels joined with ``" | "``, or by their codes when two series
    share the same labels.

    Args:
        tidy: A frame from :func:`to_tidy`.

    Returns:
        One row per period, ordered by date then period.
    """
    labels = [c for c in tidy.columns if c.endswith("_label")]
    codes = [c.removesuffix("_label") for c in labels]
    if tidy.empty:
        return pd.DataFrame(
            {
                "date": pd.Series(dtype="datetime64[ns]"),
                "period": pd.Series(dtype="string"),
            }
        )
    work = tidy.copy()
    if labels:
        by_label = work[labels].astype(str).agg(" | ".join, axis=1)
        by_code = work[codes].astype(str).agg(" | ".join, axis=1)
        clash = by_code.groupby(by_label).nunique().gt(1).any()
        work["series"] = by_code if clash else by_label
    else:
        work["series"] = "value"
    work["key"] = work["period"].fillna("")
    series = list(dict.fromkeys(work["series"]))
    values = work.pivot_table(
        index="key", columns="series", values="value", aggfunc="first", sort=False
    ).reindex(columns=series)
    periods = work.drop_duplicates("key").set_index("key")
    wide = pd.DataFrame(
        {
            "date": periods["date"],
            "period": periods["period"].astype("string"),
        }
    ).join(values)
    wide.columns.name = None
    return wide.sort_values(["date", "period"], kind="stable").reset_index(drop=True)
