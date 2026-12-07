"""Octop skill plugin entry point for month-report-builder."""

from __future__ import annotations

from typing import Any


def setup(ctx: Any) -> None:
    """Register the bundled skill tree with octop-harness."""
    ctx.skills("skills")
