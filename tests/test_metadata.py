"""Packaging metadata checks: versions agree and the package ships typed."""

from __future__ import annotations

import logging
from pathlib import Path

import pxweb
from pxweb.client import VERSION

# Repository root (this file lives in ``tests/``).
ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    """Return the ``version`` declared in ``pyproject.toml``."""
    pyproject = (ROOT / "pyproject.toml").read_text("utf-8")
    return next(
        line.split('"')[1]
        for line in pyproject.splitlines()
        if line.startswith("version = ")
    )


def test_versions_agree():
    """pyproject, CITATION.cff, the README, __version__ and the User-Agent agree."""
    version = _pyproject_version()
    assert f'version: "{version}"' in (ROOT / "CITATION.cff").read_text("utf-8")
    assert f"(version {version})" in (ROOT / "README.md").read_text("utf-8")
    assert pxweb.__version__ == version
    assert version == VERSION


def test_package_is_typed():
    """The PEP 561 ``py.typed`` marker ships with the package."""
    assert (ROOT / "src" / "pxweb" / "py.typed").is_file()


def test_public_api():
    """Everything in ``__all__`` is importable from the package."""
    for name in pxweb.__all__:
        assert hasattr(pxweb, name)


def test_library_is_silent_by_default():
    """The package logger only has a NullHandler."""
    log = logging.getLogger("pxweb")
    assert any(isinstance(h, logging.NullHandler) for h in log.handlers)
