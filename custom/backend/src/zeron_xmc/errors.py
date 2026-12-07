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


def project_not_found_error(project_id: str) -> ZeronXmcError:
    """Standard 404 error for an unknown or unauthorized project workspace."""
    return ZeronXmcError(
        code="PROJECT_NOT_FOUND",
        message_zh="未找到该项目空间，或当前账号无访问权限。",
        message_en="Project workspace not found or not accessible.",
        status=404,
        details={"project_id": project_id},
    )


def desktop_workspace_offline_error(
    *,
    project_id: str,
    project_name: str = "",
) -> ZeronXmcError:
    """Standard 409 error raised when a local project's desktop tunnel is offline."""
    label = f"「{project_name}」" if project_name else ""
    en_label = f" '{project_name}'" if project_name else ""
    return ZeronXmcError(
        code="DESKTOP_WORKSPACE_OFFLINE",
        message_zh=(
            f"当前项目{label}绑定的本地文件夹未连接。"
            "请打开桌面端并授权该目录，或在输入框切换为云端继续对话。"
        ),
        message_en=(
            f"The local folder bound to project{en_label} is offline. "
            "Open the desktop client, rebind the folder on this device, or switch to cloud mode."
        ),
        status=409,
        details={"project_id": project_id, "project_name": project_name},
    )
