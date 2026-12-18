"""
This module holds smoke tests against the real services (deselected by default).

Run with ``uv run pytest -m live --no-cov``. Each sends two or three small
requests.
"""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For the live marker

from pxweb import PxWebClient  # For the client under test

pytestmark = pytest.mark.live


def test_scb_v2_live():
    """This function checks that Statistics Sweden's CPI comes back for the last three months."""
    with PxWebClient("scb") as client:
        frame = client.data("TAB6596", {"ContentsCode": "00000808", "Tid": "top(3)"})
    assert len(frame) == 3


def test_statfin_v1_live():
    """This function checks that Statistics Finland's CPI comes back for the last two months, one base."""
    with PxWebClient("statfin") as client:
        frame = client.data(
            "khi/11xs.px", {"time": "top(2)", "contentscode": "ip_0_2025"}
        )
    assert len(frame) == 2
