"""Extension-scoped errors rendered in Octop's standard JSON error envelope."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from octop.infra.utils.locale import Locale, normalize_locale


@dataclass
class ZeronXmcError(Exception):
    """Structured error that avoids colliding with upstream ``ErrorCode``."""

    code: str
    message_zh: str
    message_en: str
    status: int = 400
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message_en)

    def localized_message(self, locale: str | Locale = "zh") -> str:
        return self.message_zh if normalize_locale(str(locale)) == "zh" else self.message_en

    def to_envelope(self, *, locale: str | Locale = "zh") -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.localized_message(locale),
                "details": self.details,
            }
        }
