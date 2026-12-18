"""This module tests the exception types in :mod:`pxweb.exceptions`."""

from __future__ import annotations  # For postponed evaluation of annotations

from pxweb.exceptions import (
    BotChallengeError,  # For the bot-page error
    PxWebError,  # For the base error
    PxWebHTTPError,  # For the HTTP error
)


def test_errors_share_a_base():
    """This function checks that every package error derives from PxWebError."""
    assert issubclass(PxWebHTTPError, PxWebError)
    assert issubclass(BotChallengeError, PxWebError)


def test_http_error_keeps_its_context():
    """This function checks that PxWebHTTPError keeps the status, URL and detail as attributes."""
    error = PxWebHTTPError(404, "https://example.test/tables/X", "Not found")
    assert (error.status_code, error.url, error.detail) == (
        404,
        "https://example.test/tables/X",
        "Not found",
    )
    assert (
        str(error)
        == "PxWeb request to https://example.test/tables/X failed [404]: Not found"
    )


def test_http_error_without_detail():
    """This function checks that without a detail, the message ends at the status."""
    error = PxWebHTTPError(500, "https://example.test/x")
    assert str(error) == "PxWeb request to https://example.test/x failed [500]"


def test_challenge_keeps_url_and_status():
    """This function checks that BotChallengeError records where the page came from."""
    error = BotChallengeError("https://example.test/x", 403)
    assert (error.url, error.status_code) == ("https://example.test/x", 403)
    assert "does not try to get past it" in str(error)
