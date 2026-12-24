"""
This module exposes a typed Python client for PxWeb statistical databases (API v1 and v2).

Presets cover the Nordic statistics offices (Statistics Sweden, Statistics
Finland, Statistics Iceland, ÅSUB, Statistics Greenland, Statistics Norway);
any other PxWeb service works through its base URL.
"""

from __future__ import annotations  # For postponed evaluation of annotations

# Re-export the public surface so callers can do `from pxweb import PxWebClient`.
from pxweb.client import PxWebClient, list_presets  # For re-exporting the client tools
from pxweb.exceptions import (
    BotChallengeError,  # For re-exporting the bot-page error
    PxWebError,  # For re-exporting the base error
    PxWebHTTPError,  # For re-exporting the HTTP error
)
from pxweb.jsonstat import (
    parse_jsonstat2,  # For re-exporting the JSON-stat parser
    period_date,  # For re-exporting the period date helper
    to_tidy,  # For re-exporting the tidy reshape
    to_wide,  # For re-exporting the wide pivot
)
from pxweb.presets import PRESETS, Preset, get_preset  # For re-exporting the presets
from pxweb.selection import TableMeta, Variable  # For re-exporting the metadata types

# Keep in sync with [project.version] in pyproject.toml and CITATION.cff (the
# client reads it for the User-Agent).
__version__ = "0.2.1"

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
