"""Database migrations and repositories for the ZERON 薪莫愁 extension."""

from __future__ import annotations

from zeron_xmc.db.migrate import VERSION_TABLE, ExtensionMigrator, is_missing_table_error
from zeron_xmc.db.repos import (
    AuditEventRecord,
    AuditEventRepo,
    BrandingSettingsRecord,
    BrandingSettingsRepo,
    UserProfileExtraRecord,
    UserProfileExtraRepo,
)

__all__ = [
    "AuditEventRecord",
    "AuditEventRepo",
    "BrandingSettingsRecord",
    "BrandingSettingsRepo",
    "ExtensionMigrator",
    "UserProfileExtraRecord",
    "UserProfileExtraRepo",
    "VERSION_TABLE",
    "is_missing_table_error",
]
