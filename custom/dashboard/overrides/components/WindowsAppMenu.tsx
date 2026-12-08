import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import {
  ArrowLeftRight,
  ChevronDown,
  Info,
  Power,
  RefreshCw,
} from "lucide-react";
import cx from "classnames";

import { useDesktopChromeStyle } from "@/hooks/useDesktopChrome";
import {
  DESKTOP_DRAG_REGION_CLASS,
  WINDOWS_CAPTION_HEIGHT,
} from "@/utils/desktopChrome";
import { getDesktopBridge } from "@/utils/desktopBridge";
import { chromeSlot } from "@/utils/overlayLayers";
import { publicUrl } from "@/utils/publicUrl";
import LinuxWindowControls from "@/components/LinuxWindowControls";
import { DEFAULT_ZERON_BRANDING, getZeronBranding } from "@custom/boot";
import {
  getZeronDesktopBridge,
  type DesktopWindowCommandId,
} from "@custom/types/desktopWorkspace";
import styles from "@custom/components/ZeronDesktopTitleBar/index.module.less";

interface TitleBarAction {
  kind: "command";
  id: DesktopWindowCommandId;
  label: string;
  shortcut?: string;
  danger?: boolean;
  icon: "reload" | "switch-server" | "about" | "quit";
}

type TitleBarMenuEntry = TitleBarAction | { kind: "separator" };

/**
 * Consumer-grade minimal single-row desktop title bar (32px).
 *
 * Replaces the technical multi-tab "File / Edit / View / Help" desktop menu
 * bar with a single theme-synced strip:
 *   - Left: understated brand micro-menu (Refresh / Switch Server / About / Quit)
 *   - Center: spacious drag region (double-click to maximize/restore)
 *   - Right: native Windows transparent caption overlay (or Linux controls)
 *
 * Follows light/dark mode AND brand color palettes seamlessly via CSS tokens.
 */
export default function WindowsAppMenu() {
  const { t } = useTranslation();
  const desktopChrome = useDesktopChromeStyle();
  const barRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popupRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [brandName, setBrandName] = useState(
    DEFAULT_ZERON_BRANDING.product_name,
  );
  const [popupBox, setPopupBox] = useState<{
    top: number;
    left: number;
  } | null>(null);

  const showRow = desktopChrome === "windows";
  const zeronBridge = getZeronDesktopBridge();
  const octopBridge = getDesktopBridge();
  const isRemoteClient = Boolean(zeronBridge);

  useEffect(() => {
    const root = document.documentElement;
    if (!showRow) {
      delete root.dataset.octopCaptionRow;
      root.style.removeProperty("--octop-caption-row");
      return;
    }
    root.dataset.octopCaptionRow = "";
    root.style.setProperty(
      "--octop-caption-row",
      `${WINDOWS_CAPTION_HEIGHT}px`,
    );
    return () => {
      delete root.dataset.octopCaptionRow;
      root.style.removeProperty("--octop-caption-row");
    };
  }, [showRow]);

  useEffect(() => {
    if (!showRow) return;
    let cancelled = false;
    void getZeronBranding().then((branding) => {
      if (!cancelled && branding.product_name) {
        setBrandName(branding.product_name);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [showRow]);

  useLayoutEffect(() => {
    if (!open) {
      setPopupBox(null);
      return;
    }
    const place = () => {
      const trigger = triggerRef.current;
      if (!trigger) return;
      const rect = trigger.getBoundingClientRect();
      setPopupBox({ top: rect.bottom + 5, left: Math.max(6, rect.left) });
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const closeOnOutside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (
        barRef.current?.contains(target) ||
        popupRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    const closeOnBlur = () => setOpen(false);

    document.addEventListener("pointerdown", closeOnOutside);
    document.addEventListener("keydown", closeOnEscape);
    window.addEventListener("blur", closeOnBlur);
    return () => {
      document.removeEventListener("pointerdown", closeOnOutside);
      document.removeEventListener("keydown", closeOnEscape);
      window.removeEventListener("blur", closeOnBlur);
    };
  }, [open]);

  const entries = useMemo<TitleBarMenuEntry[]>(() => {
    const reloadItem: TitleBarAction = {
      kind: "command",
      id: "reload",
      label: t("desktopTitleBar.reload", "刷新页面"),
      shortcut: "Ctrl+R",
      icon: "reload",
    };
    const switchServerItem: TitleBarAction = {
      kind: "command",
      id: "switch-server",
      label: t("desktopTitleBar.switchServer", "切换服务器…"),
      icon: "switch-server",
    };
    const aboutItem: TitleBarAction = {
      kind: "command",
      id: "about",
      label: t("desktopTitleBar.about", "关于 {{brand}}", {
        brand: brandName,
      }),
      icon: "about",
    };
    const quitItem: TitleBarAction = {
      kind: "command",
      id: "quit",
      label: t("desktopTitleBar.quit", "退出"),
      danger: true,
      icon: "quit",
    };

    if (isRemoteClient) {
      return [
        reloadItem,
        switchServerItem,
        { kind: "separator" },
        aboutItem,
        quitItem,
      ];
    }

    return [reloadItem, aboutItem, { kind: "separator" }, quitItem];
  }, [brandName, isRemoteClient, t]);

  const runCommand = (id: DesktopWindowCommandId) => {
    setOpen(false);
    if (zeronBridge?.windowCommand) {
      void zeronBridge.windowCommand(id);
      return;
    }
    if (octopBridge?.windowsMenu && id !== "switch-server") {
      void octopBridge.windowsMenu.invoke(id);
      return;
    }
    if (id === "reload") {
      window.location.reload();
    }
  };

  if (!showRow) return null;

  const renderIcon = (kind: TitleBarAction["icon"]) => {
    switch (kind) {
      case "reload":
        return <RefreshCw size={14} strokeWidth={1.9} aria-hidden="true" />;
      case "switch-server":
        return (
          <ArrowLeftRight size={14} strokeWidth={1.9} aria-hidden="true" />
        );
      case "about":
        return <Info size={14} strokeWidth={1.9} aria-hidden="true" />;
      case "quit":
        return <Power size={14} strokeWidth={1.9} aria-hidden="true" />;
    }
  };

  const popup =
    open && popupBox
      ? createPortal(
          <div
            ref={popupRef}
            className={styles.popup}
            role="menu"
            style={{ top: popupBox.top, left: popupBox.left }}
          >
            {entries.map((entry, idx) =>
              entry.kind === "separator" ? (
                <div
                  key={`sep-${idx}`}
                  className={styles.separator}
                  role="separator"
                />
              ) : (
                <button
                  key={entry.id}
                  type="button"
                  role="menuitem"
                  className={cx(
                    styles.menuItem,
                    entry.danger && styles.menuItemDanger,
                  )}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => runCommand(entry.id)}
                >
                  <span className={styles.menuItemIcon}>
                    {renderIcon(entry.icon)}
                  </span>
                  <span className={styles.menuItemLabel}>{entry.label}</span>
                  {entry.shortcut ? (
                    <span className={styles.menuItemShortcut}>
                      {entry.shortcut}
                    </span>
                  ) : null}
                </button>
              ),
            )}
          </div>,
          document.body,
        )
      : null;

  return createPortal(
    <div
      ref={barRef}
      className={cx(DESKTOP_DRAG_REGION_CLASS, styles.bar)}
      role="menubar"
      data-testid="zeron-desktop-titlebar"
    >
      <button
        ref={triggerRef}
        type="button"
        role="menuitem"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("desktopTitleBar.menuAriaLabel", "{{brand}} 应用菜单", {
          brand: brandName,
        })}
        className={cx(styles.brandTrigger, open && styles.brandTriggerOpen)}
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setOpen((prev) => !prev)}
      >
        <img
          src={publicUrl("logo_mark.svg")}
          alt=""
          className={styles.brandIcon}
          draggable={false}
        />
        <span className={styles.brandName}>{brandName}</span>
        <ChevronDown
          size={12}
          strokeWidth={2}
          className={styles.chevron}
          aria-hidden="true"
        />
      </button>
      {popup}
      <LinuxWindowControls />
    </div>,
    chromeSlot(),
  );
}
