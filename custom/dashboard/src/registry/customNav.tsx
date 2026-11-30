import { LayoutDashboard } from "lucide-react";
import type { OctopUser } from "@/api/modules/auth";
import type { NavItem, NavSection } from "@upstream/layouts/sidebarNav.tsx";

const iconSize = 16;
const iconStroke = 1.8;

/**
 * Every custom nav key MUST be listed here so `sidebarNavLayout.ts` excludes them
 * from `SidebarNavCustomizer` payloads (preventing backend `400 unknown sidebar nav item`
 * errors against upstream's hardcoded `SIDEBAR_NAV_KEYS`) while keeping them always
 * visible in `sectionsFromLayout()`.
 */
export const CUSTOM_NAV_KEYS = ["ext-zeron-overview"] as const;

export const CUSTOM_NAV_KEY_SET = new Set<string>(CUSTOM_NAV_KEYS);

export function isCustomNavKey(key: string): boolean {
  return CUSTOM_NAV_KEY_SET.has(key);
}

/** Ungrouped top-level items injected into the primary sidebar block. */
export function buildCustomTopNavItems(_user: OctopUser | null): NavItem[] {
  return [
    {
      key: "ext-zeron-overview",
      path: "/zeron-overview",
      icon: <LayoutDashboard size={iconSize} strokeWidth={iconStroke} />,
      labelKey: "nav.zeronOverview",
    },
  ];
}

/** Optional dedicated custom nav sections appended after upstream sections. */
export function buildCustomNavSections(_user: OctopUser | null): NavSection[] {
  return [];
}
