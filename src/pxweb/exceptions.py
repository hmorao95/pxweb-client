"""This module defines the exception types raised by the :mod:`pxweb` package."""

from __future__ import annotations  # For postponed evaluation of annotations


class PxWebError(Exception):
    """This class is the base class for all errors raised by this package."""


class PxWebHTTPError(PxWebError):
    """This class is raised when a PxWeb service answers with an error status."""

    def __init__(self, status_code: int, url: str, detail: str = "") -> None:
        """
        This method stores the request context next to the message.

        Args:
            status_code: The HTTP status.
            url: The URL that failed.
            detail: The service's own message (a Problem JSON ``title`` and
                ``detail`` in API v2, a short text in v1), if any.
        """
        self.status_code = status_code
        self.url = url
        self.detail = detail
        text = f": {detail}" if detail else ""
        super().__init__(f"PxWeb request to {url} failed [{status_code}]{text}")


class BotChallengeError(PxWebError):
    """
    This class is raised when a service answers with a web page instead of the API.

    A bot challenge, a CAPTCHA or a block page: the client does not try to get
    past it. Wait, slow down, or open the URL in a browser.
    """

    def __init__(self, url: str, status_code: int) -> None:
        """
        This method records where the page came from.

        Args:
            url: The URL that answered with HTML.
            status_code: Its HTTP status.
        """
        self.url = url
        self.status_code = status_code
        super().__init__(
            f"{url} answered [{status_code}] with an HTML page, not the API's "
            "JSON: possibly a bot challenge or a block. The client does not "
            "try to get past it; slow down, try later or open the URL in a "
            "browser."
        )
