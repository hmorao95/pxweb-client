# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-26

### Added

- `browse()` and `search()` take `include_discontinued=True` (command line
  `--include-discontinued`). A PxWebApi 2.0 service lists only its current
  tables by default, so both left out the discontinued ones without saying so
  (577 of 3,420 at Statistics Sweden on 25 December 2026, among them TAB2081,
  a monthly consumer price index with 1980=100). With the option they are
  listed too, and the column `discontinued` marks them. Without it the result
  is as before, and the documentation says what is missing. A saved list of a
  version 2 service's tables lacks them; write it again with the option if it
  should be complete. Data files are not affected.

### Fixed

- Statistics Sweden's weeks (`2026V50`), days (`2026D1213`) and split years
  (`2024/25`) have a `date`: the Monday of the ISO week, the day itself, and 1
  January of the split year's first year, although a split year is not that
  calendar year. The whole `date` column was empty for these tables since
  0.1.0, 18 of them on 25 December 2026. `value` and `period` were right. A
  code that is not certain, such as `2011-12`, still has no date.

  **Files to fetch again:** a file, tidy or wide, has this fault if `date` is
  empty and `period` holds such codes. Write it again with `save()` or
  `--out`. This package never adds rows to a file. If you do that yourself,
  date the old rows first, or a period that comes again is there twice, once
  without a date:

  ```python
  import pandas as pd
  from pxweb import period_date

  stored = pd.read_csv("weekly.csv")
  stored["date"] = pd.to_datetime(stored["period"].map(period_date))
  ```
- The `unit` column has no spaces around the unit. Statistics Sweden pads some
  units with non-breaking spaces (seen in TAB6930), so `unit == "SEK million"`
  matched no row. A stored tidy file has this fault if a text in `unit` ends in
  spaces. Its figures are right; strip the column
  (`stored["unit"] = stored["unit"].str.strip()`) or fetch the file again before
  comparing or adding rows.
- A variable given twice in one selection raises a `ValueError` that names it.
  Only the last values were used: `--select "Tid=2026M10;Tid=2026M11"` fetched
  November alone, as did `{"Tid": "2026M10", "time": "2026M11"}`. A file made
  with such a selection lacks the values given first; fetch it again with
  `Tid=2026M10,2026M11`.
- A value label that contains a comma, such as Statistics Iceland's "Annual
  change, %", can be given as a string, on the command line too. It was
  refused with "has no value 'Annual change'". A string of codes separated by
  commas is read as before. Where a string is one label and also a list of
  other labels, such as "Food, drink" beside "Food" and "drink", a
  `ValueError` gives the codes for each reading; the list was taken without a
  word.
- Command output redirected to a file has no blank lines. On Windows every
  line ended in CR CR LF, so that Python's `csv` module saw a blank row after
  each row and polars read the last column as text; on every system an empty
  line followed the last row. Files written with `--out` or `save()` were not
  affected. The figures are right and pandas reads the files correctly; for
  another program, write the redirected files again.
- A folder given in place of a version 1 table (`variables("khi")`) raises the
  `ValueError` "The metadata of khi has no variables; is it a table?", and the
  command line prints it in one line. It was an `AttributeError` with a
  traceback.

## [0.2.1] - 2026-12-24

### Changed

- Require wrapkit 0.11 (`wrapkit>=0.11,<0.12`). Nothing changes for users of this package: 0.11 adds a shared update engine (`wrapkit.incremental.update_frame`) that a later release may use.
- Require wrapkit 0.10 (`wrapkit>=0.10,<0.11`). `PxWebClient` subclasses
  `BaseClient`, so every answer is now recorded with its time and hashes and
  the client can record and replay snapshots. Files it writes through
  `wrapkit.io.write_frame` are now the same bytes on every run and operating
  system (CSV with `\n` line endings).
- The `statgl` preset's licence and the README's Statistics Greenland
  entry now say that data and content may be used with attribution, as
  stat.gl states (no formal licence is named); they said no licence page
  was found.

### Fixed

- Selecting by a value label that several codes share raises a `ValueError`
  that names the codes. It silently took only the last of them: in SSB's
  table 07459, "Oslo - Oslove" (codes 03 and 0301) gave 0301 alone. Data
  selected by such a label holds one code's figures; check the code column
  and select by code. A variable label that two variables share is refused in
  the same way (the first was taken).
- A value label with spaces around it, such as Statistics Iceland's
  " 1 year", can be selected, with or without the spaces. It was always
  refused with "has no value".
- A code that differs from another only by case is matched exactly first; the
  last of the two was always taken.
- `browse()` on a v1 service without a default database (the `hagstofa`
  preset, or a `base_url` given without `database`) lists the databases as
  folders. It raised `KeyError: 'id'`, as did `pxweb --preset hagstofa
  browse`.

## [0.2.0] - 2026-12-18

### Changed

- The distribution is renamed `pxweb-api-client` on PyPI, because the name
  `pxweb-client` belongs to another project: install with
  `pip install pxweb-api-client`. The import name `pxweb` and the `pxweb`
  command are unchanged.
- Require wrapkit 0.9 (`wrapkit>=0.9,<0.10`).
- Require wrapkit 0.8 (`wrapkit>=0.8,<0.9`).
- `PxWebClient` is built on wrapkit's `BaseClient` (`wrapkit.client`),
  which now provides the session handling (`close`, `with`), the
  User-Agent, the timeout, the throttle and the retries; the hand-written
  retry loop is gone. The constructor, methods, return values, exceptions
  and their messages, `repr`, the rate limit, the log lines and the CLI are
  unchanged: the client still retries dropped connections and timeouts but
  not SSL errors or broken chunked answers, logs a retry as
  `HTTP 503 for <URL>; retrying in 1.0s (attempt 2 of 5)`, and logs each
  answer at `DEBUG` with its method, URL, status and time. Small
  differences: the client gains a `session` property and `retries` and
  `connect_timeout` attributes, and a transport error is re-raised as a
  copy of the same type without its chained cause.
- The rule that retries dropped connections and timeouts but never an SSL
  error is now stated with wrapkit 0.9's `RetryPolicy.transport_exclude`
  instead of a private class whose `isinstance` check left SSL errors out.
  What is retried is unchanged.
- Require wrapkit 0.7 (`wrapkit>=0.7,<0.8`).
- Require wrapkit 0.6 (`wrapkit>=0.6,<0.7`), whose `write_frame`
  refuses Excel output to a `.xls` name instead of writing an `.xlsx`
  workbook under it.
- The documentation is published to GitHub Pages, at
  <https://hmorao95.github.io/pxweb-client/>: the Docs workflow deploys the
  site on pushes to `main` instead of keeping it as a run artifact.
- Code moved to the standard wrapper layout (`cli.py`, `client.py`,
  `exceptions.py`, ...): the Fire CLI (`PxWebCLI`, `main`, `cli`) moved from
  `pxweb/__main__.py` to `pxweb/cli.py`; `python -m pxweb` still works. The
  User-Agent version now comes from `pxweb.__version__`; the duplicate
  `pxweb.client.VERSION` constant is gone. The console script now targets
  `pxweb.cli:cli`. Public imports from `pxweb` are unchanged.
- Repository practices for contributors: pre-commit hooks are pinned to
  commit SHAs and now also check `pyproject.toml` (validate-pyproject),
  `uv.lock` (uv-lock) and the workflows (zizmor, actionlint,
  check-github-workflows); `.gitattributes` stores text with LF endings;
  `.editorconfig` and a pull request template were added; `CLAUDE.md` now
  only points to `AGENTS.md`, which gains "Writing for human readers" and
  "Code review" sections.
- Every import carries a comment on what the module uses it for, and every
  docstring summary starts with "This module", "This class", "This method" or
  "This function".

### Security

- The workflows' `actions/checkout` steps set `persist-credentials: false`,
  so the job token is not left in the checkout, and Dependabot waits until a
  release is 7 days old before proposing it (`cooldown`).

## [0.1.0] - 2026-12-11

### Added

- `PxWebClient`, one client for PxWeb services of either API version:
  PxWebApi 2.0 (`/tables`, `/tables/{id}/metadata`, `/tables/{id}/data`) and
  version 1 (`/api/v1/{lang}/{db}/...`, data by POST). Usable as a context
  manager.
- Presets for Statistics Sweden (`scb`, v2), Statistics Finland (`statfin`,
  v1), Statistics Iceland (`hagstofa`, v1), ÅSUB, Åland (`asub`, v1),
  Statistics Greenland (`statgl`, v1) and Statistics Norway (`ssb`, v2), with
  country-name aliases; any other service through `base_url`.
  `list_presets()` lists them.
- `config()`, `databases()` (v1), `browse()`, `search()`, `metadata()`,
  `variables()` and `values()`.
- `data()`: a table's data in the tidy shape (`date`, `period`, each
  variable's code and label, `value`, `unit`, `status`), or wide
  (`wide=True`), or as polars (`as_polars=True`). Selections take codes,
  labels, `*`, wildcards and `top(n)` / `bottom(n)`, are checked against the
  metadata before any data request, and are split into requests that fit the
  service's cell cap. `jsonstat()` returns the raw datasets and `save()`
  writes CSV, Excel, Parquet or JSON.
- `parse_jsonstat2()`, `to_tidy()`, `to_wide()` and `period_date()` for
  JSON-stat 2.0 and PxWeb time codes.
- Retries with backoff, a per-preset request throttle, and
  `BotChallengeError` for answers that are web pages rather than the API.
- The `pxweb` command line (python-fire): `presets`, `config`, `databases`,
  `browse`, `search`, `variables`, `values` and `data`.
- Network-free test suite on trimmed real answers, Sphinx docs, CI, docs and
  release-triggered publish workflows.

[Unreleased]: https://github.com/hmorao95/pxweb-client/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/hmorao95/pxweb-client/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/hmorao95/pxweb-client/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/hmorao95/pxweb-client/compare/979d43d7fda0...v0.2.0
[0.1.0]: https://github.com/hmorao95/pxweb-client/tree/979d43d7fda0
