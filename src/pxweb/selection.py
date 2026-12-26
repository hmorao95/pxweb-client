"""
This module handles table metadata, value selections and the splitting of big queries.

Both API versions describe a table as a list of variables, each with codes,
labels, a time flag and an elimination flag. :class:`TableMeta` holds that,
whichever version it came from. A selection is resolved against it locally,
so unknown codes fail before any data request, the cell count is known, and
a query over the service's cell cap is split into chunks that each fit.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import fnmatch  # For wildcard value selections
import math  # For the cell count product
import re  # For the top(n) and bottom(n) selections
from collections.abc import Mapping  # For telling a table's answer from a folder's
from dataclasses import dataclass, field  # For the frozen metadata records
from typing import TYPE_CHECKING, Any  # For type-only imports and JSON values

if TYPE_CHECKING:
    # For selection type hints
    from collections.abc import Callable, Iterable, Sequence

#: What a selection maps a variable to: a list of codes (or labels), one code
#: or label, a comma-separated string, ``"*"`` (all), a wildcard such as
#: ``"2024*"``, or ``"top(n)"`` / ``"bottom(n)"`` (the last or first ``n``
#: codes).
SelectionValue = str | int | list[str] | tuple[str, ...] | list[str | int]

_TOP = re.compile(r"^(top|bottom)\((\d+)\)$", re.IGNORECASE)
# A query of key=value pairs on the command line: "Tid=top(3);Region=01,03".
_PAIR_SEP = ";"


def _finder(codes: Iterable[str], labels: Iterable[str]) -> Callable[[str], list[int]]:
    """
    This function builds a lookup of names by code, then by label.

    A name written exactly like a code (or a label) wins over one that only
    matches without regard to case. Surrounding spaces are ignored: some
    services pad their labels.

    Args:
        codes: The codes.
        labels: The labels, in the same order.

    Returns:
        A function from a name to the positions it matches: none, one, or
        several when they share the label.
    """
    indexes: list[tuple[Callable[[str], str], dict[str, list[int]]]] = []
    for names in (list(codes), list(labels)):
        for spell in (str, str.casefold):
            index: dict[str, list[int]] = {}
            for i, name in enumerate(names):
                index.setdefault(spell(name.strip()), []).append(i)
            indexes.append((spell, index))

    def find(name: str) -> list[int]:
        """
        This function returns the positions a name matches.

        Args:
            name: A code or a label.

        Returns:
            The positions, in order.
        """
        for spell, index in indexes:
            if hits := index.get(spell(name.strip())):
                return hits
        return []

    return find


@dataclass(frozen=True)
class Variable:
    """
    This class describes one variable (dimension) of a table.

    Attributes:
        code: The variable's code, as the API spells it.
        label: Its label in the client's language.
        values: The value codes, in the table's order.
        value_labels: The value labels, in the same order.
        time: Whether this is the time variable.
        elimination: Whether the variable may be left out of a query (the
            service then sums it or drops it).
    """

    code: str
    label: str
    values: tuple[str, ...]
    value_labels: tuple[str, ...]
    time: bool = False
    elimination: bool = False


@dataclass(frozen=True)
class TableMeta:
    """
    This class holds a table's title and variables.

    Attributes:
        table: The table reference used to fetch it.
        title: The table's title.
        variables: The variables, in the table's order.
        raw: The decoded metadata answer.
    """

    table: str
    title: str
    variables: tuple[Variable, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False)

    def variable(self, name: str) -> Variable:
        """
        This method returns a variable by code or label (case and surrounding spaces ignored).

        ``"time"`` names the time variable.

        Args:
            name: A variable code, its label, or ``"time"``.

        Returns:
            The variable.

        Raises:
            ValueError: If the table has no such variable, or several share
                the label.
        """
        wanted = str(name)
        find = _finder(
            (v.code for v in self.variables), (v.label for v in self.variables)
        )
        hits = find(wanted)
        if len(hits) > 1:
            shared = ", ".join(self.variables[i].code for i in hits)
            msg = (
                f"{name!r} names several variables of table {self.table}: "
                f"{shared}. Give the code."
            )
            raise ValueError(msg)
        if hits:
            return self.variables[hits[0]]
        if wanted.strip().casefold() == "time":
            for var in self.variables:
                if var.time:
                    return var
        known = ", ".join(v.code for v in self.variables)
        msg = f"Table {self.table} has no variable {name!r}; it has {known}."
        raise ValueError(msg)


def meta_from_v1(table: str, payload: Mapping[str, Any]) -> TableMeta:
    """
    This function builds :class:`TableMeta` from a v1 table answer (a GET on the table).

    Args:
        table: The table reference.
        payload: ``{"title", "variables": [{"code", "text", "values",
            "valueTexts", "time"?, "elimination"?}]}``.

    Returns:
        The metadata.

    Raises:
        ValueError: If the answer has no variables.
    """
    # A folder answers with the list of what it holds, not with an object.
    variables = payload.get("variables") if isinstance(payload, Mapping) else None
    if not variables:
        msg = f"The metadata of {table} has no variables; is it a table?"
        raise ValueError(msg)
    out = []
    for var in variables:
        values = tuple(str(v) for v in var.get("values") or [])
        texts = tuple(str(t) for t in var.get("valueTexts") or values)
        out.append(
            Variable(
                code=str(var["code"]),
                label=str(var.get("text", var["code"])),
                values=values,
                value_labels=texts if len(texts) == len(values) else values,
                time=bool(var.get("time", False)),
                elimination=bool(var.get("elimination", False)),
            )
        )
    return TableMeta(table, str(payload.get("title", table)), tuple(out), payload)


def meta_from_v2(table: str, payload: Mapping[str, Any]) -> TableMeta:
    """
    This function builds :class:`TableMeta` from a v2 ``/metadata`` answer (JSON-stat 2.0).

    Args:
        table: The table id.
        payload: The JSON-stat 2.0 dataset with an empty ``value``.

    Returns:
        The metadata.

    Raises:
        ValueError: If the answer is not a JSON-stat dataset.
    """
    if "id" not in payload or "dimension" not in payload:
        msg = f"The metadata of {table} is not a JSON-stat 2.0 dataset."
        raise ValueError(msg)
    times = set((payload.get("role") or {}).get("time") or [])
    out = []
    for code in payload["id"]:
        body = payload["dimension"][code]
        category = body.get("category") or {}
        index = category.get("index") or {}
        if isinstance(index, dict):
            values = tuple(
                str(c) for c, _ in sorted(index.items(), key=lambda kv: int(kv[1]))
            )
        else:
            values = tuple(str(c) for c in index)
        labels = category.get("label") or {}
        out.append(
            Variable(
                code=str(code),
                label=str(body.get("label", code)),
                values=values,
                value_labels=tuple(str(labels.get(v, v)) for v in values),
                time=code in times,
                elimination=bool(
                    (body.get("extension") or {}).get("elimination", False)
                ),
            )
        )
    return TableMeta(table, str(payload.get("label", table)), tuple(out), payload)


def _split(
    text: str, var: Variable, find: Callable[[str], list[int]], table: str
) -> list[str]:
    """
    This function cuts a selection string at its commas, unless it is one value with commas.

    Codes come before labels, as everywhere: ``"1,5"`` is the codes 1 and 5
    even where another code has the label "1,5".

    Args:
        text: A code, a label, or several separated by commas.
        var: The variable.
        find: The lookup of its codes and labels.
        table: The table, for messages.

    Returns:
        The items.

    Raises:
        ValueError: If the text is one value and, cut at its commas, a list
            of other values too.
    """
    parts = [part for part in text.split(",") if part.strip()]
    whole = find(text) if "," in text else []
    codes = {code.strip().casefold() for code in var.values}
    if not whole or all(part.strip().casefold() in codes for part in parts):
        return parts
    listed = [find(part) for part in parts]
    if not all(listed):
        return [text]
    one = ", ".join(var.values[i] for i in whole)
    several = ", ".join(var.values[i] for hits in listed for i in hits)
    msg = (
        f"{text.strip()!r} is one value of variable {var.code} of table {table} "
        f"({one}) and also a list of values ({several}). Give the codes in brackets "
        "of the one you mean."
    )
    raise ValueError(msg)


def _items(
    value: SelectionValue, var: Variable, find: Callable[[str], list[int]], table: str
) -> list[str]:
    """
    This function turns a selection value into a list of items.

    Args:
        value: A list, a code or label, or a comma-separated string.
        var: The variable.
        find: The lookup of its codes and labels.
        table: The table, for messages.

    Returns:
        The items, stripped, empty ones dropped.
    """
    if isinstance(value, (list, tuple)):
        raw = [str(v) for v in value]
    else:
        text = str(value)
        # A top()/bottom() expression is one item, whatever it contains.
        raw = [text] if _TOP.match(text.strip()) else _split(text, var, find, table)
    return [item.strip() for item in raw if item.strip()]


def expand(var: Variable, value: SelectionValue, table: str) -> list[str]:
    """
    This function resolves a selection value to the variable's codes, in table order.

    Codes match without regard to case, and a value label works too, unless
    several codes share it.

    Args:
        var: The variable.
        value: Codes, ``"*"``, a wildcard, or ``top(n)`` / ``bottom(n)``.
        table: The table, for messages.

    Returns:
        The selected codes, each once, in the table's order.

    Raises:
        ValueError: If an item matches no value, or is the label of several
            codes, or a string with a comma is both one value and a list.
    """
    find = _finder(var.values, var.value_labels)
    picked: set[int] = set()
    for item in _items(value, var, find, table):
        if match := _TOP.match(item):
            n = int(match.group(2))
            # PxWeb's top(n) means the latest n periods: the last n codes.
            span = range(len(var.values))
            chosen = span[-n:] if match.group(1).lower() == "top" else span[:n]
            picked.update(chosen if n else [])
            continue
        if "*" in item or "?" in item:
            hits = [
                i
                for i, c in enumerate(var.values)
                if fnmatch.fnmatchcase(c.casefold(), item.casefold())
            ]
        else:
            hits = find(item)
            if len(hits) > 1:
                shared = ", ".join(var.values[i] for i in hits)
                msg = (
                    f"{item!r} names several values of variable {var.code} of "
                    f"table {table}: {shared}. Select by code."
                )
                raise ValueError(msg)
        if not hits:
            msg = f"Variable {var.code} of table {table} has no value {item!r}."
            raise ValueError(msg)
        picked.update(hits)
    return [var.values[i] for i in sorted(picked)]


def resolve(
    meta: TableMeta, selection: Mapping[str, SelectionValue] | None
) -> dict[str, list[str]]:
    """
    This function resolves a whole selection against a table's metadata.

    A variable left out is eliminated when the table allows it and fully
    selected otherwise. If that leaves nothing selected, the time variable
    (or the first variable) is fully selected, so the query is never empty.

    Args:
        meta: The table's metadata.
        selection: Variable (code, label or ``"time"``) to value.

    Returns:
        Variable code to selected codes, in the table's variable order.

    Raises:
        ValueError: If a variable or value is unknown, or a variable selects
            nothing or is given twice.
    """
    given: dict[str, list[str]] = {}
    names: dict[str, str] = {}
    for name, value in (selection or {}).items():
        var = meta.variable(name)
        if var.code in given:
            msg = (
                f"Variable {var.code} of table {meta.table} is selected twice, as "
                f"{names[var.code]!r} and {name!r}; give all its values under one "
                "name."
            )
            raise ValueError(msg)
        names[var.code] = name
        codes = expand(var, value, meta.table)
        if not codes:
            msg = f"The selection of {var.code} in table {meta.table} is empty."
            raise ValueError(msg)
        given[var.code] = codes
    out: dict[str, list[str]] = {}
    for var in meta.variables:
        if var.code in given:
            out[var.code] = given[var.code]
        elif not var.elimination:
            out[var.code] = list(var.values)
    if not out and meta.variables:
        first = next((v for v in meta.variables if v.time), meta.variables[0])
        out[first.code] = list(first.values)
    return out


def cells(selection: Mapping[str, Sequence[str]]) -> int:
    """
    This function returns the number of data cells a resolved selection asks for.

    Args:
        selection: Variable code to selected codes.

    Returns:
        The product of the counts (1 for an empty selection).
    """
    return math.prod(len(v) for v in selection.values())


def chunk(
    selection: Mapping[str, Sequence[str]],
    max_cells: int,
    prefer: str | None = None,
) -> list[dict[str, list[str]]]:
    """
    This function splits a resolved selection into queries of at most ``max_cells`` cells.

    The variable with the most values is split first (``prefer``, normally
    the time variable, when it has more than one value), into as few pieces
    as fit; if one value of it still makes too many cells, each piece is
    split again on the next variable.

    Args:
        selection: Variable code to selected codes.
        max_cells: The service's cell cap.
        prefer: A variable to split first.

    Returns:
        The queries, in order; their union is ``selection``.

    Raises:
        ValueError: If ``max_cells`` is not positive.
    """
    if max_cells < 1:
        msg = f"max_cells must be positive, got {max_cells}."
        raise ValueError(msg)
    base = {k: list(v) for k, v in selection.items()}
    if cells(base) <= max_cells:
        return [base]
    splittable = [k for k, v in base.items() if len(v) > 1]
    ordered = sorted(splittable, key=lambda k: (k != prefer, -len(base[k])))
    key = ordered[0]
    rest = cells(base) // len(base[key])
    size = max(1, max_cells // rest)
    out: list[dict[str, list[str]]] = []
    for start in range(0, len(base[key]), size):
        part = {**base, key: base[key][start : start + size]}
        if cells(part) <= max_cells:
            out.append(part)
        else:
            # One value of ``key`` is still too much: split on the others.
            fixed = {k: v for k, v in part.items() if k != key}
            out.extend({key: part[key], **sub} for sub in chunk(fixed, max_cells))
    return [{k: q[k] for k in base} for q in out]


def parse_selection(text: str) -> dict[str, str]:
    """
    This function parses a command-line selection such as ``"Tid=top(3);Region=01,03"``.

    Args:
        text: ``variable=values`` pairs separated by ``;``.

    Returns:
        Variable to its value text.

    Raises:
        ValueError: If a pair has no ``=``, or a variable is named twice.
    """
    out: dict[str, str] = {}
    for pair in str(text).split(_PAIR_SEP):
        if not pair.strip():
            continue
        name, sep, value = pair.partition("=")
        if not sep or not name.strip():
            msg = f"A selection pair must read variable=values, got {pair.strip()!r}."
            raise ValueError(msg)
        name, value = name.strip(), value.strip()
        if name in out:
            msg = (
                f"The selection names {name} twice; write "
                f"{name}={out[name]},{value} to ask for both."
            )
            raise ValueError(msg)
        out[name] = value
    return out
