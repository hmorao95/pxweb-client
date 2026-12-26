# Glossary

```{glossary}
PxWeb
  The database software of Statistics Sweden and the other Nordic offices.
  Its tables are PC-Axis (`.px`) cubes: variables, each with value codes and
  labels, and one number per combination.

API v1
  PxWeb's first API, `.../api/v1/{lang}/{database}/{levels}/{table}`: GET to
  browse levels and read a table's variables, POST a JSON query for data.

PxWebApi 2.0
  The second API (v2), `.../api/v2/tables`, `/tables/{id}/metadata` and
  `/tables/{id}/data`, with stable table ids and Problem-JSON errors.

JSON-stat 2.0
  The format both APIs answer data in (`json-stat2`): dimensions with
  category codes and labels, and a flat array of values. See
  {py:func}`~pxweb.parse_jsonstat2`.

elimination
  Whether a variable may be left out of a query. The service then sums it or
  drops it; a variable that cannot be eliminated is fully selected.

cell cap
  The most values one data request may return (for example 100,000). See
  {py:meth}`~pxweb.PxWebClient.cell_limit` and
  {py:func}`~pxweb.selection.chunk`.

period code
  A time code such as `2024M03` (month), `2024Q1` or `2024K1` (quarter),
  `2024H1` (half year), `2024T1` (third of a year), `2024W05`, `2024U05` or
  `2024V05` (week), `2024M03D15` or `2024D0315` (day), `2024/25` (split year).
  See {py:func}`~pxweb.period_date`.

discontinued table
  A table that the office no longer updates but still serves. PxWebApi 2.0
  leaves it out of its table list unless asked. See
  {py:meth}`~pxweb.PxWebClient.search`.
```
