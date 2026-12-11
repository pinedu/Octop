import { useEffect } from "react";
import { useLocation } from "react-router-dom";

import { useTheme } from "@/context/ThemeContext";
import { applyNativeWindowChrome } from "../utils/nativeWindowChrome";

const OBSIDIAN_LOGIN_BG = "#03060e";

/**
 * Keep the desktop shell's native window chrome (background color, OS theme
 * source, and transparent Windows caption glyphs) synced whenever light/dark
 * mode, system preference, brand palette, or route changes.
 *
 * The Scheme A Login route always renders an obsidian dark canvas, so caption
 * symbols stay light on `/login` even if the workspace theme is light.
 */
export function useNativeWindowChrome(): void {
  const { isDark, preference, palette, customColor } = useTheme();
  const { pathname } = useLocation();
  const onObsidianLogin =
    pathname === "/login" || pathname.startsWith("/login/");

  useEffect(() => {
    if (onObsidianLogin) {
      applyNativeWindowChrome("dark", preference, OBSIDIAN_LOGIN_BG);
      return;
    }
    applyNativeWindowChrome(isDark ? "dark" : "light", preference);
  }, [isDark, preference, palette, customColor, onObsidianLogin]);
}
