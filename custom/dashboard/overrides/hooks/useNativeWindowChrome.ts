import { useEffect } from "react";

import { useTheme } from "@/context/ThemeContext";
import { applyNativeWindowChrome } from "@/utils/nativeWindowChrome";

/**
 * Keep the desktop shell's native window chrome (background color, OS theme
 * source, and Windows caption button glyphs) synced whenever light/dark mode,
 * system preference, or brand palette changes.
 */
export function useNativeWindowChrome(): void {
  const { isDark, preference, palette, customColor } = useTheme();

  useEffect(() => {
    applyNativeWindowChrome(isDark ? "dark" : "light", preference);
  }, [isDark, preference, palette, customColor]);
}
