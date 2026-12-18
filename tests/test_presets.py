"""This module tests the service presets in :mod:`pxweb.presets`."""

from __future__ import annotations  # For postponed evaluation of annotations

import pytest  # For the expected error

from pxweb.presets import get_preset  # For the preset lookup under test


def test_presets():
    """This function checks that presets are found by key or alias; unknown names are refused."""
    assert get_preset("Sweden").name == "scb"
    assert get_preset("åland").name == "asub"
    with pytest.raises(ValueError, match="Unknown preset 'mars'"):
        get_preset("mars")
