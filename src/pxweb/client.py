"""HTTP client for PxWeb statistical databases, API versions 1 and 2.

The public entry point is :class:`PxWebClient`. It speaks PxWebApi 2.0
(``/tables``, ``/tables/{id}/metadata``, ``/tables/{id}/data``) where a
service offers it and the version 1 API (``/api/v1/{lang}/{db}/...``: GET to
browse and read metadata, POST a query for data) otherwise, behind one set of
methods: browse and search tables, read their variables and values, and fetch
data as tidy or wide DataFrames, split into chunks that fit the service's
cell cap.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, overload
from urllib.parse import quote, urlsplit

import pandas as pd
import requests
from wrapkit.frames import as_polars as _to_polars
from wrapkit.http import RetryPolicy, Throttle, user_agent
from wrapkit.io import write_frame
from wrapkit.log import package_logger

from pxweb.exceptions import BotChallengeError, PxWebError, PxWebHTTPError
from pxweb.jsonstat import parse_jsonstat2, to_tidy, to_wide
from pxweb.presets import (
    API_VERSIONS,
    DEFAULT_MAX_CELLS,
    DEFAULT_RATE_LIMIT,
    PRESETS,
    get_preset,
)
from pxweb.selection import (
    cells,
    chunk,
    meta_from_v1,
    meta_from_v2,
    resolve,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from typing import Self

    import polars as pl

    from pxweb.presets import ApiVersion, Preset
    from pxweb.selection import SelectionValue, TableMeta

#: The distribution name, for the User-Agent and the polars install hint.
DIST = "pxweb-client"

#: Seconds before a request times out.
DEFAULT_TIMEOUT = 60.0

#: Most tables :meth:`PxWebClient.search` returns by default.
DEFAULT_SEARCH_LIMIT = 100

# Page size for v2 catalogue listings: big pages, few requests.
_PAGE_SIZE = 1000

# Retries for 429, 5xx and dropped connections; a numeric Retry-After is
# waited in full up to two minutes. Every attempt waits on the throttle.
RETRY_POLICY = RetryPolicy()

# Transport errors worth another try. An SSLError (a failed certificate check)
# is a ConnectionError too, but retrying cannot heal it.
_RETRY_ERRORS = (requests.ConnectionError, requests.Timeout)

# Words of a bot-challenge or block page.
_CHALLENGE_WORDS = ("captcha", "challenge", "cloudflare", "cf-ray", "are you a robot")

# The package logger; silent until an application or the CLI adds a handler.
# The services are public and keyless, so nothing needs redacting.
_log = package_logger("pxweb")

_HTTP_FORBIDDEN = 403


def _api_from_url(url: str) -> ApiVersion:
    """Guess the API version from a base URL's last segment.

    Args:
        url: A base URL such as ``https://host/api/v2``.

    Returns:
        ``"v2"`` when a path segment is ``v2`` (or ``pxwebapi/v2``), else
        ``"v1"``.
    """
    segments = [s.lower() for s in urlsplit(url).path.split("/") if s]
    return "v2" if "v2" in segments else "v1"


def list_presets() -> pd.DataFrame:
    """Return the presets as a table.

    Returns:
        One row per preset: ``preset``, ``label``, ``api``, ``base_url``,
        ``database``, ``languages``, ``rate_limit``, ``max_cells`` and
        ``licence``.
    """
    return pd.DataFrame(
        [
            {
                "preset": p.name,
                "label": p.label,
                "api": p.api,
                "base_url": p.base_url,
                "database": p.database,
                "languages": ",".join(p.languages),
                "rate_limit": p.rate_limit.describe(),
                "max_cells": p.max_cells,
                "licence": p.licence,
            }
            for p in PRESETS.values()
        ]
    )


class PxWebClient:
    """A typed client for one PxWeb service.

    Example:
        >>> with PxWebClient("scb") as scb:
        ...     scb.search("consumer price index")
        ...     scb.data("TAB6596", {"ContentsCode": "00000808", "Tid": "top(12)"})

    Any other PxWeb service works through ``base_url``::

        PxWebClient(base_url="https://pxdata.stat.fi/PxWeb/api/v1", database="StatFin")
    """

    def __init__(  # ruff: ignore[too-many-parameters] - keyword-only configuration
        self,
        preset: str | None = "scb",
        *,
        base_url: str | None = None,
        api: str | None = None,
        database: str | None = None,
        lang: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        session: requests.Session | None = None,
        requests_per_second: float | None = None,
        max_cells: int | None = None,
    ) -> None:
        """Configure the client.

        Args:
            preset: A preset key (``scb``, ``statfin``, ``hagstofa``,
                ``asub``, ``statgl``, ``ssb``) or alias (``sweden``,
                ``finland``, ...). Ignored when ``base_url`` is given, except
                that a ``base_url`` equal to a preset's uses its limits.
            base_url: The API root of another PxWeb service: up to
                ``/api/v2`` for PxWebApi 2.0, up to ``/api/v1`` for version 1.
            api: ``"v1"`` or ``"v2"``; guessed from ``base_url`` when omitted.
            database: The v1 database (``StatFin``); the preset's by
                default. Without one, v1 table paths start with the database.
            lang: The answer language; the preset's default, or ``en``.
            timeout: Seconds before a request times out.
            session: A :class:`requests.Session` to reuse; the client creates
                and closes its own otherwise.
            requests_per_second: A slower rate than the preset's limit.
                ``None`` or ``0`` means the limit itself; a faster rate
                raises ``wrapkit.http.RateLimitError``.
            max_cells: A lower cell cap per request than the preset's.

        Raises:
            ValueError: If the preset, the API version or ``max_cells`` is not
                valid.
        """
        # Imported here, not at the top: the package imports this module first.
        from pxweb import __version__

        chosen: Preset | None = None
        if base_url is None:
            if preset is None:
                msg = "Pass a preset or a base_url."
                raise ValueError(msg)
            chosen = get_preset(preset)
            root = chosen.base_url
        else:
            root = base_url.rstrip("/")
            chosen = next((p for p in PRESETS.values() if p.base_url == root), None)
        version = api or (chosen.api if chosen else _api_from_url(root))
        if version not in API_VERSIONS:
            msg = f"api must be 'v1' or 'v2', got {api!r}."
            raise ValueError(msg)
        if max_cells is not None and max_cells < 1:
            msg = f"max_cells must be positive, got {max_cells}."
            raise ValueError(msg)
        self.preset = chosen
        self.base_url = root
        self.api: ApiVersion = "v2" if version == "v2" else "v1"
        self.database = database or (chosen.database if chosen else None)
        self.lang = str(lang or (chosen.default_lang if chosen else "en")).lower()
        self.timeout = timeout
        self._max_cells = max_cells
        self._session = session or requests.Session()
        self._owns_session = session is None
        self.user_agent = user_agent(
            DIST, __version__, "https://github.com/hmorao95/pxweb-client"
        )
        self.rate_limit = chosen.rate_limit if chosen else DEFAULT_RATE_LIMIT
        self._throttle = Throttle(
            requests_per_second,
            _log,
            limit=self.rate_limit,
            key=urlsplit(root).netloc or root,
        )
        self._config: dict[str, Any] | None = None

    def __repr__(self) -> str:
        """Return a short description of the service.

        Returns:
            For example ``PxWebClient(api='v2', base_url='https://...', lang='en')``.
        """
        db = f", database={self.database!r}" if self.database else ""
        return (
            f"PxWebClient(api={self.api!r}, base_url={self.base_url!r}{db}, "
            f"lang={self.lang!r})"
        )

    def __enter__(self) -> Self:
        """Return ``self`` for use in a ``with`` block."""
        return self

    def __exit__(self, *_exc: object) -> None:
        """Close the session on leaving a ``with`` block."""
        self.close()

    def close(self) -> None:
        """Close the HTTP session if this client created it."""
        if self._owns_session:
            self._session.close()

    # -- HTTP --------------------------------------------------------------

    def _send(
        self,
        method: str,
        url: str,
        *,
        params: Sequence[tuple[str, str]] = (),
        body: Mapping[str, Any] | None = None,
    ) -> requests.Response:
        """Send one request, retrying transient failures.

        wrapkit's ``get_with_retries`` only GETs, and v1 data needs a POST,
        so this loop applies the same :data:`RETRY_POLICY` and throttle to
        both.

        Args:
            method: ``"GET"`` or ``"POST"``.
            url: The URL.
            params: Query parameters.
            body: A JSON body (POST).

        Returns:
            The final answer, whatever its status.

        Raises:
            requests.RequestException: A transport error, once the retries
                are used up or at once when it cannot heal.
        """
        attempts = RETRY_POLICY.max_retries + 1
        attempt = 1
        while True:
            self._throttle.wait()
            started = time.monotonic()
            try:
                resp = self._session.request(
                    method,
                    url,
                    params=list(params),
                    json=body,
                    headers={"User-Agent": self.user_agent},
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                if (
                    attempt >= attempts
                    or not isinstance(exc, _RETRY_ERRORS)
                    or isinstance(exc, requests.exceptions.SSLError)
                ):
                    raise
                reason = type(exc).__name__
                wait = RETRY_POLICY.wait(attempt)
            else:
                _log.debug(
                    "HTTP %s for %s %s in %.2fs",
                    resp.status_code,
                    method,
                    url,
                    time.monotonic() - started,
                )
                retry_after = resp.headers.get("Retry-After")
                if (
                    attempt >= attempts
                    or resp.status_code not in RETRY_POLICY.statuses
                    or RETRY_POLICY.gives_up(resp.status_code, retry_after)
                ):
                    return resp
                reason = f"HTTP {resp.status_code}"
                wait = RETRY_POLICY.wait(attempt, resp.status_code, retry_after)
            attempt += 1
            _log.warning(
                "%s for %s; retrying in %.1fs (attempt %d of %d)",
                reason,
                url,
                wait,
                attempt,
                attempts,
            )
            time.sleep(wait)

    def _json(
        self,
        method: str,
        url: str,
        *,
        params: Sequence[tuple[str, str]] = (),
        body: Mapping[str, Any] | None = None,
    ) -> Any:
        """Send a request and return its decoded JSON body.

        Args:
            method: ``"GET"`` or ``"POST"``.
            url: The URL.
            params: Query parameters.
            body: A JSON body (POST).

        Returns:
            The decoded JSON.

        Raises:
            BotChallengeError: If the service answers with a web page.
            PxWebHTTPError: If the service answers with an error status.
            PxWebError: If a success answer is not JSON.
        """  # ruff: ignore[extraneous-docstring-exception] - PxWebHTTPError is built by _http_error
        resp = self._send(method, url, params=params, body=body)
        text = resp.content.decode("utf-8-sig", errors="replace")
        if _is_challenge(resp, text):
            raise BotChallengeError(resp.url or url, resp.status_code)
        if not resp.ok:
            error = _http_error(resp, text, url)
            raise error
        try:
            return json.loads(text)
        except ValueError as exc:
            msg = f"{resp.url or url} answered with a body that is not JSON."
            raise PxWebError(msg) from exc

    # -- URLs --------------------------------------------------------------

    def _v1_url(self, path: str = "", *, database: bool = True) -> str:
        """Build a v1 URL under the language (and database).

        Args:
            path: A level or table path, ``/``-separated.
            database: Put the client's database before ``path``.

        Returns:
            The URL, with each path segment percent-encoded.
        """
        parts = [self.lang]
        if database and self.database:
            parts.append(self.database)
        parts.extend(s for s in str(path).strip("/").split("/") if s)
        return f"{self.base_url}/" + "/".join(quote(p, safe="") for p in parts)

    def _v2_url(self, *parts: str) -> str:
        """Build a v2 URL.

        Args:
            *parts: Path segments after the base URL.

        Returns:
            The URL, with each segment percent-encoded.
        """
        return "/".join([self.base_url, *(quote(p, safe="") for p in parts)])

    def _need(self, version: ApiVersion, what: str) -> None:
        """Refuse a call the client's API version does not offer.

        Args:
            version: The version the call needs.
            what: The call, for the message.

        Raises:
            PxWebError: If the client speaks the other version.
        """
        if self.api != version:
            msg = f"{what} needs PxWeb API {version}; this client uses {self.api}."
            raise PxWebError(msg)

    # -- service -----------------------------------------------------------

    def config(self) -> dict[str, Any]:
        """Return the service's configuration (limits, languages, formats).

        v2 answers ``/config`` (``maxDataCells``, ``maxCallsPerTimeWindow``,
        ``timeWindow``, ``license``, ...); v1 answers ``?config``
        (``maxValues``, ``maxCells``, ``maxCalls``, ``timeWindow``).

        Returns:
            The decoded configuration.
        """
        if self._config is None:
            # v1 takes a bare "?config", as the services document it.
            url = (
                self._v2_url("config")
                if self.api == "v2"
                else self._v1_url(database=False) + "/?config"
            )
            payload = self._json("GET", url)
            self._config = dict(payload)
        return self._config

    def cell_limit(self) -> int:
        """Return the most cells one data request asks for.

        The ``max_cells`` given to the client, else the preset's cap, else the
        service's configuration (one request, kept in memory for this
        client), else 100,000.

        Returns:
            The cap.
        """
        if self._max_cells is not None:
            return self._max_cells
        if self.preset is not None:
            return self.preset.max_cells
        cfg = self.config()
        for key in ("maxDataCells", "maxCells", "maxValues"):
            value = cfg.get(key)
            if isinstance(value, int) and value > 0:
                return value
        return DEFAULT_MAX_CELLS

    def databases(self) -> pd.DataFrame:
        """List the databases of a v1 service.

        Returns:
            Columns ``database`` and ``label``.
        """
        self._need("v1", "databases()")
        payload = self._json("GET", self._v1_url(database=False) + "/")
        return pd.DataFrame(
            {
                "database": pd.Series(
                    [str(d.get("dbid")) for d in payload], dtype="string"
                ),
                "label": pd.Series(
                    [str(d.get("text")) for d in payload], dtype="string"
                ),
            }
        )

    def browse(self, path: str = "") -> pd.DataFrame:
        """List a folder of the database.

        In v1, ``path`` is a level path such as ``"khi"`` (``""`` for the
        database's top level); pass a row's ``id`` back to go deeper. In v2,
        which has no folder endpoint, the whole table list is read and the
        tables under the folder id ``path`` (such as ``"PR0101"``; ``""`` for
        all) are returned.

        Args:
            path: The folder.

        Returns:
            Columns ``id`` (a folder path or a table reference for
            :meth:`metadata` and :meth:`data`), ``type`` (``folder`` or
            ``table``), ``label``, ``updated`` and ``path`` (the folders
            above).
        """
        if self.api == "v2":
            frame = self._v2_tables(None, None)
            if path:
                folder = str(path).strip("/").casefold()
                hits: list[bool] = [folder in ids for ids in frame["folders"].tolist()]
                frame = frame.loc[hits]
            return frame.drop(columns="folders").reset_index(drop=True)
        parent = str(path).strip("/")
        payload = self._json("GET", self._v1_url(parent) + "/")
        rows = [
            {
                "id": f"{parent}/{item['id']}" if parent else str(item["id"]),
                "type": "table" if item.get("type") == "t" else "folder",
                "label": str(item.get("text", "")),
                "updated": item.get("updated"),
                "path": parent,
            }
            for item in payload
        ]
        return _listing(rows)

    def search(self, query: str, *, limit: int = DEFAULT_SEARCH_LIMIT) -> pd.DataFrame:
        """Search the tables by words in their titles (and, in v2, more).

        Args:
            query: The words. v1 services match single words best.
            limit: Most tables returned.

        Returns:
            The same columns as :meth:`browse`; ``id`` goes to
            :meth:`metadata` and :meth:`data`.

        Raises:
            ValueError: If ``limit`` is not positive or a v1 client has no
                database.
        """
        if limit < 1:
            msg = f"limit must be positive, got {limit}."
            raise ValueError(msg)
        if self.api == "v2":
            return self._v2_tables(query, limit).drop(columns="folders")
        if not self.database:
            msg = "search() on a v1 service needs a database; pass database=..."
            raise ValueError(msg)
        # v1 searches at the database root, without a trailing slash.
        payload = self._json("GET", self._v1_url(), params=[("query", str(query))])
        rows = [
            {
                "id": "/".join(
                    s
                    for s in (*str(item.get("path", "")).split("/"), str(item["id"]))
                    if s
                ),
                "type": "table",
                "label": str(item.get("title", "")),
                "updated": item.get("published"),
                "path": str(item.get("path", "")).strip("/"),
            }
            for item in payload[:limit]
        ]
        return _listing(rows)

    def _v2_tables(self, query: str | None, limit: int | None) -> pd.DataFrame:
        """Page through v2 ``/tables``.

        Args:
            query: Search words, or ``None`` for every table.
            limit: Most tables, or ``None`` for all.

        Returns:
            The :meth:`browse` columns plus ``folders`` (the set of folder ids
            above each table, lower-cased).
        """
        rows: list[dict[str, Any]] = []
        page = 1
        size = min(limit, _PAGE_SIZE) if limit else _PAGE_SIZE
        while True:
            params = [
                ("lang", self.lang),
                ("pageSize", str(size)),
                ("pageNumber", str(page)),
            ]
            if query:
                params.append(("query", str(query)))
            payload = self._json("GET", self._v2_url("tables"), params=params)
            for item in payload.get("tables") or []:
                paths = item.get("paths") or [[]]
                rows.append(
                    {
                        "id": str(item["id"]),
                        "type": "table",
                        "label": str(item.get("label", "")),
                        "updated": item.get("updated"),
                        "path": "/".join(str(f.get("id")) for f in paths[0]),
                        "folders": {
                            str(f.get("id")).casefold()
                            for trail in paths
                            for f in trail
                        },
                    }
                )
            pages = int((payload.get("page") or {}).get("totalPages") or 1)
            if page >= pages or (limit is not None and len(rows) >= limit):
                break
            page += 1
        frame = _listing(rows[:limit] if limit else rows)
        frame["folders"] = [r["folders"] for r in (rows[:limit] if limit else rows)]
        return frame

    # -- metadata ----------------------------------------------------------

    def metadata(self, table: str) -> TableMeta:
        """Read a table's variables and values.

        Args:
            table: A v2 table id (``TAB6596``) or a v1 table path
                (``khi/11xs.px``, relative to the database).

        Returns:
            The table's :class:`~pxweb.selection.TableMeta`.
        """
        table = str(table).strip("/")
        if self.api == "v2":
            payload = self._json(
                "GET",
                self._v2_url("tables", table, "metadata"),
                params=[("lang", self.lang)],
            )
            return meta_from_v2(table, payload)
        return meta_from_v1(table, self._json("GET", self._v1_url(table)))

    def variables(self, table: str) -> pd.DataFrame:
        """Describe a table's variables.

        Args:
            table: The table (see :meth:`metadata`).

        Returns:
            Columns ``code``, ``label``, ``time``, ``elimination`` (may be
            left out of a query) and ``n_values``.
        """
        meta = self.metadata(table)
        return pd.DataFrame(
            {
                "code": [v.code for v in meta.variables],
                "label": [v.label for v in meta.variables],
                "time": [v.time for v in meta.variables],
                "elimination": [v.elimination for v in meta.variables],
                "n_values": [len(v.values) for v in meta.variables],
            }
        )

    def values(self, table: str, variable: str) -> pd.DataFrame:
        """List one variable's values.

        Args:
            table: The table (see :meth:`metadata`).
            variable: The variable's code, label, or ``"time"``.

        Returns:
            Columns ``code`` and ``label``, in the table's order.
        """
        var = self.metadata(table).variable(variable)
        return pd.DataFrame(
            {
                "code": pd.Series(var.values, dtype="string"),
                "label": pd.Series(var.value_labels, dtype="string"),
            }
        )

    # -- data --------------------------------------------------------------

    def queries(
        self,
        table: str,
        selection: Mapping[str, SelectionValue] | None = None,
        *,
        meta: TableMeta | None = None,
    ) -> list[dict[str, list[str]]]:
        """Resolve a selection and split it into requests within the cell cap.

        Args:
            table: The table (see :meth:`metadata`).
            selection: Variable to values (see :meth:`data`).
            meta: The table's metadata, if already read.

        Returns:
            One resolved selection (variable code to value codes) per request.
        """
        meta = meta or self.metadata(table)
        resolved = resolve(meta, selection)
        limit = self.cell_limit()
        time_var = next((v.code for v in meta.variables if v.time), None)
        parts = chunk(resolved, limit, prefer=time_var)
        if len(parts) > 1:
            _log.info(
                "Table %s: %d cells over the cap of %d; %d requests",
                meta.table,
                cells(resolved),
                limit,
                len(parts),
            )
        return parts

    def jsonstat(
        self,
        table: str,
        selection: Mapping[str, SelectionValue] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch a table's data as raw JSON-stat 2.0, one dataset per request.

        Args:
            table: The table (see :meth:`metadata`).
            selection: Variable to values (see :meth:`data`).

        Returns:
            The decoded datasets, one per chunk.
        """
        table = str(table).strip("/")
        meta = self.metadata(table)
        return [
            self._fetch(table, q) for q in self.queries(table, selection, meta=meta)
        ]

    def _fetch(self, table: str, query: Mapping[str, Sequence[str]]) -> dict[str, Any]:
        """Send one data query.

        Args:
            table: The table.
            query: Variable code to value codes.

        Returns:
            The JSON-stat 2.0 dataset.
        """
        if self.api == "v2":
            body: dict[str, Any] = {
                "selection": [
                    {"variableCode": code, "valueCodes": list(values)}
                    for code, values in query.items()
                ]
            }
            return dict(
                self._json(
                    "POST",
                    self._v2_url("tables", table, "data"),
                    params=[("lang", self.lang), ("outputFormat", "json-stat2")],
                    body=body,
                )
            )
        body = {
            "query": [
                {"code": code, "selection": {"filter": "item", "values": list(values)}}
                for code, values in query.items()
            ],
            "response": {"format": "json-stat2"},
        }
        return dict(self._json("POST", self._v1_url(table), body=body))

    @overload
    def data(
        self,
        table: str,
        selection: Mapping[str, SelectionValue] | None = ...,
        *,
        wide: bool = ...,
        as_polars: Literal[False] = ...,
    ) -> pd.DataFrame: ...

    @overload
    def data(
        self,
        table: str,
        selection: Mapping[str, SelectionValue] | None = ...,
        *,
        wide: bool = ...,
        as_polars: Literal[True],
    ) -> pl.DataFrame: ...

    def data(
        self,
        table: str,
        selection: Mapping[str, SelectionValue] | None = None,
        *,
        wide: bool = False,
        as_polars: bool = False,
    ) -> pd.DataFrame | pl.DataFrame:
        """Fetch a table's data as a tidy (or wide) DataFrame.

        The selection is checked against the table's metadata first (one
        request), so an unknown variable or value fails before any data
        request. A query over the cell cap is split into several requests,
        cut along the time variable first.

        Args:
            table: A v2 table id or a v1 table path (see :meth:`metadata`).
            selection: Variable (code, label or ``"time"``) to values: a list
                of codes (or labels), a comma-separated string, ``"*"`` for
                all, a wildcard such as ``"2024*"``, or ``"top(n)"`` /
                ``"bottom(n)"`` for the last or first ``n``. A variable left
                out is eliminated if the table allows it and fully selected
                otherwise.
            wide: Pivot to ``date``, ``period`` and one column per series.
            as_polars: Return a :class:`polars.DataFrame` (needs the
                ``polars`` extra).

        Returns:
            The tidy shape: ``date`` (first day of the period), ``period``
            (the time code), each other variable's codes and
            ``<code>_label`` labels, ``value``, ``unit`` and ``status`` (the
            service's symbol for a missing value). With ``wide=True``, one
            row per period.
        """
        frames = [parse_jsonstat2(p) for p in self.jsonstat(table, selection)]
        long = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
        long.attrs = dict(frames[0].attrs)
        frame = to_tidy(long)
        _log.info("Fetched %d cells of table %s", len(frame), table)
        if wide:
            frame = to_wide(frame)
        return _to_polars(frame, DIST) if as_polars else frame

    def save(
        self,
        path: str | Path,
        table: str,
        selection: Mapping[str, SelectionValue] | None = None,
        *,
        wide: bool = False,
    ) -> Path:
        """Fetch a table's data and write it to a file.

        Args:
            path: The destination; CSV, Excel (``.xlsx``), Parquet or JSON by
                extension.
            table: The table (see :meth:`metadata`).
            selection: Variable to values (see :meth:`data`).
            wide: Write the wide pivot.

        Returns:
            The path written.
        """
        frame = self.data(table, selection, wide=wide)
        written = write_frame(frame, Path(path))
        _log.info("Wrote %d rows to %s", len(frame), written)
        return written


def _listing(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """Build the browse and search frame.

    Args:
        rows: Dicts with ``id``, ``type``, ``label``, ``updated`` and ``path``.

    Returns:
        The frame, with ``updated`` as UTC timestamps.
    """
    columns = ("id", "type", "label", "updated", "path")
    frame = pd.DataFrame(rows, columns=list(columns))
    for col in ("id", "type", "label", "path"):
        frame[col] = frame[col].astype("string")
    frame["updated"] = pd.to_datetime(frame["updated"], utc=True, errors="coerce")
    return frame


def _is_challenge(resp: requests.Response, text: str) -> bool:
    """Tell whether an answer is a web page standing in for the API.

    A success answer in HTML is never the API's. An error answer in HTML is
    a challenge or block page when it says so (``captcha``, ``challenge``,
    Cloudflare); a short HTML error such as v1's ``Bad Request`` is not.

    Args:
        resp: The answer.
        text: Its decoded body.

    Returns:
        True for a challenge or block page.
    """
    kind = resp.headers.get("Content-Type", "").lower()
    head = text.lstrip()[:200].lower()
    html = "html" in kind or head.startswith(("<!doctype html", "<html"))
    if not html:
        return False
    if resp.ok:
        return True
    lowered = text.lower()
    return any(word in lowered for word in _CHALLENGE_WORDS)


def _http_error(resp: requests.Response, text: str, url: str) -> PxWebHTTPError:
    """Build the error for a refused request.

    v2 answers Problem JSON (``title``, ``detail``); v1 answers a short text
    or HTML page. A v1 403 is the cell cap (the client stays under it, so
    the service's cap must be lower than the client's).

    Args:
        resp: The answer.
        text: Its decoded body.
        url: The requested URL.

    Returns:
        The error to raise.
    """
    detail = ""
    try:
        problem = json.loads(text)
    except ValueError:
        problem = None
    if isinstance(problem, dict):
        parts = [str(problem[k]) for k in ("title", "detail") if problem.get(k)]
        detail = ": ".join(parts)
    elif text.strip() and "<" not in text[:1]:
        detail = " ".join(text.split())[:200]
    if resp.status_code == _HTTP_FORBIDDEN and not detail:
        detail = (
            "Forbidden; on a v1 service this is usually the cell cap: "
            "pass a lower max_cells"
        )
    return PxWebHTTPError(resp.status_code, resp.url or url, detail)
