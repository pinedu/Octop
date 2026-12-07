"""Database migrations and repositories for the ZERON 薪莫愁 extension."""

from __future__ import annotations

from zeron_xmc.db.migrate import VERSION_TABLE, ExtensionMigrator, is_missing_table_error
from zeron_xmc.db.repos import (
    AuditEventRecord,
    AuditEventRepo,
    BrandingSettingsRecord,
    BrandingSettingsRepo,
    PlatformStateRepo,
    UserModelGrantRecord,
    UserModelGrantRepo,
    UserProfileExtraRecord,
    UserProfileExtraRepo,
    UserUiPreferencesRecord,
    UserUiPreferencesRepo,
)

__all__ = [
    "AuditEventRecord",
    "AuditEventRepo",
    "BrandingSettingsRecord",
    "BrandingSettingsRepo",
    "ExtensionMigrator",
    "PlatformStateRepo",
    "UserModelGrantRecord",
    "UserModelGrantRepo",
    "UserProfileExtraRecord",
    "UserProfileExtraRepo",
    "UserUiPreferencesRecord",
    "UserUiPreferencesRepo",
    "VERSION_TABLE",
    "is_missing_table_error",
]
