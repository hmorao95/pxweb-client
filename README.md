# pxweb-api-client
*This project is independent and not affiliated with or endorsed by Statistics Sweden or any statistics office whose PxWeb database it reads.*
*It was built to make research data extraction from PxWeb databases less burdensome and more reproducible: every request is rate-limited, logged and recorded with its provenance.*

[![Tests](https://github.com/hmorao95/pxweb-client/actions/workflows/ci.yml/badge.svg)](https://github.com/hmorao95/pxweb-client/actions/workflows/ci.yml)
[![Docs](https://github.com/hmorao95/pxweb-client/actions/workflows/docs.yml/badge.svg)](https://github.com/hmorao95/pxweb-client/actions/workflows/docs.yml)
[![PyPI](https://img.shields.io/pypi/v/pxweb-api-client.svg)](https://pypi.org/project/pxweb-api-client/)
[![Downloads](https://static.pepy.tech/badge/pxweb-api-client/month)](https://pepy.tech/projects/pxweb-api-client)
[![GitHub release](https://img.shields.io/github/v/release/hmorao95/pxweb-client)](https://github.com/hmorao95/pxweb-client/releases)
[![Python](https://img.shields.io/badge/python-3.12%2B-blue.svg)](https://www.python.org/downloads/)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Checked with mypy](https://img.shields.io/badge/mypy-checked-2a6db2.svg)](https://mypy-lang.org/)
[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit)](https://github.com/pre-commit/pre-commit)
[![zizmor](https://img.shields.io/badge/%F0%9F%8C%88-zizmor-white?labelColor=white)](https://zizmor.sh/)
![Keep a Changelog](https://img.shields.io/badge/changelog-Keep%20a%20Changelog-orange.svg)
![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)

A typed Python client for [PxWeb](https://www.scb.se/en/services/statistical-programs-for-px-files/)
statistical databases, with presets for the Nordic statistics offices.

PxWeb is the database software of Statistics Sweden, Statistics Finland,
Statistics Norway, Statistics Iceland, Åland, Greenland and many other
offices. Its API comes in two versions: version 1 (`.../api/v1/{lang}/{db}/...`)
and PxWebApi 2.0 (`.../api/v2/tables/...`). This client speaks both behind
one set of methods:

- **Browse and search** tables (`browse`, `search`), list a v1 service's
  databases (`databases`), read a service's limits (`config`).
- **Read a table's variables and values** (`metadata`, `variables`, `values`).
- **Fetch data** as a tidy DataFrame with codes *and* labels, or a wide pivot
  (`data`), from JSON-stat 2.0 (`jsonstat` gives the raw datasets).
- **Split big queries**: a selection is checked against the table's metadata
  first, so an unknown code fails before any data request, and a query over
  the service's cell cap is cut into requests that fit.
- Keeps to each service's published **request limit**, retries transient
  failures and stops at a bot challenge instead of trying to get past it.
- Exports to CSV, Excel, Parquet or JSON; polars output; fully typed.

No API key is needed. There is no response cache: every call asks the service.

## Installation

Python 3.12 or newer is required.

```bash
uv add pxweb-api-client
# or
pip install pxweb-api-client
```

The package is published on PyPI as `pxweb-api-client`. The PyPI package
named `pxweb-client` is a different project.

Try it: search Statistics Sweden's tables, then fetch the last year of its CPI.

```bash
pxweb search "consumer price index"
pxweb data TAB6596 --select "ContentsCode=00000808;Tid=top(12)"
```

## Presets

| Preset | Office | API | Base URL | Request limit kept | Cells per request | Data licence |
|---|---|---|---|---|---|---|
| `scb` | Statistics Sweden | v2 | `https://statistikdatabasen.scb.se/api/v2` | 1 per second | 100,000 | CC0 1.0 |
| `statfin` | Statistics Finland | v1 | `https://pxdata.stat.fi/PxWeb/api/v1` (database `StatFin`) | 40 per minute | 100,000 | CC BY 4.0 |
| `hagstofa` | Statistics Iceland | v1 | `https://px.hagstofa.is/pxen/api/v1` (paths start with the database) | 2 per second | 100,000 | CC BY 4.0 |
| `asub` | ÅSUB (Åland) | v1 | `https://pxweb.asub.ax/PXWeb/api/v1` (database `Statistik`) | 1 every 2 s | 100,000 | not stated |
| `statgl` | Statistics Greenland | v1 | `https://bank.stat.gl/api/v1` (database `Greenland`) | 1 per second | 100,000 | use with attribution |
| `ssb` | Statistics Norway | v2 | `https://data.ssb.no/api/pxwebapi/v2` | 30 per minute | 800,000 | CC BY 4.0 |

Aliases: `sweden`, `finland`, `iceland`, `aland`, `greenland`, `norway`.
`list_presets()` (CLI `pxweb presets`) prints the table with the sources.
Any other PxWeb service works with `base_url=` (the version is guessed from
the URL, or pass `api="v1"` / `"v2"`); it gets one request per second and the
cell cap from its own configuration.

**Which API version.** The client uses v2 where an office offers it and v1
otherwise. PxWebApi 2.0 has stable table ids, documented Problem-JSON errors
and a catalogue search; Statistics Sweden says v2 replaces v1 and runs v1
only until the turn of 2026/2027, so the `scb` preset is v2 only. Statistics
Finland, Iceland, Åland and Greenland answer only v1 today (StatFin's v2 path
is a 404, checked 11 December 2026). Statistics Norway is v2, but the
dedicated [`ssb-api-client`](https://github.com/hmorao95/ssb-api-client)
covers it in more depth (codelists, saved selections, incremental CSVs); the
`ssb` preset here is for code that wants one interface across offices.

The Faroe Islands' statbank (Hagstova Føroya) answered 403 to the
client and has no preset.

## Usage

```python
from pxweb import PxWebClient

with PxWebClient("scb") as scb:
    # Find tables: id, type, label, updated, path.
    scb.search("consumer price index")

    # A table's variables and one variable's values.
    scb.variables("TAB6596")
    scb.values("TAB6596", "ContentsCode")

    # Tidy data with codes and labels.
    cpi = scb.data("TAB6596", {"ContentsCode": "00000808", "Tid": "top(12)"})

    # The same, one column per series.
    scb.data(
        "TAB6596", {"ContentsCode": "00000808,00000804", "Tid": "2025*"}, wide=True
    )

    # To a file (CSV, .xlsx, .parquet or .json).
    scb.save("cpi.xlsx", "TAB6596", {"Tid": "2025*"})

# Version 1: Statistics Finland's StatFin. Table ids are paths.
with PxWebClient("statfin") as statfin:
    statfin.browse()  # the top folders
    statfin.browse("khi")  # the consumer price index tables
    statfin.search("consumer")
    statfin.data("khi/11xs.px", {"time": "top(6)", "contentscode": "ip_0_2025"})

# Iceland: list the databases; table paths then start with one.
with PxWebClient("iceland") as hagstofa:
    hagstofa.databases()
    hagstofa.data(
        "Efnahagur/visitolur/1_vnv/1_vnv/VIS01000.px",
        {"Month": "top(12)", "Index": "CPI", "Item": "index"},
    )

# Any other PxWeb service.
PxWebClient(base_url="https://pxdata.stat.fi/PxWeb/api/v1", database="StatFin_Passiivi")
```

### Discontinued tables

A PxWebApi 2.0 service lists only its current tables unless it is asked for
more, so `browse()` and `search()` leave out the tables it no longer updates
(577 of 3,420 at Statistics Sweden on 25 December 2026, among them older price
indices). `include_discontinued=True` lists them too and adds the column
`discontinued` (true or false):

```python
scb.search("consumer price index", include_discontinued=True)
scb.browse("PR0101", include_discontinued=True)
```

`data()` fetches a discontinued table like any other once its id is known.
Version 1 services have no such option, and the client refuses it for them.

### Selections

`selection` maps a variable (its code, its label, or `"time"` for the time
variable; without regard to case) to values:

| Value | Means |
|---|---|
| `["2024M01", "2024M02"]` or `"2024M01,2024M02"` | these codes (value labels work too) |
| `"*"` | every value |
| `"2024*"` | codes matching a wildcard (`*`, `?`) |
| `"top(12)"` / `"bottom(3)"` | the last 12 / first 3 values in the table's order |

A variable left out is **eliminated** (summed or dropped by the service) when
the table allows it, and fully selected when it does not. Codes are checked
against the metadata (one request) before any data request, so a typo is a
`ValueError` that names the variable and the value. So is a label that several
codes share: the message lists the codes to choose from.

A string is cut at its commas. A label that contains a comma, such as
`"Annual change, %"`, works as a string of its own; for several values with
such a label among them, use the codes or a list
(`["Annual change, %", "Index"]`). Where a string is one label and also a list
of other labels, a `ValueError` gives the codes of both.

Give each variable once. A variable that comes twice, under two names or
repeated in `--select`, is a `ValueError`; put its values in one list, or
separate them with commas.

### Big queries

Each service caps the cells (values) one request may return. The client
counts the cells of a selection and, when it is over the cap, splits it:
along the time variable first, into as few requests as fit, then along the
others if one period is still too big. The pieces are joined into one frame.
`queries(table, selection)` shows the requests that would be sent. Pass
`max_cells=` to the client for a lower cap.

## Tidy output

`data()` returns one row per cell:

| Column | Content |
|---|---|
| `date` | `datetime64[ns]`: the first day of the period (see the time codes below). `NaT` for a code that is not one of them, or a table without a time variable |
| `period` | the time code as the service writes it |
| `<variable>`, `<variable>_label` | each other variable's code and label (a variable named `date`, `period`, `value`, `unit` or `status` gets a `_dim` suffix) |
| `value` | `float64`; `NaN` where the service has no value |
| `unit` | the contents variable's unit (`index`, `1977=100`, ...), without the spaces some services put around it, or `<NA>` |
| `status` | the service's symbol for a missing or special value (`..`, `.`), or `<NA>` |

Rows are sorted by the dimensions, then `date`. `wide=True` gives `date`,
`period` and one column per series, named by its labels joined with ` | `
(by its codes if two series share labels). `as_polars=True` returns a
`polars.DataFrame` (install `pxweb-api-client[polars]`).

The `date` of each kind of time code:

| Time code | Period | `date` |
|---|---|---|
| `2024` | year | 1 January 2024 |
| `2015-2016`, `2015/2016` | span of years | 1 January of the first year |
| `2024/25` | split year, such as an academic year (Statistics Sweden) | 1 January of the first year, a label only: the period is not the calendar year 2024, it runs into 2025, and the service does not say in which month it starts |
| `2024H2` | half year | 1 July 2024 |
| `2024T2` | third of a year | 1 May 2024 |
| `2024Q2`, `2024K2` | quarter | 1 April 2024 |
| `2024M03` | month | 1 March 2024 |
| `2024W05`, `2024U05` (Statistics Norway), `2024V05` (Statistics Sweden) | ISO week | its Monday, 29 January 2024; week 1 can start in December (`2025V01` is 30 December 2024) |
| `2024M03D15`, `2024D0315` (Statistics Sweden) | day | 15 March 2024 |

Any other code keeps its row, with `NaT` as `date`: a period that does not
exist (`2021V53`), two digits after a slash that are not the next year
(`2024/30`), and `2011-12`, which could be a split year or December 2011. With
a slash, `2011/12` is the split year.

`parse_jsonstat2`, `to_tidy`, `to_wide` and `period_date` are public too, for
JSON-stat 2.0 you fetched yourself.

## Request limits

Each preset keeps to its office's published limit, read on 11 December 2026;
where an office publishes two figures, the stricter one is kept.

- **Statistics Sweden:** the API page and `/config` say 30 calls per 10
  seconds and 150,000 cells; SCB's open-data terms say 10 calls per 10
  seconds per IP address and 100,000 values per table. The client keeps to
  **1 request per second and 100,000 cells**.
- **Statistics Finland:** the API page says 30 queries per 10 seconds and
  100,000 cells; `?config` says 40 calls per 60 seconds and 120,000. The
  client keeps to **40 a minute and 100,000 cells**.
- **Statistics Iceland:** `?config` says 100 calls per 10 seconds and
  100,000 cells (`maxValues` 5,000 is not a cell cap: a 5,556-cell query was
  answered). The client keeps to **2 a second**.
- **ÅSUB:** `?config` says 10 calls per 10 seconds; the client keeps to
  **1 every 2 seconds**.
- **Statistics Greenland:** `?config` says 10,000 calls per 10 seconds; the
  client keeps to **1 a second**.
- **Statistics Norway:** 30 queries a minute per IP and 800,000 cells.

Every request waits its turn, retries included. All clients of one host in a
Python process share the budget; separate processes are not coordinated. A
slower rate is allowed (`requests_per_second=0.2`); a faster one raises
`wrapkit.http.RateLimitError`. HTTP 429 and 5xx answers and dropped
connections are retried up to four times with a growing pause; a numeric
`Retry-After` is waited in full, up to two minutes.

## Command line

```bash
pxweb presets
pxweb search "consumer price index"                  # Statistics Sweden by default
pxweb search "consumer price index" --include-discontinued
pxweb variables TAB6596
pxweb values TAB6596 Tid
pxweb data TAB6596 --select "ContentsCode=00000808;Tid=top(12)"
pxweb data TAB6596 --select "Tid=2025*" --wide --out cpi.xlsx

pxweb --preset statfin browse khi
pxweb --preset statfin data khi/11xs.px --select "time=top(6);contentscode=ip_0_2025"
pxweb --preset iceland databases
pxweb --base-url https://pxweb.asub.ax/PXWeb/api/v1 --database Statistik browse
pxweb --preset statfin config --log-level info
```

`--select` takes `variable=values` pairs separated by `;`, with the values
as in the library. Shared flags: `--preset`, `--base-url`, `--api`,
`--database`, `--lang`, `--max-cells`, `--requests-per-second`,
`--log-level`, `--log-file`. An error prints a one-line `Error: ...` and
exits with status 1. Run `pxweb --help`, or `python -m pxweb`.

## Logging

The library logs to the `pxweb` logger and stays silent until you attach a
handler: each request (method, URL, status, time) at `DEBUG`; each fetch and
each split query at `INFO`; retries at `WARNING`.

```python
import logging

logging.basicConfig(format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("pxweb").setLevel(logging.INFO)
```

## Errors

Every package error derives from `pxweb.PxWebError`. A refused request raises
`pxweb.PxWebHTTPError` with `status_code`, `url` and the service's message in
`detail` (v2's Problem JSON `title` and `detail`; v1's short text, such as
`Bad Request`). An answer that is a web page instead of the API's JSON (a
bot challenge, a CAPTCHA or a block page) raises `pxweb.BotChallengeError`:
the client does not try to get past it. A selection the metadata rules out
raises `ValueError` before any data request.

## Documentation

A Sphinx site (installation, usage, API reference, glossary, changelog) lives
in `docs/`. Build it with
`uv run --group docs sphinx-build docs docs/_build/html`. CI builds it with
warnings as errors and publishes it to
<https://hmorao95.github.io/pxweb-client/> from `main`.

## Development

See AGENTS.md for the conventions, what the services do as found, and the
quality gate:

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run codespell src tests docs README.md CHANGELOG.md
uv run deptry src
uv run interrogate -c pyproject.toml src tests          # docstrings >= 95%
uv run mypy && uv run ty check
uv run pytest                                           # coverage >= 95%; no network
uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
uv lock --check
```

The tests stub HTTP with [`responses`](https://github.com/getsentry/responses)
and serve trimmed real answers (`tests/fixtures`). `uv run pytest -m live
--no-cov` runs two small smoke tests against Statistics Sweden and Statistics
Finland.

## Citation

If you use this package, please cite it (see CITATION.cff):

> Morão, H. (2026). *pxweb-api-client* (version 0.2.1). https://github.com/hmorao95/pxweb-client

Please also credit the statistics office whose data you use.

## Data and terms

The MIT License covers this code only, not the data. Each office sets its own
terms (read 11 December 2026):

- **Statistics Sweden (SCB):** the data of the Statistical Database and its
  API are under [CC0](https://www.scb.se/en/About-us/about-the-website-and-terms-of-use/open-data-api/).
  No credit is required; SCB suggests "Source: Statistics Sweden" and asks
  that processed data not carry it. Statistics that cite another agency must
  name that agency. The API may not be used to spread malicious code, nor a
  service presented as an official cooperation with SCB.
- **Statistics Finland:** [CC BY 4.0](https://stat.fi/en/about-us/get-to-know-statistics-finland/legislation/terms-of-use).
  Credit at least "Source: Statistics Finland", ideally with the statistic's
  name. Data of other producers published by Statistics Finland follow their
  own terms.
- **Statistics Iceland:** published statistics are open data under
  [CC BY 4.0](https://statice.is/publications/open-data-access), crediting
  Statistics Iceland.
- **Statistics Norway:** [CC BY 4.0](https://www.ssb.no/en/diverse/lisens);
  credit "Source: Statistics Norway".
- **ÅSUB (Åland):** no licence for the database is stated on
  [asub.ax](https://www.asub.ax/en/databases); ask ÅSUB before reusing.
- **Statistics Greenland:** its [website](https://stat.gl/default.asp?lang=en)
  states that data and content may be used with attribution (read 19
  December 2026); no formal licence is named. Credit "Source: Statistics
  Greenland".

The package ships no data. The test fixtures are a few trimmed answers of
Statistics Sweden, Statistics Finland and Statistics Iceland, kept for the
tests and left out of the published package (see
`tests/fixtures/NOTICE.md`). Not affiliated with or endorsed by any of these
offices.
