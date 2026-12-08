import { useEffect, useState } from "react";

import { getDesktopBridge } from "@/utils/desktopBridge";
import { getZeronDesktopBridge } from "@custom/types/desktopWorkspace";

/**
 * Track fullscreen state across both local sidecar (`octopDesktop`) and
 * remote client (`zeronDesktop`) desktop shells.
 */
export function useWindowFullscreen(): boolean {
  const [fullscreen, setFullscreen] = useState(false);

  useEffect(() => {
    const unsubOctop =
      getDesktopBridge()?.onWindowFullscreenChange?.(setFullscreen);
    const unsubZeron =
      getZeronDesktopBridge()?.onWindowFullscreenChange?.(setFullscreen);
    return () => {
      unsubOctop?.();
      unsubZeron?.();
    };
  }, []);

  return fullscreen;
}
