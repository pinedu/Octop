import {
  loadAppearanceOnBoot,
  type ThemePreference,
} from "@/styles/appearanceStorage";
import { getDesktopBridge, isDesktopShell } from "@/utils/desktopBridge";
import { getZeronDesktopBridge } from "@custom/types/desktopWorkspace";

const DEFAULT_BG_HEX: Record<"light" | "dark", string> = {
  light: "#f3f6fb",
  dark: "#0b0f17",
};

function cssColorToHex6(raw: string): string | undefined {
  const trimmed = raw.trim();
  if (/^#[0-9a-fA-F]{6}$/.test(trimmed)) {
    return trimmed.toLowerCase();
  }
  const shortHex = /^#([0-9a-fA-F]{3})$/.exec(trimmed);
  if (shortHex) {
    const [r, g, b] = shortHex[1].split("");
    return `#${r}${r}${g}${g}${b}${b}`.toLowerCase();
  }
  const rgbMatch = /^rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})/.exec(
    trimmed,
  );
  if (rgbMatch) {
    const toHex = (n: string) =>
      Math.max(0, Math.min(255, Number(n)))
        .toString(16)
        .padStart(2, "0");
    return `#${toHex(rgbMatch[1])}${toHex(rgbMatch[2])}${toHex(rgbMatch[3])}`;
  }
  return undefined;
}

function resolveCurrentBackgroundHex(mode: "light" | "dark"): string {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return DEFAULT_BG_HEX[mode];
  }
  try {
    const computed = window.getComputedStyle(document.documentElement);
    const fromLayout = cssColorToHex6(
      computed.getPropertyValue("--fn-bg-layout"),
    );
    if (fromLayout) return fromLayout;
  } catch {
    // Fallback below when styles are not yet attached.
  }
  return DEFAULT_BG_HEX[mode];
}

/**
 * Push the global theme to whichever desktop shell hosts the page (local
 * sidecar `octopDesktop` or remote enterprise client `zeronDesktop`) so the
 * native window background and caption glyphs always stay in sync.
 */
export function applyNativeWindowChrome(
  mode: "light" | "dark",
  scheme: ThemePreference,
  backgroundColor?: string,
): void {
  const resolvedBg =
    (backgroundColor ? cssColorToHex6(backgroundColor) : undefined) ??
    resolveCurrentBackgroundHex(mode);

  if (isDesktopShell()) {
    getDesktopBridge()?.setWindowChrome?.({ mode, scheme });
  }
  getZeronDesktopBridge()?.setWindowChrome?.({
    mode,
    scheme,
    backgroundColor: resolvedBg,
  });
}

/**
 * Pre-paint theme handshake invoked before React mounts.
 */
export function bootNativeWindowChrome(
  prefersDark: boolean = window.matchMedia("(prefers-color-scheme: dark)")
    .matches,
): void {
  if (!isDesktopShell() && !getZeronDesktopBridge()) return;
  const { preference } = loadAppearanceOnBoot();
  const mode =
    preference === "system" ? (prefersDark ? "dark" : "light") : preference;
  applyNativeWindowChrome(mode, preference, DEFAULT_BG_HEX[mode]);
}
