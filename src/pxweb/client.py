"""
This module is the HTTP client for PxWeb statistical databases, API versions 1 and 2.

The public entry point is :class:`PxWebClient`. It speaks PxWebApi 2.0
(``/tables``, ``/tables/{id}/metadata``, ``/tables/{id}/data``) where a
service offers it and the version 1 API (``/api/v1/{lang}/{db}/...``: GET to
browse and read metadata, POST a query for data) otherwise, behind one set of
methods: browse and search tables, read their variables and values, and fetch
data as tidy or wide DataFrames, split into chunks that fit the service's
cell cap.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import json  # For decoding the answers
from pathlib import Path  # For the output file path
from typing import (
    TYPE_CHECKING,  # For imports needed only by the type checker
    Any,  # For the JSON values
    Literal,  # For the as_polars overload flags
    overload,  # For the pandas or polars return overloads
    override,  # For marking the BaseClient hooks
)
from urllib.parse import quote, urlsplit  # For URL path quoting and the host

import pandas as pd  # For the listing and data frames
import requests  # For the transport errors that are retried
from wrapkit.client import BaseClient  # For the shared HTTP client base
from wrapkit.frames import as_polars as _to_polars  # For converting results to polars
from wrapkit.http import RetryPolicy, user_agent  # For the retry rules and User-Agent
from wrapkit.io import write_frame  # For writing data to files
from wrapkit.log import package_logger  # For the package logger

from pxweb.exceptions import (
    BotChallengeError,  # For refusing a web page answer
    PxWebError,  # For the package's base error
    PxWebHTTPError,  # For refused requests
)
from pxweb.jsonstat import parse_jsonstat2, to_tidy, to_wide  # For the data shapes
from pxweb.presets import (
    API_VERSIONS,  # For checking the api argument
    DEFAULT_MAX_CELLS,  # For the fallback cell cap
    DEFAULT_RATE_LIMIT,  # For the limit of a service without a preset
    PRESETS,  # For the preset table
    get_preset,  # For looking up a preset
)
from pxweb.selection import (
    cells,  # For logging the cells a query asks for
    chunk,  # For splitting big queries
    meta_from_v1,  # For reading v1 table metadata
    meta_from_v2,  # For reading v2 table metadata
    resolve,  # For resolving a selection
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence  # For body and parameter type hints

    import polars as pl  # For the polars return type hints
    from wrapkit.http import (
        GiveUpEvent,  # For the give-up hook's type hint
        RateLimit,  # For the rate_limit type hint
        RetryEvent,  # For the retry hook's type hint
    )

    from pxweb.presets import ApiVersion, Preset  # For version and preset type hints
    from pxweb.selection import SelectionValue, TableMeta  # For selection type hints

#: The distribution name, for the User-Agent and the polars install hint.
DIST = "pxweb-api-client"

#: Seconds before a request times out.
DEFAULT_TIMEOUT = 60.0

#: Most tables :meth:`PxWebClient.search` returns by default.
DEFAULT_SEARCH_LIMIT = 100

# Page size for v2 catalogue listings: big pages, few requests.
_PAGE_SIZE = 1000


# Retries for 429, 5xx, dropped connections and timeouts; a numeric
# Retry-After is waited in full up to two minutes. Every attempt waits on the
# throttle. A broken chunked answer (ChunkedEncodingError) and any SSL error
# are raised at once: an SSLError (a failed certificate check, say) is a
# ConnectionError too, but retrying cannot heal it.
RETRY_POLICY = RetryPolicy(
    transport_errors=(requests.ConnectionError, requests.Timeout),
    transport_exclude=(requests.exceptions.SSLError,),
)

# Words of a bot-challenge or block page.
_CHALLENGE_WORDS = ("captcha", "challenge", "cloudflare", "cf-ray", "are you a robot")

# The package logger; silent until an application or the CLI adds a handler.
# The services are public and keyless, so nothing needs redacting.
_log = package_logger("pxweb")

_HTTP_FORBIDDEN = 403


def _api_from_url(url: str) -> ApiVersion:
    """
    This function guesses the API version from a base URL's last segment.

    Args:
        url: A base URL such as ``https://host/api/v2``.

    Returns:
        ``"v2"`` when a path segment is ``v2`` (or ``pxwebapi/v2``), else
        ``"v1"``.
    """
    segments = [s.lower() for s in urlsplit(url).path.split("/") if s]
    return "v2" if "v2" in segments else "v1"


def _label_url(label: str) -> str:
    """
    This function returns the URL of a request label.

    Args:
        label: ``"<METHOD> <URL>"``, as :meth:`PxWebClient._json` names a
            request.

    Returns:
        The URL.
    """
    return label.partition(" ")[2]


def list_presets() -> pd.DataFrame:
    """
    This function returns the presets as a table.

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


class PxWebClient(BaseClient):
    """
    This class is a typed client for one PxWeb service.

    The session, User-Agent, timeout, throttle and retries come from
    :class:`wrapkit.client.BaseClient`.

    Example:
        >>> with PxWebClient("scb") as scb:
        ...     scb.search("consumer price index")
        ...     scb.data("TAB6596", {"ContentsCode": "00000808", "Tid": "top(12)"})

    Any other PxWeb service works through ``base_url``::

        PxWebClient(base_url="https://pxdata.stat.fi/PxWeb/api/v1", database="StatFin")
    """

    distribution = DIST
    project_url = "https://github.com/hmorao95/pxweb-client"
    default_timeout = DEFAULT_TIMEOUT
    retry_policy = RETRY_POLICY
    logger = _log
    error_class = PxWebError
    # The client's User-Agent is sent on every request, through a caller's
    # session too.
    force_user_agent = True
    # The limit the throttle keeps to: the preset's, set per instance in
    # __init__, or DEFAULT_RATE_LIMIT for another service. Never None here,
    # unlike on BaseClient, so the attribute keeps its type.
    rate_limit: RateLimit = DEFAULT_RATE_LIMIT  # ty: ignore[incompatible-mutable-override] - every PxWebClient has a limit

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
        """
        This method configures the client.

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
        self.api: ApiVersion = "v2" if version == "v2" else "v1"
        self.database = database or (chosen.database if chosen else None)
        self.lang = str(lang or (chosen.default_lang if chosen else "en")).lower()
        self._max_cells = max_cells
        self.rate_limit = chosen.rate_limit if chosen else DEFAULT_RATE_LIMIT
        super().__init__(
            base_url=root,
            timeout=timeout,
            session=session,
            requests_per_second=requests_per_second,
        )
        self._config: dict[str, Any] | None = None

    # -- BaseClient hooks ----------------------------------------------------

    @override
    def _user_agent(self) -> str:
        """
        This method returns the User-Agent, naming the package's ``__version__``.

        Returns:
            wrapkit's browser-like User-Agent for ``pxweb-api-client``.
        """
        # Imported here, not at the top: the package imports this module first.
        from pxweb import __version__  # For the version in the User-Agent

        return user_agent(DIST, __version__, self.project_url)

    @override
    def _repr_fields(self) -> dict[str, object]:
        """
        This method returns what ``repr`` shows: the API version, URL, database and language.

        Returns:
            ``api``, ``base_url``, ``database`` (when set) and ``lang``, for
            example ``PxWebClient(api='v2', base_url='https://...', lang='en')``.
        """
        fields: dict[str, object] = {"api": self.api, "base_url": self.base_url}
        if self.database:
            fields["database"] = self.database
        fields["lang"] = self.lang
        return fields

    @override
    def _throttle_key(self) -> str:
        """
        This method returns the key the throttle shares its history under.

        Returns:
            The base URL's network location (host and port), so every client
            of one service shares one budget; the whole base URL when it has
            none.
        """
        return urlsplit(self.base_url).netloc or self.base_url

    @override
    def _announce(
        self,
        method: str,
        label: str,
        pairs: list[tuple[str, Any]],
        body: object = None,
    ) -> None:
        """
        This method logs nothing before a request.

        Each answer is logged at DEBUG instead, with the method, URL, status
        and time (wrapkit's ``HTTP <status> for <METHOD> <URL> in <s>s``).

        Args:
            method: The HTTP method.
            label: The request's name.
            pairs: Its query parameters.
            body: Its JSON body.
        """
        del method, label, pairs, body

    @override
    def _on_retry(self, event: RetryEvent) -> None:
        """
        This method logs a retry at WARNING, before its wait.

        Args:
            event: The retry: ``<reason> for <URL>; retrying in <wait>s
                (attempt <n> of <total>)``.
        """
        self.logger.warning(
            "%s for %s; retrying in %.1fs (attempt %d of %d)",
            event.reason,
            _label_url(event.label),
            event.wait,
            event.attempt,
            event.attempts,
        )

    @override
    def _on_give_up(self, event: GiveUpEvent) -> None:
        """
        This method returns the answer without a warning when its Retry-After is too long.

        The answer then goes to :meth:`_check`, which raises
        :class:`~pxweb.exceptions.PxWebHTTPError` for it.

        Args:
            event: The server's wait and the policy's limit.
        """
        del event

    @override
    def _check(self, resp: requests.Response, label: str) -> None:
        """
        This method refuses a web page or an error answer, with the package's errors.

        Args:
            resp: The answer.
            label: ``"<METHOD> <URL>"``.

        Raises:
            BotChallengeError: If the service answers with a web page.
            PxWebHTTPError: If the service answers with an error status.
        """  # ruff: ignore[extraneous-docstring-exception] - PxWebHTTPError is built by _http_error
        url = _label_url(label)
        text = _text(resp)
        if _is_challenge(resp, text):
            raise BotChallengeError(resp.url or url, resp.status_code)
        if not resp.ok:
            error = _http_error(resp, text, url)
            raise error

    # -- HTTP --------------------------------------------------------------

    def _json(
        self,
        method: str,
        url: str,
        *,
        params: Sequence[tuple[str, str]] = (),
        body: Mapping[str, Any] | None = None,
    ) -> Any:
        """
        This method sends a request and returns its decoded JSON body.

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
        """  # ruff: ignore[extraneous-docstring-exception] - raised by _check
        resp = self._send(
            method, url, params=list(params), json=body, label=f"{method} {url}"
        )
        try:
            return json.loads(_text(resp))
        except ValueError as exc:
            msg = f"{resp.url or url} answered with a body that is not JSON."
            raise PxWebError(msg) from exc

    # -- URLs --------------------------------------------------------------

    def _v1_url(self, path: str = "", *, database: bool = True) -> str:
        """
        This method builds a v1 URL under the language (and database).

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
        """
        This method builds a v2 URL.

        Args:
            *parts: Path segments after the base URL.

        Returns:
            The URL, with each segment percent-encoded.
        """
        return "/".join([self.base_url, *(quote(p, safe="") for p in parts)])

    def _need(self, version: ApiVersion, what: str) -> None:
        """
        This method refuses a call the client's API version does not offer.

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
        """
        This method returns the service's configuration (limits, languages, formats).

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
        """
        This method returns the most cells one data request asks for.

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
        """
        This method lists the databases of a v1 service.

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

    def browse(
        self, path: str = "", *, include_discontinued: bool = False
    ) -> pd.DataFrame:
        """
        This method lists a folder of the database.

        In v1, ``path`` is a level path such as ``"khi"`` (``""`` for the
        database's top level, or for the list of databases when the client
        has none); pass a row's ``id`` back to go deeper. In v2,
        which has no folder endpoint, the list of current tables is read and
        those under the folder id ``path`` (such as ``"PR0101"``; ``""`` for
        all) are returned. A v2 service leaves out discontinued tables, which
        it no longer updates but still serves, unless asked for them.

        Args:
            path: The folder.
            include_discontinued: Also list a v2 service's discontinued
                tables, and add the column ``discontinued``. A v1 client,
                whose service has no such list, raises
                :class:`~pxweb.exceptions.PxWebError`.

        Returns:
            Columns ``id`` (a folder path or a table reference for
            :meth:`metadata` and :meth:`data`), ``type`` (``folder`` or
            ``table``), ``label``, ``updated`` and ``path`` (the folders
            above); with ``include_discontinued``, also ``discontinued``
            (true or false).
        """
        if include_discontinued:
            self._need("v2", "include_discontinued")
        if self.api == "v2":
            frame = self._v2_tables(None, None, include_discontinued)
            if path:
                folder = str(path).strip("/").casefold()
                hits: list[bool] = [folder in ids for ids in frame["folders"].tolist()]
                frame = frame.loc[hits]
            return frame.drop(columns="folders").reset_index(drop=True)
        parent = str(path).strip("/")
        payload = self._json("GET", self._v1_url(parent) + "/")
        rows = []
        for item in payload:
            # A database, listed above the levels, has a "dbid" and no type.
            name = str(item["id"] if "id" in item else item["dbid"])
            rows.append(
                {
                    "id": f"{parent}/{name}" if parent else name,
                    "type": "table" if item.get("type") == "t" else "folder",
                    "label": str(item.get("text", "")),
                    "updated": item.get("updated"),
                    "path": parent,
                }
            )
        return _listing(rows)

    def search(
        self,
        query: str,
        *,
        limit: int = DEFAULT_SEARCH_LIMIT,
        include_discontinued: bool = False,
    ) -> pd.DataFrame:
        """
        This method searches the tables by words in their titles (and, in v2, more).

        A v2 service leaves out discontinued tables unless asked for them.

        Args:
            query: The words. v1 services match single words best.
            limit: Most tables returned, discontinued ones included.
            include_discontinued: Also search a v2 service's discontinued
                tables, and add the column ``discontinued`` (see
                :meth:`browse`).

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
        if include_discontinued:
            self._need("v2", "include_discontinued")
        if self.api == "v2":
            return self._v2_tables(query, limit, include_discontinued).drop(
                columns="folders"
            )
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

    def _v2_tables(
        self, query: str | None, limit: int | None, discontinued: bool
    ) -> pd.DataFrame:
        """
        This method pages through v2 ``/tables``.

        Args:
            query: Search words, or ``None`` for every table.
            limit: Most tables, or ``None`` for all.
            discontinued: Ask for discontinued tables too, and add the column
                that marks them.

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
            if discontinued:
                params.append(("includeDiscontinued", "true"))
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
                        # Sent only when true.
                        "discontinued": item.get("discontinued") is True,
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
        kept = rows[:limit] if limit else rows
        frame = _listing(kept)
        if discontinued:
            marks = [r["discontinued"] for r in kept]
            frame["discontinued"] = pd.Series(marks, dtype="bool")
        frame["folders"] = [r["folders"] for r in kept]
        return frame

    # -- metadata ----------------------------------------------------------

    def metadata(self, table: str) -> TableMeta:
        """
        This method reads a table's variables and values.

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
        """
        This method describes a table's variables.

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
        """
        This method lists one variable's values.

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
        """
        This method resolves a selection and splits it into requests within the cell cap.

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
        """
        This method fetches a table's data as raw JSON-stat 2.0, one dataset per request.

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
        """
        This method sends one data query.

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
        """
        This method fetches a table's data as a tidy (or wide) DataFrame.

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
        """
        This method fetches a table's data and writes it to a file.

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
    """
    This function builds the browse and search frame.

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


def _text(resp: requests.Response) -> str:
    """
    This function decodes an answer's body as UTF-8, without a byte-order mark.

    Args:
        resp: The answer.

    Returns:
        The text; bytes that are not UTF-8 become U+FFFD.
    """
    return resp.content.decode("utf-8-sig", errors="replace")


def _is_challenge(resp: requests.Response, text: str) -> bool:
    """
    This function tells whether an answer is a web page standing in for the API.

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
    """
    This function builds the error for a refused request.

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
