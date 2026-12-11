import { useEffect } from "react";

import { useDesktopChromeStyle } from "@/hooks/useDesktopChrome";
import LinuxWindowControls from "@/components/LinuxWindowControls";

/**
 * Frameless / headless desktop shell chrome (0px dedicated top bar).
 *
 * Removes the legacy 32px caption row (`data-octop-caption-row`) so every page
 * (Login, Chat, Workbench, Studio) bleeds edge-to-edge to pixel y = 0:
 *  - Windows: native transparent `titleBarOverlay` floats directly at top-right.
 *  - Linux: floating transparent `<LinuxWindowControls />` sits at top-right.
 *  - macOS: native traffic lights float at top-left.
 *  - Dragging: handled across all desktop platforms by `<DesktopWindowDragBand />`.
 *  - Desktop commands (Refresh / Switch Server / About / Quit): live in the
 *    Sidebar footer utility menu, system tray, and keyboard shortcuts.
 */
export default function WindowsAppMenu() {
  const desktopChrome = useDesktopChromeStyle();

  useEffect(() => {
    const root = document.documentElement;
    delete root.dataset.octopCaptionRow;
    root.style.removeProperty("--octop-caption-row");
  }, []);

  if (desktopChrome !== "windows") return null;

  return <LinuxWindowControls />;
}
