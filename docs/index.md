# pxweb-api-client

A typed Python client for PxWeb statistical databases, API version 1 and
PxWebApi 2.0, with presets for Statistics Sweden, Statistics Finland,
Statistics Iceland, ÅSUB (Åland), Statistics Greenland and Statistics Norway.

It browses and searches tables, reads their variables and values, and fetches
data from JSON-stat 2.0 as tidy [pandas](https://pandas.pydata.org/)
DataFrames with codes and labels, or a wide pivot, splitting big queries to
fit each service's cell cap. A
[python-fire](https://github.com/google/python-fire) command line comes with
it. No API key is required.

```python
from pxweb import PxWebClient

with PxWebClient("scb") as scb:
    scb.search("consumer price index")
    scb.data("TAB6596", {"ContentsCode": "00000808", "Tid": "top(12)"})
```

The import name is `pxweb`; the distribution is `pxweb-api-client`.
The PyPI package named `pxweb-client` is a different project.

```{toctree}
:maxdepth: 2
:caption: Guide

installation
usage
```

```{toctree}
:maxdepth: 2
:caption: Reference

api
glossary
changelog
```
