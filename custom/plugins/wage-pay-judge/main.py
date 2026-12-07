"""Octop skill plugin entry point for wage-pay-judge."""

from __future__ import annotations

from typing import Any


def setup(ctx: Any) -> None:
    """Register the bundled skill tree with octop-harness."""
    ctx.skills("skills")
