"""Command-line interface for the :mod:`pxweb` package, powered by python-fire.

`Fire <https://github.com/google/python-fire>`_ turns :class:`PxWebCLI` into
a CLI: each public method is a subcommand. ``--preset``, ``--base-url``,
``--api``, ``--database``, ``--lang``, ``--max-cells``,
``--requests-per-second``, ``--log-level`` and ``--log-file`` are shared by
every subcommand.

Examples:
    The presets, and a search of Statistics Sweden's tables::

        pxweb presets
        pxweb search "consumer price index"

    Browse Statistics Finland's StatFin, then read a table's variables::

        pxweb --preset statfin browse khi
        pxweb --preset statfin variables khi/11xs.px

    Data as tidy CSV on stdout, a wide pivot, or a file::

        pxweb data TAB6596 --select "ContentsCode=00000808;Tid=top(12)"
        pxweb --preset statfin data khi/11xs.px --select "time=2026*" --wide
        pxweb data TAB6596 --select "Tid=2025*" --out cpi.xlsx

    Any other PxWeb service::

        pxweb --base-url https://px.hagstofa.is/pxen/api/v1 databases
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests
from wrapkit.cli import run, set_parse_fns
from wrapkit.http import RateLimitError
from wrapkit.io import write_frame
from wrapkit.log import configure_logging, package_logger

from pxweb.client import PxWebClient, list_presets
from pxweb.exceptions import PxWebError
from pxweb.selection import parse_selection

if TYPE_CHECKING:
    import pandas as pd

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("pxweb")

# Marks the handlers the CLI installs, so reconfiguring replaces them.
_CLI_HANDLER_FLAG = "_pxweb_cli_handler"

# Boolean flags, pinned to True so a bare flag works in any position.
_BOOL_FLAGS = ("wide",)

# Arguments kept as typed: Fire would read the table "0101" as a number and
# "a,b" as a tuple.
_TEXT_ARGS = ("table", "path", "query", "variable", "select", "database")


def _text(value: Any) -> str:
    """Turn what Fire parsed back into text.

    Args:
        value: A string, or the tuple Fire makes of ``a,b``.

    Returns:
        The text; tuple items are joined with commas.
    """
    if isinstance(value, (tuple, list)):
        return ",".join(str(v) for v in value)
    return str(value)


def _csv(frame: pd.DataFrame) -> str:
    """Render a frame as CSV text.

    Args:
        frame: The frame.

    Returns:
        CSV with ISO dates.
    """
    return frame.to_csv(index=False, date_format="%Y-%m-%d")


class PxWebCLI:
    """Query a PxWeb statistical database from the command line."""

    def __init__(  # ruff: ignore[too-many-parameters] - one flag per option
        self,
        *,
        preset: str = "scb",
        base_url: str | None = None,
        api: str | None = None,
        database: str | None = None,
        lang: str | None = None,
        max_cells: int | None = None,
        requests_per_second: float | None = None,
        log_level: str = "WARNING",
        log_file: str | None = None,
    ) -> None:
        """Capture the options shared by every subcommand and set up logging.

        Args:
            preset: ``scb`` (default), ``statfin``, ``hagstofa``, ``asub``,
                ``statgl`` or ``ssb`` (or a country name).
            base_url: The API root of another PxWeb service.
            api: ``v1`` or ``v2`` for ``--base-url`` (guessed otherwise).
            database: The v1 database.
            lang: The answer language.
            max_cells: A lower cell cap per request.
            requests_per_second: A slower request rate than the limit.
            log_level: Console log threshold (``DEBUG``, ``INFO``, ``WARNING``,
                ``ERROR``); logs go to stderr.
            log_file: Append a full DEBUG log to this file.
        """
        configure_logging(
            _log, log_level, str(log_file) if log_file else None, flag=_CLI_HANDLER_FLAG
        )
        self._options: dict[str, Any] = {
            "preset": str(preset),
            "base_url": base_url,
            "api": api,
            "database": _text(database) if database is not None else None,
            "lang": lang,
            "max_cells": max_cells,
            "requests_per_second": requests_per_second,
        }

    def _client(self) -> PxWebClient:
        """Build a client with the shared options.

        Returns:
            A new :class:`PxWebClient`.
        """
        options = dict(self._options)
        preset = options.pop("preset")
        return PxWebClient(preset, **options)

    @staticmethod
    def presets() -> str:
        """List the presets.

        Returns:
            One CSV row per preset: base URL, API version, database, limits
            and licence.
        """
        return _csv(list_presets())

    def config(self) -> str:
        """Show the service's configuration (limits, languages).

        Returns:
            The configuration as JSON.
        """
        with self._client() as client:
            return json.dumps(client.config(), indent=2, ensure_ascii=False)

    def databases(self) -> str:
        """List the databases of a v1 service.

        Returns:
            CSV: ``database``, ``label``.
        """
        with self._client() as client:
            return _csv(client.databases())

    def browse(self, path: str = "") -> str:
        """List a folder: sub-folders and tables (v2: tables under a folder id).

        Args:
            path: The folder (``""`` for the top).

        Returns:
            CSV: ``id``, ``type``, ``label``, ``updated``, ``path``.
        """
        with self._client() as client:
            return _csv(client.browse(_text(path)))

    def search(self, query: str, limit: int = 100) -> str:
        """Search the tables.

        Args:
            query: Words to look for.
            limit: Most tables shown.

        Returns:
            CSV: ``id``, ``type``, ``label``, ``updated``, ``path``.
        """
        with self._client() as client:
            return _csv(client.search(_text(query), limit=int(limit)))

    def variables(self, table: str) -> str:
        """Describe a table's variables.

        Args:
            table: A v2 table id or a v1 table path.

        Returns:
            CSV: ``code``, ``label``, ``time``, ``elimination``, ``n_values``.
        """
        with self._client() as client:
            return _csv(client.variables(_text(table)))

    def values(self, table: str, variable: str) -> str:
        """List one variable's values.

        Args:
            table: A v2 table id or a v1 table path.
            variable: The variable's code, label or ``time``.

        Returns:
            CSV: ``code``, ``label``.
        """
        with self._client() as client:
            return _csv(client.values(_text(table), _text(variable)))

    def data(
        self,
        table: str,
        select: str | None = None,
        wide: bool = False,
        out: str | None = None,
    ) -> str:
        """Fetch a table's data.

        Args:
            table: A v2 table id or a v1 table path.
            select: ``variable=values`` pairs separated by ``;``, such as
                ``"Tid=top(12);ContentsCode=00000808"``. Values are codes
                separated by commas, ``*``, a wildcard (``2024*``) or
                ``top(n)`` / ``bottom(n)``.
            wide: One column per series.
            out: Write to this file (CSV, ``.xlsx``, ``.parquet`` or
                ``.json``) instead of printing.

        Returns:
            The data as CSV, or a line naming the file written.
        """
        selection = parse_selection(_text(select)) if select is not None else None
        with self._client() as client:
            frame = client.data(_text(table), selection, wide=wide)
        if out is None:
            return _csv(frame)
        path = write_frame(frame, Path(str(out)))
        return f"Wrote {len(frame)} rows to {path}"


set_parse_fns(PxWebCLI, dict.fromkeys(_TEXT_ARGS, str))


def main(argv: list[str] | None = None) -> Any:
    """Run the CLI and return the command's value.

    Args:
        argv: Arguments without the program name; ``sys.argv[1:]`` if
            ``None``.

    Returns:
        What the command returned (Fire has printed it).

    Raises:
        SystemExit: With code 1 after a one-line message for an expected
            error (a service error, a network failure, a bad argument).
    """  # ruff: ignore[extraneous-docstring-exception] - raised by wrapkit's run
    return run(
        PxWebCLI,
        name="pxweb",
        logger=_log,
        expected=(
            PxWebError,
            ValueError,
            RateLimitError,
            requests.RequestException,
            OSError,
        ),
        argv=argv,
        bool_flags=_BOOL_FLAGS,
    )


def _utf8_pipes() -> None:
    """Write UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page, so
    Nordic letters (å, ä, ö, þ, ð) piped or redirected arrive garbled. An
    interactive console is left alone.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """Run the ``pxweb`` console script (and ``python -m pxweb``).

    The console-script wrapper passes the entry point's value to
    ``sys.exit``, which would print a command's output again, to stderr, and
    exit 1; Fire has already printed it, so it is dropped here.
    """
    _utf8_pipes()
    main()


if __name__ == "__main__":
    cli()
