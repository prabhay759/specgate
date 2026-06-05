"""Fixture: always-failing check."""
import pytest


def test_always_fails():
    assert False, "criterion not satisfied"
