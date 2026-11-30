import {
  readStoredAppearance as upstreamReadStoredAppearance,
  writeStoredAppearance,
  userAppearanceStorageKey,
  type StoredAppearance,
  type ThemePreference,
} from "@upstream/styles/appearanceStorage.ts";
import {
  LEGACY_PALETTE_STORAGE_KEY,
  THEME_STORAGE_KEY,
} from "@/styles/themePalettes";

export { writeStoredAppearance, userAppearanceStorageKey };
export type { StoredAppearance, ThemePreference };

const ZERON_DEFAULT_COLOR = "#1677ff";

const CUSTOM_DEFAULT: StoredAppearance = {
  preference: "system",
  palette: "custom",
  customColor: ZERON_DEFAULT_COLOR,
};

function hasExplicitPalette(): boolean {
  try {
    if (localStorage.getItem(LEGACY_PALETTE_STORAGE_KEY)) return true;
    const raw = localStorage.getItem(THEME_STORAGE_KEY);
    if (!raw || raw.charAt(0) !== "{") return false;
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    return typeof parsed?.palette === "string" && parsed.palette.length > 0;
  } catch {
    return false;
  }
}

export function defaultAppearance(): StoredAppearance {
  return { ...CUSTOM_DEFAULT };
}

export function readStoredAppearance(
  userId?: number | null,
): StoredAppearance {
  if (typeof userId === "number") {
    try {
      if (!localStorage.getItem(userAppearanceStorageKey(userId))) {
        return defaultAppearance();
      }
    } catch {
      return defaultAppearance();
    }
    return upstreamReadStoredAppearance(userId);
  }
  // Pre-auth (/login, /setup, boot, & Desktop ?octopTheme= first paint which writes
  // {"preference":...} without palette): preserve preference, apply ZERON Sapphire default.
  const base = upstreamReadStoredAppearance();
  if (!hasExplicitPalette()) {
    return { ...CUSTOM_DEFAULT, preference: base.preference };
  }
  return base;
}

export function loadAppearanceOnBoot(): StoredAppearance {
  const appearance = readStoredAppearance();
  writeStoredAppearance(appearance);
  return appearance;
}
