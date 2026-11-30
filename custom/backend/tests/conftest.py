"""Shared pytest fixtures for ZERON 薪莫愁 extension tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from octop.infra.extensions import extension_public_paths, load_extensions

from zeron_xmc.extension import extension


@pytest.fixture(autouse=True)
def _reset_extension_caches() -> Iterator[None]:
    """Ensure clean extension discovery and migrator caches per test."""
    load_extensions.cache_clear()
    extension_public_paths.cache_clear()
    extension.migrator.invalidate()
    yield
    extension.migrator.invalidate()
    load_extensions.cache_clear()
    extension_public_paths.cache_clear()
