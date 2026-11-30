import {
  buildNavSections as upstreamBuildNavSections,
  type NavItem,
  type NavSection,
} from "@upstream/layouts/sidebarNav.tsx";
import type { OctopUser } from "@/api/modules/auth";
import {
  buildCustomNavSections,
  buildCustomTopNavItems,
} from "@custom/registry/customNav";

export {
  EXPANDED_WIDTH,
  COLLAPSED_WIDTH,
  SIDEBAR_NAV_KEYS,
  BUILTIN_NAV_GROUP_IDS,
  SIDEBAR_GROUPED_NAV_KEYS,
  isBuiltinNavGroupId,
  builtinNavGroupLabelKey,
  navSectionLabel,
  isGroupedNavKey,
  type NavItem,
  type NavSection,
} from "@upstream/layouts/sidebarNav.tsx";

export function buildNavSections(
  user: OctopUser | null,
  opts?: { mobileEnabled?: boolean },
): NavSection[] {
  const sections = upstreamBuildNavSections(user, opts).map((section) => ({
    ...section,
    items: [...section.items],
  }));

  const customTopItems: NavItem[] = buildCustomTopNavItems(user);
  if (customTopItems.length > 0) {
    const ungroupedIndex = sections.findIndex((s) => !s.id);
    if (ungroupedIndex >= 0) {
      const top = sections[ungroupedIndex];
      const chatIdx = top.items.findIndex((item) => item.key === "chat");
      if (chatIdx >= 0) {
        top.items.splice(chatIdx + 1, 0, ...customTopItems);
      } else {
        top.items.unshift(...customTopItems);
      }
    } else {
      sections.unshift({ items: customTopItems });
    }
  }

  const customSections = buildCustomNavSections(user);
  if (customSections.length > 0) {
    sections.push(...customSections);
  }

  return sections;
}
