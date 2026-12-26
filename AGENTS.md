# Agent guide

Instructions for AI coding agents working in this repository. Human contributors
may find it useful too.

## What this is

`pxweb-api-client` (import name `pxweb`, command `pxweb`) is a typed Python client
for PxWeb statistical databases, API version 1 (`.../api/v1/{lang}/{db}/...`)
and PxWebApi 2.0 (`.../api/v2/tables/...`), with presets for the Nordic
statistics offices: Statistics Sweden (`scb`, v2), Statistics Finland
(`statfin`, v1), Statistics Iceland (`hagstofa`, v1), ÅSUB (`asub`, v1),
Statistics Greenland (`statgl`, v1) and Statistics Norway (`ssb`, v2). Any
other PxWeb service works through `base_url`.

Overlap: the owner's [`ssb-api-client`](https://github.com/hmorao95/ssb-api-client)
is a deeper client for Statistics Norway's PxWebApi 2 (codelists, saved
selections, incremental CSVs, CSV/PX/XLSX downloads). This package does not
duplicate it: its `ssb` preset only lets code use one interface across
offices. Point Norway-only users to `ssb-api-client`.

Layout:

- `src/pxweb/`: the package.
  - `client.py`: `PxWebClient` (built on `wrapkit.client.BaseClient`; URLs
    for both versions, error mapping, browse/search/metadata/data) and
    `list_presets`.
  - `presets.py`: `Preset`, `PRESETS`, `ALIASES`, `get_preset`, with each
    office's limits and licence and their sources.
  - `selection.py`: `Variable`, `TableMeta` (from v1 or v2 metadata),
    selection resolution (`expand`, `resolve`), cell counting and `chunk`.
  - `jsonstat.py`: JSON-stat 2.0 parsing, `period_date`, `to_tidy`, `to_wide`.
  - `exceptions.py`: `PxWebError`, `PxWebHTTPError`, `BotChallengeError`.
  - `cli.py`: the Fire CLI (`PxWebCLI`; `main`, which returns the
    command's value; `cli`, the console script, which returns `None` and
    switches redirected stdout/stderr to UTF-8 on Windows).
  - `__main__.py`: only calls `pxweb.cli.cli`, so `python -m pxweb` works.
  - `__init__.py`: re-exports the public API and defines `__version__` (the
    client imports it inside `PxWebClient._user_agent` for the User-Agent).
- `tests/`: network-free pytest suite; `tests/fixtures/` holds trimmed real
  answers (see its `NOTICE.md`); `tests/test_live.py` is marked `live`.
- `docs/`: Sphinx site. `examples/`: a runnable example (calls the services).

Shared plumbing comes from [`wrapkit`](https://github.com/hmorao95/wrapkit),
from PyPI (`wrapkit>=0.11,<0.12`): the package logger and CLI logging, the CLI
runner and `set_parse_fns`, `RetryPolicy` and `RateLimit`, the tidy frame
(`tidy_frame`, `empty_tidy`), polars conversion and `write_frame`.
`PxWebClient` subclasses `wrapkit.client.BaseClient`, which owns the session
(`close`, `with`), the User-Agent (sent on every request, a caller's session
included: `force_user_agent`), the timeout, the throttle and the retries,
for GET and POST alike. The client keeps its own behaviour through
BaseClient's hooks: `rate_limit` is the preset's, set per instance before
`super().__init__`; `_throttle_key` shares one budget per host and port;
`RETRY_POLICY.transport_errors` retries dropped connections and timeouts,
and its `transport_exclude` keeps an SSL error (a `ConnectionError` too) out,
as it does a broken chunked answer; `_on_retry` words the retry
warning; `_on_give_up` stays silent when a `Retry-After` is too long;
`_announce` logs nothing (wrapkit's answer line already names the method, URL,
status and time); `_check` maps web pages and error answers to the package's
errors; `_repr_fields` keeps the `repr`; `_user_agent` names
`pxweb.__version__`. `wrapkit.sdmx` is not used: PxWeb is not SDMX.

## Setup

```bash
uv sync
uv run pxweb --help
```

Python 3.12 is the minimum. On Windows, deep checkout paths break mypy and
deptry: run `git config core.longpaths true` and point uv at a short
environment path with `UV_PROJECT_ENVIRONMENT`.

## Quality gate (must pass before every commit)

```bash
uv run ruff check .
uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests         # docstring coverage >= 95%
uv run mypy                                             # strict
uv run ty check
uv run pytest                                           # coverage >= 95%
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
uv lock --check
```

`uv run pytest` also checks that the version agrees across `pyproject.toml`,
`CITATION.cff`, the README citation, `__version__` and the User-Agent.

`uvx pre-commit run --all-files` runs the same tools as hooks (install them
once with `uvx pre-commit install`), plus checks of `pyproject.toml`
(`validate-pyproject`), of `uv.lock` (`uv-lock`) and of the workflows
(`zizmor`, `actionlint`, `check-github-workflows`). Every hook is pinned to a
commit SHA; keep the ruff and codespell hooks at the versions in `uv.lock`.

`uv run pytest -m live --no-cov` runs the smoke tests against the real
services. Do not weaken the gate to make it pass; a narrow, commented ignore
is fine where a rule is wrong for one line. `docs/usage.md` mirrors the
README from "Usage" to "Errors": keep them in step.

## The API, as found (2026-12-11)

Tags: **live** = seen in an answer on 2026-12-11 (about 20 small requests in
all); **docs** = stated by the office. Not re-verified: the SSB facts, taken
from `ssb-api-client`'s AGENTS.md (live there on 2026-11-18).

- **Versions.** SCB: v2 at `statistikdatabasen.scb.se/api/v2` (`/config`
  reports `apiVersion` 2.3.2, `appVersion` 2.8.0-rc.2) and v1 at
  `api.scb.se/OV0104/v1/doris/{lang}/ssd` (live); SCB says v1 runs until the
  turn of 2026/2027 (docs, scb.se PxWebApi v1 page). StatFin, Hagstofa, ÅSUB
  and Statistics Greenland answer v1 only: `pxdata.stat.fi/api/v2/config`
  is an IIS 404 page (live). The Faroe statbank
  (`statbank.hagstova.fo/api/v1/en/?config`) answered an nginx 403 page
  (live); it has no preset and was not tried again.
- **Limits.** SCB v2 `/config`: `maxDataCells` 150000,
  `maxCallsPerTimeWindow` 30, `timeWindow` 10; answers carry
  `X-Rate-Limit-Limit: 10s` and `X-Rate-Limit-Remaining` (29 seen) (live).
  SCB's API page: 30 calls per 10 s and 150,000 cells; its open-data terms
  page: 10 calls per 10 s per IP and 100,000 values per table (docs). StatFin
  `?config`: `{"maxValues":120000,"maxCells":120000,"maxCalls":40,"timeWindow":60}`
  (live); api1.html: 30 queries per 10 s, "100,000 cells", 429 for too many
  queries and 403 for too big a query (docs). Hagstofa `?config`: maxValues
  5000, maxCells 100000, maxCalls 100, timeWindow 10; a 5,556-cell query was
  answered 200, so `maxCells`, not `maxValues`, is the cell cap (live). ÅSUB
  `?config`: maxValues 1000, maxCells 100000, maxCalls 10, timeWindow 10
  (live). Greenland `?config`: maxValues 1000000, maxCells 2000000, maxCalls
  10000, timeWindow 10 (live). The presets keep to the stricter figure
  (`presets.py`). A 429 or 403 was never hit.
- **v1 config.** A bare `?config` after the language root
  (`.../api/v1/en/?config`) (live).
- **v1 browse.** `GET .../{lang}/` lists databases as `[{dbid, text}]`;
  `GET .../{lang}/{db}/{level}/` lists `[{id, type, text, updated?}]`, `type`
  `l` (level) or `t` (table, ids ending `.px` at StatFin and Hagstofa) (live).
- **v1 search.** `GET .../{lang}/{db}?query=consumer` (no trailing slash)
  returns `[{id, path, title, score, published}]` (81 hits for StatFin)
  (live). `.../{db}/?query=consumer price&filter=*` returned `[]` (live): the
  trailing slash, the two words or the filter breaks it; the client sends the
  former form. Multi-word queries are untested.
- **v1 metadata.** `GET` on the table: `{title, variables: [{code, text,
  values, valueTexts, time?, elimination?}]}`; `time` and `elimination`
  appear only when true (live). A folder answers with its list, with or
  without the final slash (PxWeb's source code). Variable codes are
  table-specific (`timeperiod_m`, `contentscode` at StatFin; `Month`, `Index`,
  `Item` at Hagstofa).
- **v1 data.** `POST` the table URL with `{"query": [{"code", "selection":
  {"filter": "item" | "all" | "top", "values": [...]}}], "response":
  {"format": "json-stat2"}}` (live). A variable left out is eliminated if
  allowed, otherwise fully selected (StatFin returned all 11 contents codes)
  (live). Hagstofa accepted `filter: all` with `["*"]` and `filter: top`
  with `["2"]` (live). The client always expands selections itself and sends
  `item`.
- **v2 catalogue.** `GET /tables?lang=en&query=...&pageSize=&pageNumber=`:
  `{language, tables: [{id, label, description, updated, firstPeriod,
  lastPeriod, variableNames, source, subjectCode, timeUnit, paths: [[{id,
  label, sortCode}]], links}], page: {pageNumber, pageSize, totalElements,
  totalPages, links}}` (live). The `next` link's query has unencoded spaces,
  so the client builds pages itself. v2 has no folder endpoint (SSB: 404 on
  `/navigation`); `browse` reads the whole list and filters on `paths`.
  Discontinued tables are left out unless `includeDiscontinued=true` is sent:
  SCB then lists 3,420 tables instead of 2,843, and marks the other 577 with
  `"discontinued": true`; a current table has no such key (live, 2026-12-25).
- **v2 metadata** is JSON-stat 2.0 with `role.time`, `role.metric`,
  `category.unit` (`base`, `decimals`) and `extension.elimination` per
  dimension (live). SCB's time variable is `Tid`, contents `ContentsCode`.
- **v2 data.** `POST /tables/{id}/data?lang=en&outputFormat=json-stat2` with
  `{"selection": [{"variableCode", "valueCodes"}]}` (live). A GET with
  `valueCodes[Var]=...` also exists (docs); the client uses POST to keep
  URLs short. SSB: a code listed twice gets an empty 500, so the client sends
  each code once.
- **JSON-stat 2.0.** Both versions: `id`, `size`, `dimension.*.category.index`
  (object of code to position) and `label`, a dense `value` array, `status`
  only when a cell has a symbol (SSB: `.`, `..`) (live/docs). StatFin adds
  `note`, `extension.px` and HTML in `note` and `contact`; Hagstofa's answer
  has no `source` and `role` only for time (live). Time codes seen:
  `YYYY`, `YYYYMmm` (live); SSB also `YYYYKq`, `YYYYUww`, `YYYYHh`,
  `YYYYTt` and year spans (docs, via ssb-api-client).
  SCB also has weeks `YYYYVww`, days `YYYYDMMDD` and split years `YYYY/YY`
  (live, 2026-12-25; days only as the first and last period in the table
  list). SCB pads some units with non-breaking spaces (TAB6930, live,
  2026-12-25).
- **Errors.** StatFin answers a bad v1 query (unknown variable) with `400`,
  `Content-Type: text/html` and the body `Bad Request` (live). v2 errors are
  Problem JSON `{type, title, status, detail?}`: SCB answers an unknown table
  with 404 "Non-existent table" (live); an unknown route is an empty 404
  (SSB, live there).
- **Licences.** SCB: CC0 for the Statistical Database and API (terms page;
  `/config` `license` points to the CC0 page) (docs, live). StatFin: CC BY 4.0
  (docs). Hagstofa: CC BY 4.0 (docs). SSB: CC BY 4.0 (docs). ÅSUB: no
  licence found. Statistics Greenland: the stat.gl footer says data and
  content may be used with attribution; no formal licence named (read
  2026-12-19).

Keep live exploration small: a few requests, one at a time.

## Conventions

- **Docstrings**: Google style; `interrogate` and the ruff `D`/`DOC` rules
  enforce them.
- **Typing**: `mypy --strict` and `ty check` must pass.
- **Exceptions**: assign the message to `msg`, then `raise`. A service's
  refusal is `PxWebHTTPError`; a web page instead of JSON is
  `BotChallengeError` (never try to get past one); a selection the metadata
  rules out is a `ValueError` before any data request.
- **HTTP**: every request goes through `PxWebClient._json`, which sends it
  with BaseClient's `_send` (throttle, retries, `_check`: challenge check
  and error mapping) under the label `"<METHOD> <URL>"`, then decodes the
  JSON.
- **Selections** are expanded locally (`selection.expand`), so the cell count
  is exact and `chunk` can split along the time variable first.
- **No cache**: the client stores no answers. Files are written only when the
  caller asks (`save`, `--out`). Do not add a disk cache.
- **Secrets**: the services need no key. Never commit secrets.

## Writing for human readers

- Comments, docstrings, docs, changelog entries, commit messages and PR
  descriptions are read later by people who were not in the session that
  wrote them. Write for them.
- Base public text on the final code and on facts you checked. Start with the
  behaviour a user sees or the problem being fixed, then the implementation,
  and use the real names of functions, files and parameters.
- Leave out rejected approaches, intermediate edits, tool use, commands run
  locally, branch or draft status and session history, unless the reader
  needs them to understand the change.
- In a PR description, say what changed and why, plus what a reviewer must
  know that CI cannot show (a live API run, a decision about the data terms).
  Do not list the checks CI already runs.
- Keep existing comments that are still useful; change them only when the
  code change makes them wrong.
- Before finishing, reread every text you changed as a reader without the
  session's context would.

## Code review

- Be thorough: report bugs, regressions, weak or missing tests, unclear code,
  needless complexity and departures from this guide.
- Number the findings, order them by severity, cite the file and line, and
  mark each one blocking or non-blocking.
- Review the change, not the repository: do not report unrelated issues that
  were already there. Rules meant for agents' workflow do not apply to human
  authors.

## Tests

- Never hit the network: register routes with `responses` (`add_json` in
  `tests/conftest.py`); unregistered URLs fail the test.
- To add a fixture, record a small real answer from a service whose licence
  allows it, trim it, and record the request and the changes in
  `tests/fixtures/NOTICE.md`. ÅSUB and Greenland answers stay synthetic.
- The autouse `sleeps` fixture patches the sleeps and resets the throttle.
- `tests/test_live.py` is marked `live` and deselected by default.

## Citation and data terms

Keep `CITATION.cff`, the README citation, the README "Data and terms"
section and `tests/fixtures/NOTICE.md` true for every preset. The MIT
License covers the code only.

## Git and releases

- Work on a branch, open a PR, squash-merge once the gate passes. Commit as
  the repository owner; do not skip hooks.
- Releasing: move `[Unreleased]` under a new version; bump the version in
  `pyproject.toml`, `CITATION.cff`, `src/pxweb/__init__.py`,
  the README citation and `uv.lock`; tag and
  `gh release create`. Publishing a release runs
  `.github/workflows/publish.yml` (no manual trigger), which checks that the
  tag, pyproject, CITATION and `__version__` agree, then `uv build` and
  `uv publish` through PyPI Trusted Publishing (the `pypi` environment).
