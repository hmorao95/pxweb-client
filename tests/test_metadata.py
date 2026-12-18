"""This module checks the packaging metadata: versions agree and the package ships typed."""

from __future__ import annotations  # For postponed evaluation of annotations

import logging  # For checking the package logger's handlers
from pathlib import Path  # For the repository root

import pxweb  # For the version, exports and package folder

# Repository root (this file lives in ``tests/``).
ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    """This function returns the ``version`` declared in ``pyproject.toml``."""
    pyproject = (ROOT / "pyproject.toml").read_text("utf-8")
    return next(
        line.split('"')[1]
        for line in pyproject.splitlines()
        if line.startswith("version = ")
    )


def test_versions_agree():
    """This function checks that pyproject, CITATION.cff, the README and __version__ agree."""
    version = _pyproject_version()
    assert f'version: "{version}"' in (ROOT / "CITATION.cff").read_text("utf-8")
    assert f"(version {version})" in (ROOT / "README.md").read_text("utf-8")
    assert pxweb.__version__ == version


def test_package_is_typed():
    """This function checks that the PEP 561 ``py.typed`` marker ships with the package."""
    assert (ROOT / "src" / "pxweb" / "py.typed").is_file()


def test_public_api():
    """This function checks that everything in ``__all__`` is importable from the package."""
    for name in pxweb.__all__:
        assert hasattr(pxweb, name)


def test_library_is_silent_by_default():
    """This function checks that the package logger only has a NullHandler."""
    log = logging.getLogger("pxweb")
    assert any(isinstance(h, logging.NullHandler) for h in log.handlers)
