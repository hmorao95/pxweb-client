"""
This module holds presets for the Nordic statistics offices that publish through PxWeb.

Each :class:`Preset` names a service's API root, its PxWeb API version, its
default database (version 1 only), its languages, the request limit and the
cell cap this client keeps to, and the data licence with its credit line.
The figures were read on 2026-12-11; the sources are given in each preset.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from dataclasses import dataclass  # For the frozen Preset record
from typing import Literal  # For the API version type

from wrapkit.http import RateLimit  # For each office's request limit

#: The two PxWeb API versions: ``v1`` (``.../api/v1/{lang}/{db}/...``, data by
#: POST) and ``v2`` (PxWebApi 2.0, ``.../api/v2/tables/{id}/...``).
ApiVersion = Literal["v1", "v2"]

#: The API versions, for validation.
API_VERSIONS: tuple[ApiVersion, ...] = ("v1", "v2")

#: The request limit for a base URL that matches no preset: no limit is known,
#: so one request a second.
DEFAULT_RATE_LIMIT = RateLimit(
    requests_per_second=1.0,
    source="no published limit known for a custom base URL; client default",
)

#: The cell cap for a base URL that matches no preset, used when its
#: configuration endpoint names none.
DEFAULT_MAX_CELLS = 100_000


@dataclass(frozen=True)
class Preset:
    """
    This class describes one statistics office's PxWeb service.

    Attributes:
        name: The preset's key, such as ``"scb"``.
        label: The office's English name.
        api: The PxWeb API version this client uses for it.
        base_url: The API root: up to ``/api/v2`` for v2, up to ``/api/v1``
            for v1 (the language and the database follow).
        database: The default database of a v1 service (``None`` for v2, and
            for a v1 service whose table paths start with the database).
        languages: The languages the service answers in.
        default_lang: The language used when none is given.
        rate_limit: The request limit this client keeps to.
        max_cells: Most data cells asked for in one request; bigger queries
            are split.
        licence: The data licence, in words.
        credit: The credit line the office asks for.
        terms_url: Where the licence is stated.
    """

    name: str
    label: str
    api: ApiVersion
    base_url: str
    database: str | None
    languages: tuple[str, ...]
    default_lang: str
    rate_limit: RateLimit
    max_cells: int
    licence: str
    credit: str
    terms_url: str


#: The presets, by key.
PRESETS: dict[str, Preset] = {
    preset.name: preset
    for preset in (
        Preset(
            name="scb",
            label="Statistics Sweden (SCB)",
            api="v2",
            base_url="https://statistikdatabasen.scb.se/api/v2",
            database=None,
            languages=("en", "sv"),
            default_lang="en",
            # The API page states 30 calls per 10 s and 150,000 cells, as does
            # /config; the open-data terms state 10 calls per 10 s and 100,000
            # values per table. The stricter terms apply.
            rate_limit=RateLimit(
                requests_per_second=1.0,
                source=(
                    "https://www.scb.se/en/About-us/about-the-website-and-terms-of-use/"
                    "open-data-api/ (10 calls per 10 s per IP; read 2026-12-11)"
                ),
            ),
            max_cells=100_000,
            licence="CC0 1.0 (the Statistical Database and its API)",
            credit="Source: Statistics Sweden",
            terms_url=(
                "https://www.scb.se/en/About-us/about-the-website-and-terms-of-use/"
                "open-data-api/"
            ),
        ),
        Preset(
            name="statfin",
            label="Statistics Finland (StatFin)",
            api="v1",
            base_url="https://pxdata.stat.fi/PxWeb/api/v1",
            database="StatFin",
            languages=("en", "fi", "sv"),
            default_lang="en",
            # api1.html states 30 queries per 10 s; ?config answers 40 calls
            # per 60 s, the stricter, which applies.
            rate_limit=RateLimit(
                per_minute=40,
                source=(
                    "https://pxdata.stat.fi/PxWeb/api/v1/en/?config "
                    "(maxCalls 40, timeWindow 60; read 2026-12-11)"
                ),
            ),
            # api1.html: "The API limit is now 100,000 cells"; ?config says
            # 120,000.
            max_cells=100_000,
            licence="CC BY 4.0",
            credit="Source: Statistics Finland",
            terms_url=(
                "https://stat.fi/en/about-us/get-to-know-statistics-finland/"
                "legislation/terms-of-use"
            ),
        ),
        Preset(
            name="hagstofa",
            label="Statistics Iceland (Hagstofa Íslands)",
            api="v1",
            base_url="https://px.hagstofa.is/pxen/api/v1",
            database=None,
            languages=("en",),
            default_lang="en",
            # ?config answers 100 calls per 10 s; nothing else is published,
            # so the client stays well under it.
            rate_limit=RateLimit(
                requests_per_second=2.0,
                source=(
                    "https://px.hagstofa.is/pxen/api/v1/en/?config "
                    "(maxCalls 100, timeWindow 10; read 2026-12-11); client keeps to 2/s"
                ),
            ),
            max_cells=100_000,
            licence="CC BY 4.0",
            credit="Source: Statistics Iceland",
            terms_url="https://statice.is/publications/open-data-access",
        ),
        Preset(
            name="asub",
            label="Statistics and Research Åland (ÅSUB)",
            api="v1",
            base_url="https://pxweb.asub.ax/PXWeb/api/v1",
            database="Statistik",
            languages=("en", "sv"),
            default_lang="en",
            # ?config answers 10 calls per 10 s.
            rate_limit=RateLimit(
                requests_per_second=0.5,
                source=(
                    "https://pxweb.asub.ax/PXWeb/api/v1/en/?config "
                    "(maxCalls 10, timeWindow 10; read 2026-12-11); client keeps to 0.5/s"
                ),
            ),
            max_cells=100_000,
            licence="not stated (no licence found on asub.ax, 2026-12-11)",
            credit="Source: ÅSUB",
            terms_url="https://www.asub.ax/en/databases",
        ),
        Preset(
            name="statgl",
            label="Statistics Greenland",
            api="v1",
            base_url="https://bank.stat.gl/api/v1",
            database="Greenland",
            languages=("en", "da", "kl"),
            default_lang="en",
            # ?config answers 10,000 calls per 10 s, which is no real limit.
            rate_limit=RateLimit(
                requests_per_second=1.0,
                source=(
                    "https://bank.stat.gl/api/v1/en/?config "
                    "(maxCalls 10000, timeWindow 10; read 2026-12-11); client keeps to 1/s"
                ),
            ),
            max_cells=100_000,
            licence=(
                "use with attribution (stat.gl: data and content may be used with "
                "attribution; no formal licence named, 2026-12-19)"
            ),
            credit="Source: Statistics Greenland",
            terms_url="https://stat.gl/default.asp?lang=EN",
        ),
        Preset(
            name="ssb",
            label="Statistics Norway (SSB)",
            api="v2",
            base_url="https://data.ssb.no/api/pxwebapi/v2",
            database=None,
            languages=("en", "no"),
            default_lang="en",
            # SSB publishes 30 queries a minute per IP address.
            rate_limit=RateLimit(
                per_minute=30,
                source="https://www.ssb.no/en/api/pxwebapiv2 (30 queries a minute per IP)",
            ),
            # /config says maxDataCells 800,000.
            max_cells=800_000,
            licence="CC BY 4.0",
            credit="Source: Statistics Norway",
            terms_url="https://www.ssb.no/en/diverse/lisens",
        ),
    )
}

#: Other names accepted for the presets (country names and English names).
ALIASES: dict[str, str] = {
    "sweden": "scb",
    "finland": "statfin",
    "stat.fi": "statfin",
    "iceland": "hagstofa",
    "statice": "hagstofa",
    "aland": "asub",
    "åland": "asub",
    "greenland": "statgl",
    "norway": "ssb",
}


def get_preset(name: str) -> Preset:
    """
    This function returns a preset by its key or an alias (case-insensitive).

    Args:
        name: A key of :data:`PRESETS` or :data:`ALIASES`.

    Returns:
        The preset.

    Raises:
        ValueError: If no preset has that name.
    """
    key = str(name).strip().lower()
    key = ALIASES.get(key, key)
    if key not in PRESETS:
        msg = (
            f"Unknown preset {name!r}; choose one of {', '.join(PRESETS)} "
            "or pass base_url."
        )
        raise ValueError(msg)
    return PRESETS[key]
