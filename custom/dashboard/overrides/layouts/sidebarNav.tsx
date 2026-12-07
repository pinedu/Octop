import {
  buildNavSections as upstreamBuildNavSections,
  type NavItem,
  type NavSection,
} from "@upstream/layouts/sidebarNav.tsx";
import type { OctopUser } from "@/api/modules/auth";
import { userCan } from "@/utils/permissions";
import {
  buildCapabilitiesNavItem,
  buildCustomAdminNavItems,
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
  const rawSections = upstreamBuildNavSections(user, opts).map((section) => ({
    ...section,
    items: [...section.items],
  }));

  // 1. Extract knowledge-bases so View-1 primary block carries the exact clean
  //    daily workspace quartet: Chat, Automation (/tasks), Capabilities Hub
  //    (merged Experts + Connectors), Knowledge Bases.
  const hasExtraPersonalization = Boolean(
    userCan(user, "subagents") ||
      userCan(user, "tools") ||
      userCan(user, "mbti") ||
      userCan(user, "memory") ||
      userCan(user, "channels"),
  );

  let knowledgeItem: NavItem | null = null;
  const sections: NavSection[] = [];
  for (const section of rawSections) {
    const filtered: NavItem[] = [];
    for (const item of section.items) {
      if (item.key === "experts" || item.key === "connectors") {
        // Consolidated into `ext-capabilities`
        continue;
      }
      if (item.key === "personalization" && !hasExtraPersonalization) {
        // Skills & Agent Plugins are consolidated into `ext-capabilities` -> 技能管理
        continue;
      }
      if (item.key === "knowledge-bases") {
        knowledgeItem = item;
        continue;
      }
      filtered.push(item);
    }
    if (filtered.length > 0 || !section.id) {
      sections.push({ ...section, items: filtered });
    }
  }

  let topSection = sections.find((s) => !s.id);
  if (!topSection) {
    topSection = { items: [] };
    sections.unshift(topSection);
  }

  const capabilitiesItem = buildCapabilitiesNavItem(user);
  const customTopItems = buildCustomTopNavItems(user);

  // Desired primary order: chat -> tasks (自动化) -> ext-capabilities (能力中心) -> knowledge-bases (知识库) -> remaining
  const orderedPrimary: NavItem[] = [];
  const takeByKey = (key: string) => {
    const idx = topSection!.items.findIndex((item) => item.key === key);
    if (idx >= 0) {
      const [found] = topSection!.items.splice(idx, 1);
      orderedPrimary.push(found);
    }
  };
  takeByKey("chat");
  takeByKey("tasks");
  if (capabilitiesItem) orderedPrimary.push(capabilitiesItem);
  if (knowledgeItem) orderedPrimary.push(knowledgeItem);
  orderedPrimary.push(...topSection.items);
  topSection.items = orderedPrimary;

  // Put admin-only Platform Overview into admin section (or top of admin) so
  // primary daily-driver nav stays clean and compact like View 1.
  const customAdminItems: NavItem[] = [
    ...customTopItems,
    ...buildCustomAdminNavItems(user),
  ];
  if (customAdminItems.length > 0) {
    const adminSection = sections.find((s) => s.id === "admin");
    if (adminSection) {
      const overview = customAdminItems.filter(
        (i) => i.key === "ext-zeron-overview",
      );
      const restAdmin = customAdminItems.filter(
        (i) => i.key !== "ext-zeron-overview",
      );
      if (overview.length > 0) {
        adminSection.items.unshift(...overview);
      }
      const modelsIdx = adminSection.items.findIndex(
        (item) => item.key === "models",
      );
      if (modelsIdx >= 0 && restAdmin.length > 0) {
        adminSection.items.splice(modelsIdx + 1, 0, ...restAdmin);
      } else if (restAdmin.length > 0) {
        adminSection.items.push(...restAdmin);
      }
    } else {
      sections.push({
        id: "admin",
        groupKey: "nav.admin",
        items: customAdminItems,
      });
    }
  }

  const customSections = buildCustomNavSections(user);
  if (customSections.length > 0) {
    sections.push(...customSections);
  }

  return sections;
}
