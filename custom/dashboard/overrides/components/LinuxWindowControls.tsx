import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import { useWindowFullscreen } from "@/hooks/useWindowFullscreen";
import { getDesktopBridge, isDesktopShell } from "@/utils/desktopBridge";
import { chromeSlot } from "@/utils/overlayLayers";
import { getZeronDesktopBridge } from "@custom/types/desktopWorkspace";
import CloseIcon from "@/assets/window-controls/close.svg?react";
import MaximizeIcon from "@/assets/window-controls/maximize.svg?react";
import MinimizeIcon from "@/assets/window-controls/minimize.svg?react";
import RestoreIcon from "@/assets/window-controls/restore.svg?react";

const GLYPH = {
  minimize: MinimizeIcon,
  maximize: MaximizeIcon,
  restore: RestoreIcon,
  close: CloseIcon,
} as const;

function isAnyLinuxDesktopShell(
  userAgent = typeof navigator === "undefined" ? "" : navigator.userAgent,
): boolean {
  const hasDesktopBridge = isDesktopShell() || Boolean(getZeronDesktopBridge());
  return (
    hasDesktopBridge && /Linux/.test(userAgent) && !/Android/.test(userAgent)
  );
}

/**
 * Floating transparent square caption buttons for frameless Linux desktop
 * shells (both local sidecar and remote enterprise client modes).
 * macOS and Windows keep native OS window controls.
 */
export default function LinuxWindowControls() {
  const { t } = useTranslation();
  const fullscreen = useWindowFullscreen();
  const [maximized, setMaximized] = useState(false);
  const linux = isAnyLinuxDesktopShell();
  const controls =
    getZeronDesktopBridge()?.windowControls ??
    getDesktopBridge()?.windowControls;

  useEffect(() => {
    if (!linux || !controls) return;
    let cancelled = false;
    void controls.isMaximized().then((value) => {
      if (!cancelled) setMaximized(value);
    });
    const unsubscribe = controls.onMaximizedChange(setMaximized);
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [controls, linux]);

  if (!linux || fullscreen || !controls) return null;

  const restoreLabel = t("layout.windowRestore", "还原");
  const maximizeLabel = t("layout.windowMaximize", "最大化");

  return createPortal(
    <div
      className="octop-linux-controls octop-linux-controls--floating"
      role="group"
      aria-label={t("layout.windowControls", "窗口控制")}
    >
      <button
        type="button"
        title={t("layout.windowMinimize", "最小化")}
        aria-label={t("layout.windowMinimize", "最小化")}
        onClick={() => controls.minimize()}
      >
        <CaptionGlyph kind="minimize" />
      </button>
      <button
        type="button"
        title={maximized ? restoreLabel : maximizeLabel}
        aria-label={maximized ? restoreLabel : maximizeLabel}
        onClick={() => controls.toggleMaximize()}
      >
        <CaptionGlyph kind={maximized ? "restore" : "maximize"} />
      </button>
      <button
        type="button"
        className="octop-linux-controls-close"
        title={t("layout.windowClose", "关闭")}
        aria-label={t("layout.windowClose", "关闭")}
        onClick={() => controls.close()}
      >
        <CaptionGlyph kind="close" />
      </button>
    </div>,
    chromeSlot(),
  );
}

function CaptionGlyph({ kind }: { kind: keyof typeof GLYPH }) {
  const Icon = GLYPH[kind];
  return <Icon aria-hidden="true" />;
}
