"""
This module is a quick start that searches, inspects and fetches a table from two offices.

Run with ``uv run python examples/quickstart.py``; it calls the live services.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from pxweb import PxWebClient  # For the client that queries the two offices

with PxWebClient("scb") as scb:
    print(scb.search("consumer price index", limit=5))
    print(scb.variables("TAB6596"))
    print(scb.data("TAB6596", {"ContentsCode": "00000808", "Tid": "top(6)"}, wide=True))

with PxWebClient("statfin") as statfin:
    print(statfin.data("khi/11xs.px", {"time": "top(6)", "contentscode": "ip_0_2025"}))
