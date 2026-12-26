"""
This module provides the command-line interface for the :mod:`pxweb` package, powered by python-fire.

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

from __future__ import annotations  # For postponed evaluation of annotations

import io  # For spotting text streams to switch to UTF-8
import json  # For printing the service configuration
import sys  # For the standard streams
from pathlib import Path  # For the output file path
from typing import TYPE_CHECKING, Any  # For type-only imports and Fire's values

import requests  # For the network errors reported as clean messages
from wrapkit.cli import run, set_parse_fns  # For running Fire and keeping codes as text
from wrapkit.http import RateLimitError  # For a refused request rate
from wrapkit.io import write_frame  # For writing the data by file extension
from wrapkit.log import configure_logging, package_logger  # For the CLI log handlers

from pxweb.client import PxWebClient, list_presets  # For the client and the presets
from pxweb.exceptions import PxWebError  # For the package errors reported
from pxweb.selection import parse_selection  # For the --select option's parser

if TYPE_CHECKING:
    import pandas as pd  # For the frame type hint

# The package logger (the client logs to it); the CLI attaches its handlers here.
_log = package_logger("pxweb")

# Marks the handlers the CLI installs, so reconfiguring replaces them.
_CLI_HANDLER_FLAG = "_pxweb_cli_handler"

# Boolean flags, pinned to True so a bare flag works in any position.
_BOOL_FLAGS = ("wide", "include_discontinued")

# Arguments kept as typed: Fire would read the table "0101" as a number and
# "a,b" as a tuple.
_TEXT_ARGS = ("table", "path", "query", "variable", "select", "database")


def _text(value: Any) -> str:
    """
    This function turns what Fire parsed back into text.

    Args:
        value: A string, or the tuple Fire makes of ``a,b``.

    Returns:
        The text; tuple items are joined with commas.
    """
    if isinstance(value, (tuple, list)):
        return ",".join(str(v) for v in value)
    return str(value)


def _csv(frame: pd.DataFrame) -> str:
    """
    This function renders a frame as CSV text.

    Args:
        frame: The frame.

    Returns:
        CSV with ISO dates, without a line end after the last row, which
        Fire's print adds. Lines end in a line feed only: Windows makes it
        CR LF when the output is redirected, and would make CR CR LF of the
        CR LF that pandas writes there.
    """
    text = frame.to_csv(index=False, date_format="%Y-%m-%d", lineterminator="\n")
    return text.removesuffix("\n")


class PxWebCLI:
    """This class queries a PxWeb statistical database from the command line."""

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
        """
        This method captures the options shared by every subcommand and sets up logging.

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
        """
        This method builds a client with the shared options.

        Returns:
            A new :class:`PxWebClient`.
        """
        options = dict(self._options)
        preset = options.pop("preset")
        return PxWebClient(preset, **options)

    @staticmethod
    def presets() -> str:
        """
        This method lists the presets.

        Returns:
            One CSV row per preset: base URL, API version, database, limits
            and licence.
        """
        return _csv(list_presets())

    def config(self) -> str:
        """
        This method shows the service's configuration (limits, languages).

        Returns:
            The configuration as JSON.
        """
        with self._client() as client:
            return json.dumps(client.config(), indent=2, ensure_ascii=False)

    def databases(self) -> str:
        """
        This method lists the databases of a v1 service.

        Returns:
            CSV: ``database``, ``label``.
        """
        with self._client() as client:
            return _csv(client.databases())

    def browse(self, path: str = "", include_discontinued: bool = False) -> str:
        """
        This method lists a folder: sub-folders and tables (v2: tables under a folder id).

        Args:
            path: The folder (``""`` for the top).
            include_discontinued: Also list the discontinued tables, which are
                left out otherwise (v2 only).

        Returns:
            CSV: ``id``, ``type``, ``label``, ``updated``, ``path`` (and
            ``discontinued`` with ``--include-discontinued``).
        """
        with self._client() as client:
            return _csv(
                client.browse(_text(path), include_discontinued=include_discontinued)
            )

    def search(
        self, query: str, limit: int = 100, include_discontinued: bool = False
    ) -> str:
        """
        This method searches the tables.

        Args:
            query: Words to look for.
            limit: Most tables shown.
            include_discontinued: Also list the discontinued tables, which are
                left out otherwise (v2 only).

        Returns:
            CSV: ``id``, ``type``, ``label``, ``updated``, ``path`` (and
            ``discontinued`` with ``--include-discontinued``).
        """
        with self._client() as client:
            return _csv(
                client.search(
                    _text(query),
                    limit=int(limit),
                    include_discontinued=include_discontinued,
                )
            )

    def variables(self, table: str) -> str:
        """
        This method describes a table's variables.

        Args:
            table: A v2 table id or a v1 table path.

        Returns:
            CSV: ``code``, ``label``, ``time``, ``elimination``, ``n_values``.
        """
        with self._client() as client:
            return _csv(client.variables(_text(table)))

    def values(self, table: str, variable: str) -> str:
        """
        This method lists one variable's values.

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
        """
        This method fetches a table's data.

        Args:
            table: A v2 table id or a v1 table path.
            select: ``variable=values`` pairs separated by ``;``, such as
                ``"Tid=top(12);ContentsCode=00000808"``, each variable once.
                Values are codes separated by commas, ``*``, a wildcard
                (``2024*``) or ``top(n)`` / ``bottom(n)``.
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
    """
    This function runs the CLI and returns the command's value.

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
    """
    This function writes UTF-8 to stdout and stderr when they are pipes or files.

    On Windows, Python writes to a pipe or a file in the ANSI code page, so
    Nordic letters (å, ä, ö, þ, ð) piped or redirected arrive garbled. An
    interactive console is left alone.
    """
    for stream in (sys.__stdout__, sys.__stderr__):
        if isinstance(stream, io.TextIOWrapper) and not stream.isatty():
            stream.reconfigure(encoding="utf-8")


def cli() -> None:
    """
    This function runs the ``pxweb`` console script (and ``python -m pxweb``).

    The console-script wrapper passes the entry point's value to
    ``sys.exit``, which would print a command's output again, to stderr, and
    exit 1; Fire has already printed it, so it is dropped here.
    """
    _utf8_pipes()
    main()
