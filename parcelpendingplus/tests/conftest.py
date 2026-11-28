"""Pytest configuration for the Parcel Pending client tests."""

from __future__ import annotations

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """Register the live-account marker."""
    config.addinivalue_line(
        "markers",
        "live: calls the real Parcel Pending API using env credentials",
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Run coroutine tests without requiring a repo-root pytest config."""
    for item in items:
        if item.get_closest_marker("asyncio") is None:
            item.add_marker(pytest.mark.asyncio)
