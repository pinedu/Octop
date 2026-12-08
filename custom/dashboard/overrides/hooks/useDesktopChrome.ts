import {
  createContext,
  createElement,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  applyDesktopChrome,
  resolveDesktopChromeStyle,
  type DesktopChromeStyle,
} from "@/utils/desktopChrome";
import { getDesktopBridge, isDesktopShell } from "@/utils/desktopBridge";
import { getZeronDesktopBridge } from "@custom/types/desktopWorkspace";

const DesktopChromeContext = createContext<DesktopChromeStyle | null>(null);

/**
 * Activate desktop window chrome in BOTH local sidecar mode (`octopDesktop`)
 * and remote enterprise client mode (`zeronDesktop`).
 */
export function useDesktopChrome(): DesktopChromeStyle | null {
  const [style, setStyle] = useState<DesktopChromeStyle | null>(null);

  useEffect(() => {
    const zeronBridge = getZeronDesktopBridge();
    if (!isDesktopShell() && !zeronBridge) return;

    const next = resolveDesktopChromeStyle();
    let fullscreen = false;
    const publish = () =>
      applyDesktopChrome(next, document.documentElement, fullscreen);
    publish();
    setStyle(next);

    const onFullscreen = (value: boolean) => {
      fullscreen = value;
      publish();
    };
    const unsubOctop =
      getDesktopBridge()?.onWindowFullscreenChange?.(onFullscreen);
    const unsubZeron = zeronBridge?.onWindowFullscreenChange?.(onFullscreen);

    return () => {
      unsubOctop?.();
      unsubZeron?.();
    };
  }, []);

  return style;
}

export function DesktopChromeProvider({
  value,
  children,
}: {
  value: DesktopChromeStyle | null;
  children: ReactNode;
}) {
  return createElement(DesktopChromeContext.Provider, { value }, children);
}

export function useDesktopChromeStyle(): DesktopChromeStyle | null {
  return useContext(DesktopChromeContext);
}
