import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

/**
 * Shared window-chrome helpers for the ZERON 薪莫愁 Electron remote client.
 * Kept pure (no direct Electron runtime imports) so unit tests run directly
 * under `node --test`.
 */

export type ThemeMode = "light" | "dark";
export type ThemeScheme = "system" | "light" | "dark";

export interface DesktopChromeThemePayload {
  mode: ThemeMode;
  scheme?: ThemeScheme;
  backgroundColor?: string;
}

export interface PersistedWindowTheme {
  scheme: ThemeScheme;
  backgroundColor?: string;
}

export interface ResolvedWindowTheme {
  mode: ThemeMode;
  scheme: ThemeScheme;
  backgroundColor: string;
}

export const DESKTOP_WINDOW_COMMANDS = [
  "reload",
  "switch-server",
  "check-updates",
  "install-update",
  "about",
  "quit",
] as const;

export type DesktopWindowCommandId = (typeof DESKTOP_WINDOW_COMMANDS)[number];

/** Matches upstream Windows caption overlay height (`WINDOWS_CAPTION_HEIGHT`). */
export const TITLE_BAR_HEIGHT = 32;

/** Transparent overlay so the themed HTML titlebar paints seamlessly behind `- □ ×`. */
export const TITLE_BAR_OVERLAY_COLOR = "#00000000";

/** Default window backgrounds aligned with `custom-tokens.css` (`--fn-bg-layout`). */
export const DEFAULT_WINDOW_BACKGROUND: Record<ThemeMode, string> = {
  light: "#f3f6fb",
  dark: "#0b0f17",
};

/** Obsidian surface background shared by frameless Server Connect & Scheme A Login. */
export const OBSIDIAN_SURFACE_BACKGROUND = "#03060e";

/** High-contrast caption button glyph colors matching light/dark global theme. */
export const TITLE_BAR_SYMBOL_COLOR: Record<ThemeMode, string> = {
  light: "#1f2937",
  dark: "#e5e7eb",
};

/** macOS traffic-light position inside the top band. */
export const MAC_TRAFFIC_LIGHT_POSITION = {
  x: 12,
  y: 8,
} as const;

const HEX6_RE = /^#[0-9a-fA-F]{6}$/;

export function normalizeHex6(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  return HEX6_RE.test(trimmed) ? trimmed.toLowerCase() : undefined;
}

export function defaultWindowBackground(mode: ThemeMode): string {
  return DEFAULT_WINDOW_BACKGROUND[mode];
}

export function buildWindowsTitleBarOverlay(
  mode: ThemeMode,
  visible: boolean,
): { color: string; symbolColor: string; height: number } {
  if (!visible) {
    return {
      color: TITLE_BAR_OVERLAY_COLOR,
      symbolColor: TITLE_BAR_OVERLAY_COLOR,
      height: 0,
    };
  }
  return {
    color: TITLE_BAR_OVERLAY_COLOR,
    symbolColor: TITLE_BAR_SYMBOL_COLOR[mode],
    height: TITLE_BAR_HEIGHT,
  };
}

export function parseDesktopChromeTheme(
  value: unknown,
): DesktopChromeThemePayload | null {
  if (typeof value !== "object" || value === null) return null;
  const raw = value as Record<string, unknown>;
  if (raw.mode !== "light" && raw.mode !== "dark") return null;
  if (
    raw.scheme !== undefined &&
    raw.scheme !== "system" &&
    raw.scheme !== "light" &&
    raw.scheme !== "dark"
  ) {
    return null;
  }
  const backgroundColor = normalizeHex6(raw.backgroundColor);
  return {
    mode: raw.mode,
    ...(raw.scheme !== undefined ? { scheme: raw.scheme } : {}),
    ...(backgroundColor ? { backgroundColor } : {}),
  };
}

export function parseDesktopWindowCommand(
  value: unknown,
): DesktopWindowCommandId | null {
  if (typeof value !== "string") return null;
  return (DESKTOP_WINDOW_COMMANDS as readonly string[]).includes(value)
    ? (value as DesktopWindowCommandId)
    : null;
}

function themeFilePath(userDataDir: string): string {
  return join(userDataDir, "window-theme.json");
}

export function loadSavedWindowTheme(userDataDir: string): PersistedWindowTheme {
  const file = themeFilePath(userDataDir);
  if (!existsSync(file)) {
    return { scheme: "system" };
  }
  try {
    const parsed = JSON.parse(readFileSync(file, "utf8")) as Record<
      string,
      unknown
    >;
    const scheme: ThemeScheme =
      parsed.scheme === "light" ||
      parsed.scheme === "dark" ||
      parsed.scheme === "system"
        ? parsed.scheme
        : "system";
    const backgroundColor = normalizeHex6(parsed.backgroundColor);
    return backgroundColor ? { scheme, backgroundColor } : { scheme };
  } catch {
    return { scheme: "system" };
  }
}

export function saveWindowTheme(
  userDataDir: string,
  theme: PersistedWindowTheme,
): void {
  const file = themeFilePath(userDataDir);
  mkdirSync(dirname(file), { recursive: true });
  const payload: PersistedWindowTheme = {
    scheme: theme.scheme,
    ...(normalizeHex6(theme.backgroundColor)
      ? { backgroundColor: normalizeHex6(theme.backgroundColor) }
      : {}),
  };
  writeFileSync(file, JSON.stringify(payload, null, 2), "utf8");
}

export function resolveWindowTheme(
  saved: PersistedWindowTheme,
  systemDark: boolean,
): ResolvedWindowTheme {
  const mode: ThemeMode =
    saved.scheme === "system" ? (systemDark ? "dark" : "light") : saved.scheme;
  // When following the OS, always pick the mode-appropriate default background
  // so an OS switch doesn't reuse a stale light/dark hex from last session.
  const backgroundColor =
    saved.scheme === "system"
      ? defaultWindowBackground(mode)
      : saved.backgroundColor ?? defaultWindowBackground(mode);
  return {
    mode,
    scheme: saved.scheme,
    backgroundColor,
  };
}

/**
 * Clean, C-end friendly About dialog detail: product version and connected
 * platform address only — no internal tunnel/device/architecture jargon.
 */
export function formatAboutDetail(opts: {
  version: string;
  serverUrl: string | null;
}): string {
  const lines = [`版本 v${opts.version}`];
  if (opts.serverUrl) {
    lines.push(`当前平台：${opts.serverUrl}`);
  }
  return lines.join("\n");
}
