import { KeyRound, LayoutDashboard, Puzzle } from "lucide-react";
import type { OctopUser } from "@/api/modules/auth";
import { navAllowed, userCan } from "@/utils/permissions";
import type { NavItem, NavSection } from "@upstream/layouts/sidebarNav.tsx";

const iconSize = 16;
const iconStroke = 1.8;

/**
 * Every custom nav key MUST be listed here so `sidebarNavLayout.ts` excludes them
 * from `SidebarNavCustomizer` payloads (preventing backend `400 unknown sidebar nav item`
 * errors against upstream's hardcoded `SIDEBAR_NAV_KEYS`) while keeping them always
 * visible in `sectionsFromLayout()`.
 */
export const CUSTOM_NAV_KEYS = [
  "ext-capabilities",
  "ext-zeron-overview",
  "ext-model-grants",
] as const;

export const CUSTOM_NAV_KEY_SET = new Set<string>(CUSTOM_NAV_KEYS);

export function isCustomNavKey(key: string): boolean {
  return CUSTOM_NAV_KEY_SET.has(key);
}

/** Combined Capabilities Hub (Experts + Skills + Connectors) nav item. */
export function buildCapabilitiesNavItem(user: OctopUser | null): NavItem | null {
  if (
    !navAllowed(user, "experts") &&
    !userCan(user, "skills") &&
    !userCan(user, "skill_builtin") &&
    !userCan(user, "agent_plugins") &&
    !navAllowed(user, "connectors")
  ) {
    return null;
  }
  return {
    key: "ext-capabilities",
    path: "/capabilities",
    icon: <Puzzle size={iconSize} strokeWidth={iconStroke} />,
    labelKey: "nav.capabilitiesHub",
    badge: "专家·技能·连接器",
  };
}

/**
 * Ungrouped top-level items injected into the primary sidebar block.
 * Keep Platform Overview admin-only so business users only see daily workspace tools.
 */
export function buildCustomTopNavItems(user: OctopUser | null): NavItem[] {
  if (!user || user.role !== "admin") {
    return [];
  }
  return [
    {
      key: "ext-zeron-overview",
      path: "/zeron-overview",
      icon: <LayoutDashboard size={iconSize} strokeWidth={iconStroke} />,
      labelKey: "nav.zeronOverview",
    },
  ];
}

/** Custom items injected into the existing `admin` sidebar section. */
export function buildCustomAdminNavItems(user: OctopUser | null): NavItem[] {
  if (!userCan(user, "providers")) {
    return [];
  }
  return [
    {
      key: "ext-model-grants",
      path: "/admin/model-grants",
      icon: <KeyRound size={iconSize} strokeWidth={iconStroke} />,
      labelKey: "nav.modelGrants",
    },
  ];
}

/** Optional dedicated custom nav sections appended after upstream sections. */
export function buildCustomNavSections(_user: OctopUser | null): NavSection[] {
  return [];
}
