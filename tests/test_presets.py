"""Tests for the service presets in :mod:`pxweb.presets`."""

from __future__ import annotations

import pytest

from pxweb.presets import get_preset


def test_presets():
    """Presets are found by key or alias; unknown names are refused."""
    assert get_preset("Sweden").name == "scb"
    assert get_preset("åland").name == "asub"
    with pytest.raises(ValueError, match="Unknown preset 'mars'"):
        get_preset("mars")
