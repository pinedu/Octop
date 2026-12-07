import {
  editorFromCatalog as upstreamEditorFromCatalog,
  sectionsFromLayout as upstreamSectionsFromLayout,
  visibleEditorGroups as upstreamVisibleEditorGroups,
  type SidebarNavEditorState,
  type SidebarNavGroup,
  type SidebarNavLayout,
} from "@upstream/layouts/sidebarNavLayout.ts";
import type { NavItem, NavSection } from "@upstream/layouts/sidebarNav.tsx";
import { CUSTOM_NAV_KEY_SET } from "@custom/registry/customNav";

export {
  catalogItems,
  preservedPlacements,
  layoutFromEditor,
  placeItem,
  moveGroup,
  createGroup,
  renameGroup,
  deleteGroup,
  nextGroupName,
  newNavGroupId,
  groupNameMissing,
  type SidebarNavGroup,
  type SidebarNavItemPlacement,
  type SidebarNavLayout,
  type SidebarNavEditorState,
  type SidebarNavItemZone,
} from "@upstream/layouts/sidebarNavLayout.ts";

function stripCustomSections(sections: NavSection[]): NavSection[] {
  const upstreamOnly: NavSection[] = [];
  for (const section of sections) {
    const items = section.items.filter(
      (item) => !CUSTOM_NAV_KEY_SET.has(item.key),
    );
    if (items.length > 0) {
      upstreamOnly.push({ ...section, items });
    }
  }
  return upstreamOnly;
}

/**
 * Filter custom nav keys out of the SidebarNavCustomizer editor model so
 * `PATCH /api/preferences` only submits upstream `SIDEBAR_NAV_KEYS` and
 * never triggers backend `400 unknown sidebar nav item`.
 */
export function editorFromCatalog(
  sections: NavSection[],
  layout: SidebarNavLayout | null,
): SidebarNavEditorState {
  return upstreamEditorFromCatalog(stripCustomSections(sections), layout);
}

export function visibleEditorGroups(
  state: SidebarNavEditorState,
  sections: NavSection[],
): SidebarNavGroup[] {
  return upstreamVisibleEditorGroups(state, stripCustomSections(sections));
}

/**
 * Always surface custom nav entries — even for users who previously saved a
 * custom `sidebar_nav` preference before custom extensions were added.
 */
export function sectionsFromLayout(
  sections: NavSection[],
  layout: SidebarNavLayout | null,
): NavSection[] {
  if (!layout) return sections;

  const customTopItems: NavItem[] = [];
  const customNamedSections: NavSection[] = [];

  for (const section of sections) {
    const customItems = section.items.filter((item) =>
      CUSTOM_NAV_KEY_SET.has(item.key),
    );
    if (customItems.length === 0) continue;
    if (!section.id) {
      customTopItems.push(...customItems);
    } else {
      customNamedSections.push({ ...section, items: customItems });
    }
  }

  const resolved = upstreamSectionsFromLayout(
    stripCustomSections(sections),
    layout,
  ).map((section) => ({
    ...section,
    items: [...section.items],
  }));

  if (customTopItems.length > 0) {
    const ungroupedIndex = resolved.findIndex((s) => !s.id);
    if (ungroupedIndex >= 0) {
      const top = resolved[ungroupedIndex];
      const chatIdx = top.items.findIndex((item) => item.key === "chat");
      if (chatIdx >= 0) {
        top.items.splice(chatIdx + 1, 0, ...customTopItems);
      } else {
        top.items.unshift(...customTopItems);
      }
    } else {
      resolved.unshift({ items: customTopItems });
    }
  }

  for (const customSec of customNamedSections) {
    const existing = resolved.find((s) => s.id && s.id === customSec.id);
    if (existing) {
      const modelsIdx = existing.items.findIndex(
        (item) => item.key === "models",
      );
      if (customSec.id === "admin" && modelsIdx >= 0) {
        existing.items.splice(modelsIdx + 1, 0, ...customSec.items);
      } else {
        existing.items.push(...customSec.items);
      }
    } else {
      resolved.push(customSec);
    }
  }

  return resolved;
}
