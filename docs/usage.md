# Usage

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
    scb.data("TAB6596", {"ContentsCode": "00000808,00000804", "Tid": "2025*"}, wide=True)

    # To a file (CSV, .xlsx, .parquet or .json).
    scb.save("cpi.xlsx", "TAB6596", {"Tid": "2025*"})

# Version 1: Statistics Finland's StatFin. Table ids are paths.
with PxWebClient("statfin") as statfin:
    statfin.browse()          # the top folders
    statfin.browse("khi")     # the consumer price index tables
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

## Discontinued tables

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

## Selections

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

## Big queries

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
