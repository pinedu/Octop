import {
  LAYOUT_MODE_KEY,
  MINIMAL_NAV_PANE_KEY,
  saveLayoutMode,
  loadMinimalNavPane,
  saveMinimalNavPane,
  type LayoutMode,
  type MinimalNavPane,
} from "@upstream/layouts/layoutModeStorage.ts";

export {
  LAYOUT_MODE_KEY,
  MINIMAL_NAV_PANE_KEY,
  saveLayoutMode,
  loadMinimalNavPane,
  saveMinimalNavPane,
  type LayoutMode,
  type MinimalNavPane,
};

/**
 * Default ZERON 薪莫愁 Desktop to the unified single-sidebar layout (View 1)
 * while still honoring an explicit user override in localStorage.
 */
export function loadLayoutMode(): LayoutMode {
  try {
    const raw = localStorage.getItem(LAYOUT_MODE_KEY);
    if (raw === "minimal" || raw === "classic") return raw;
  } catch {
    /* ignore */
  }
  return "minimal";
}
