# Installation

Requires Python 3.12 or newer.

```bash
uv add pxweb-client
# or
pip install pxweb-client
```

To work on the package itself:

```bash
git clone https://github.com/hmorao95/pxweb-client.git
cd pxweb-client
uv sync
uv run pxweb presets
```

## Optional extras

`as_polars=True` needs [polars](https://pola.rs/):

```bash
pip install "pxweb-client[polars]"
```

`pyarrow` (Parquet export) is a regular dependency; Excel export uses
`openpyxl`, which comes with `wrapkit`.

## No API key

The PxWeb services are public: no key is needed, for live use or for the
tests.
