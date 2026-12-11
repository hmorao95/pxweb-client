"""Shared pytest fixtures for the pxweb test suite.

The JSON files in ``tests/fixtures`` are answers of Statistics Sweden (v2),
Statistics Finland and Statistics Iceland (v1), recorded on 2026-12-11 and
trimmed (see ``tests/fixtures/NOTICE.md``). Other answers are built in the
tests.
"""

from __future__ import annotations

import copy
import json
import logging
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
import responses
import wrapkit.http

import pxweb.client
from pxweb import PxWebClient
from pxweb.__main__ import _CLI_HANDLER_FLAG

if TYPE_CHECKING:
    from collections.abc import Iterator

#: The API roots the mocked routes are registered under.
SCB = "https://statistikdatabasen.scb.se/api/v2"
STATFIN = "https://pxdata.stat.fi/PxWeb/api/v1"
HAGSTOFA = "https://px.hagstofa.is/pxen/api/v1"

FIXTURES = Path(__file__).parent / "fixtures"

_LOADED: dict[str, Any] = {}


def load(name: str) -> Any:
    """Return a fresh copy of a fixture.

    Args:
        name: The file name without ``.json``.

    Returns:
        The decoded JSON.
    """
    if name not in _LOADED:
        _LOADED[name] = json.loads((FIXTURES / f"{name}.json").read_text("utf-8"))
    return copy.deepcopy(_LOADED[name])


def add_json(
    method: str,
    url: str,
    payload: Any,
    *,
    status: int = 200,
    match: list[Any] | None = None,
) -> None:
    """Register a JSON answer.

    Args:
        method: ``GET`` or ``POST``.
        url: The URL (query strings are matched loosely unless ``match``).
        payload: The JSON, or a fixture name.
        status: The HTTP status.
        match: ``responses`` matchers.
    """
    data = load(payload) if isinstance(payload, str) else payload
    responses.add(
        method,
        url,
        body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        status=status,
        content_type="application/json; charset=utf-8",
        match=match or [],
    )


def body_of(call_index: int) -> Any:
    """Return the decoded JSON body of a recorded request.

    Args:
        call_index: The position in ``responses.calls``.

    Returns:
        The decoded body.
    """
    body = responses.calls[call_index].request.body
    assert body is not None
    return json.loads(body)


@pytest.fixture
def scb() -> Iterator[PxWebClient]:
    """Return a Statistics Sweden (v2) client."""
    with PxWebClient("scb") as client:
        yield client


@pytest.fixture
def statfin() -> Iterator[PxWebClient]:
    """Return a Statistics Finland (v1) client."""
    with PxWebClient("statfin") as client:
        yield client


@pytest.fixture
def hagstofa() -> Iterator[PxWebClient]:
    """Return a Statistics Iceland (v1, no default database) client."""
    with PxWebClient("iceland") as client:
        yield client


@pytest.fixture(autouse=True)
def _reset_package_logger() -> Iterator[None]:
    """Undo any CLI logging setup a test made."""
    yield
    log = logging.getLogger("pxweb")
    for handler in list(log.handlers):
        if getattr(handler, _CLI_HANDLER_FLAG, False):
            log.removeHandler(handler)
            handler.close()
    log.setLevel(logging.NOTSET)


@pytest.fixture(autouse=True)
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the throttle's and the retry loop's sleeps instead of sleeping.

    The throttle's history is shared per host, so it is cleared too.

    Returns:
        The seconds each sleep asked for, in order.
    """
    recorded: list[float] = []
    fake_time = SimpleNamespace(
        sleep=recorded.append, monotonic=time.monotonic, time=time.time
    )
    monkeypatch.setattr(wrapkit.http, "time", fake_time)
    monkeypatch.setattr(pxweb.client, "time", fake_time)
    monkeypatch.setattr(wrapkit.http, "_SHARED", {})
    return recorded
