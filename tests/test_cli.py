"""This module tests the ``pxweb`` command line, driven through ``main``."""

from __future__ import annotations  # For postponed evaluation of annotations

import csv  # For reading redirected output back
import io  # For a cp1252 text stream
import json  # For reading the printed configuration
import logging  # For checking the configured level

import pandas as pd  # For reading back the written file
import pytest  # For expected exits and fixtures
import responses  # For mocking the services
from responses import matchers  # For matching query parameters

import pxweb.cli as cli_module  # For patching the UTF-8 switch
from pxweb.cli import _text, cli, main  # For the command line under test
from tests.conftest import HAGSTOFA, SCB, STATFIN, add_json  # For mocked service URLs

SCB_META = f"{SCB}/tables/TAB6596/metadata"
SCB_DATA = f"{SCB}/tables/TAB6596/data"


def test_text():
    """This function checks that Fire's tuples are joined back into text."""
    assert _text(("a", 1)) == "a,1"
    assert _text(5) == "5"


def test_presets(capsys):
    """This function checks that the presets are printed as CSV."""
    main(["presets"])
    out = capsys.readouterr().out
    assert out.startswith("preset,label,api")
    assert "statfin" in out


@responses.activate
def test_config(capsys):
    """This function checks that config prints JSON."""
    add_json("GET", f"{SCB}/config", "scb_config")
    main(["config"])
    assert json.loads(capsys.readouterr().out)["maxDataCells"] == 150_000


@responses.activate
def test_databases_and_browse(capsys):
    """This function checks that databases and browse take the global options."""
    add_json("GET", f"{HAGSTOFA}/en/", "hagstofa_databases")
    main(["--preset", "iceland", "databases"])
    assert "Efnahagur" in capsys.readouterr().out
    add_json("GET", f"{STATFIN}/en/StatFin/khi/", "statfin_level_khi")
    main(["--preset", "statfin", "browse", "khi"])
    assert "khi/11xc.px" in capsys.readouterr().out


@responses.activate
def test_search(capsys):
    """This function checks that search prints the matching tables."""
    add_json("GET", f"{STATFIN}/en/StatFin", "statfin_search_consumer")
    main(["--preset", "statfin", "search", "consumer", "--limit", "1"])
    out = capsys.readouterr().out
    assert "ehi/12gd.px" in out
    assert "13rb" not in out


@responses.activate
def test_include_discontinued(capsys):
    """This function checks that the bare flag of browse and search asks for closed tables."""
    answer = {
        "tables": [{"id": "TAB1", "label": "Old index", "discontinued": True}],
        "page": {"totalPages": 1},
    }
    asked = matchers.query_param_matcher(
        {"includeDiscontinued": "true"}, strict_match=False
    )
    for _ in range(2):
        add_json("GET", f"{SCB}/tables", answer, match=[asked])
    main(["search", "--include-discontinued", "index"])
    assert "TAB1,table,Old index,,,True" in capsys.readouterr().out
    main(["browse", "--include-discontinued"])
    assert "TAB1,table,Old index,,,True" in capsys.readouterr().out


@responses.activate
def test_variables_and_values(capsys):
    """This function checks that variables and values describe a table."""
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    main(["variables", "TAB6596"])
    assert "ContentsCode,observations,False,False,4" in capsys.readouterr().out
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    main(["values", "TAB6596", "Tid"])
    assert "2026M11,2026M11" in capsys.readouterr().out


@responses.activate
def test_data_to_stdout_and_file(capsys, tmp_path):
    """This function checks that data prints CSV, or writes a file with --out."""
    for _ in range(2):
        add_json("GET", SCB_META, "scb_metadata_TAB6596")
        add_json("POST", SCB_DATA, "scb_data_TAB6596")
    main(
        [
            "data",
            "TAB6596",
            "--select",
            "ContentsCode=00000808,00000804;Tid=top(3)",
            "--wide",
        ]
    )
    out = capsys.readouterr().out
    assert (
        out.splitlines()[0] == 'date,period,Annual changes,"CPI, fixed index numbers"'
    )
    target = tmp_path / "cpi.parquet"
    main(["data", "TAB6596", "--select", "Tid=top(3)", "--out", str(target)])
    assert f"Wrote 6 rows to {target}" in capsys.readouterr().out
    assert pd.read_parquet(target).shape == (6, 7)


@pytest.mark.parametrize("wide", [False, True])
@responses.activate
def test_redirected_csv_ends_each_line_once(monkeypatch, wide):
    """This function checks that output redirected to a file on Windows has no blank lines."""
    add_json("GET", SCB_META, "scb_metadata_TAB6596")
    add_json("POST", SCB_DATA, "scb_data_TAB6596")
    raw = io.BytesIO()
    # As Windows opens a redirected stream: each line feed becomes CR LF.
    stream = io.TextIOWrapper(raw, encoding="utf-8", newline="\r\n")
    monkeypatch.setattr("sys.stdout", stream)
    shape = ["--wide"] if wide else []
    main(["data", "TAB6596", "--select", "Tid=top(3)", *shape])
    stream.flush()
    text = raw.getvalue().decode("utf-8")
    assert "\r\r\n" not in text
    rows = list(csv.reader(io.StringIO(text, newline="")))
    assert len(rows) == (4 if wide else 7)
    assert all(rows)
    assert text.endswith("\r\n")
    assert not text.endswith("\r\n\r\n")


@responses.activate
def test_errors_exit_1(capsys):
    """This function checks that a service error is one line on stderr and exit status 1."""
    add_json(
        "GET",
        f"{SCB}/tables/NOPE/metadata",
        {"title": "Non-existent table"},
        status=404,
    )
    with pytest.raises(SystemExit) as info:
        main(["variables", "NOPE"])
    assert info.value.code == 1
    assert "Error: PxWeb request to" in capsys.readouterr().err


def test_bad_selection_exits_1(capsys):
    """This function checks that a malformed --select is reported before any request."""
    with pytest.raises(SystemExit):
        main(["data", "TAB6596", "--select", "Tid"])
    assert "variable=values" in capsys.readouterr().err


@responses.activate
def test_folder_instead_of_table_exits_1(capsys):
    """This function checks that a folder given as a table is one line on stderr."""
    add_json("GET", f"{STATFIN}/en/StatFin/khi", "statfin_level_khi")
    with pytest.raises(SystemExit) as info:
        main(["--preset", "statfin", "variables", "khi"])
    assert info.value.code == 1
    err = capsys.readouterr().err
    assert err == "Error: The metadata of khi has no variables; is it a table?\n"


@responses.activate
def test_repeated_variable_exits_1(capsys):
    """This function checks that a variable repeated in --select is reported before any request."""
    with pytest.raises(SystemExit):
        main(["data", "TAB6596", "--select", "Tid=2026M10;Tid=2026M11"])
    assert "Tid=2026M10,2026M11" in capsys.readouterr().err
    assert len(responses.calls) == 0


@responses.activate
def test_logging_flags(tmp_path):
    """This function checks that --log-level and --log-file attach the CLI's handlers."""
    add_json("GET", f"{SCB}/config", "scb_config")
    log_file = tmp_path / "pxweb.log"
    main(["config", "--log-level", "debug", "--log-file", str(log_file)])
    assert "HTTP 200 for GET" in log_file.read_text("utf-8")
    assert logging.getLogger("pxweb").level == logging.DEBUG


def test_cli_returns_none(monkeypatch):
    """This function checks that the console-script entry point drops the command's value."""
    monkeypatch.setattr("sys.argv", ["pxweb", "presets"])
    monkeypatch.setattr(cli_module, "_utf8_pipes", lambda: None)
    assert cli() is None


def test_utf8_pipes(monkeypatch):
    """This function checks that redirected streams are switched to UTF-8; consoles are left alone."""
    out = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.__stdout__", out)
    monkeypatch.setattr("sys.__stderr__", None)
    cli_module._utf8_pipes()
    assert out.encoding == "utf-8"
