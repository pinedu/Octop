import { useDesktopChromeStyle } from "@/hooks/useDesktopChrome";
import { useWindowFullscreen } from "@/hooks/useWindowFullscreen";
import {
  chromeTopBandPx,
  DESKTOP_DRAG_REGION_CLASS,
  windowControlsInset,
} from "@/utils/desktopChrome";

/**
 * Invisible frameless top-edge drag band for ALL desktop shells (macOS,
 * Windows, and Linux).
 *
 * Because ZERON 薪莫愁 runs truly headless (no 32px dedicated caption bar),
 * this zero-visual strip lets users drag or double-click-maximize the window
 * from any open top-edge space while clearing native window controls on the
 * platform's control edge. `pointer-events: none` ensures interactive elements
 * underneath remain clickable via the `no-drag` rules in `layout.css`.
 */
export default function DesktopWindowDragBand({
  position = "fixed",
}: {
  position?: "fixed" | "absolute";
}) {
  const desktopChrome = useDesktopChromeStyle();
  const windowFullscreen = useWindowFullscreen();
  if (!desktopChrome || windowFullscreen) return null;

  return (
    <div
      aria-hidden="true"
      className={`${DESKTOP_DRAG_REGION_CLASS} octop-shell-drag-band`}
      style={{
        position,
        top: 0,
        left: windowControlsInset(desktopChrome, "start"),
        right: windowControlsInset(desktopChrome, "end"),
        height: chromeTopBandPx(desktopChrome),
        pointerEvents: "none",
        zIndex: 9000,
      }}
    />
  );
}
