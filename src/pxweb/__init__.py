"""A typed Python client for PxWeb statistical databases (API v1 and v2).

Presets cover the Nordic statistics offices (Statistics Sweden, Statistics
Finland, Statistics Iceland, ÅSUB, Statistics Greenland, Statistics Norway);
any other PxWeb service works through its base URL.
"""

from __future__ import annotations

# Re-export the public surface so callers can do `from pxweb import PxWebClient`.
from pxweb.client import PxWebClient, list_presets
from pxweb.exceptions import BotChallengeError, PxWebError, PxWebHTTPError
from pxweb.jsonstat import parse_jsonstat2, period_date, to_tidy, to_wide
from pxweb.presets import PRESETS, Preset, get_preset
from pxweb.selection import TableMeta, Variable

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff (the
# client reads it for the User-Agent).
__version__ = "0.1.0"

__all__ = [
    "PRESETS",
    "BotChallengeError",
    "Preset",
    "PxWebClient",
    "PxWebError",
    "PxWebHTTPError",
    "TableMeta",
    "Variable",
    "__version__",
    "get_preset",
    "list_presets",
    "parse_jsonstat2",
    "period_date",
    "to_tidy",
    "to_wide",
]
