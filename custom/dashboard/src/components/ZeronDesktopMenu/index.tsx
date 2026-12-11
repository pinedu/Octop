import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";
import {
  ArrowLeftRight,
  Download,
  Info,
  MoreHorizontal,
  Power,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import cx from "classnames";

import { getDesktopBridge, isDesktopShell } from "@/utils/desktopBridge";
import { DEFAULT_ZERON_BRANDING, getZeronBranding } from "@custom/boot";
import { useDesktopUpdater } from "@custom/hooks/useDesktopUpdater";
import {
  getZeronDesktopBridge,
  type DesktopWindowCommandId,
} from "@custom/types/desktopWorkspace";
import styles from "./index.module.less";

interface DesktopMenuAction {
  kind: "command";
  id: DesktopWindowCommandId;
  label: string;
  shortcut?: string;
  danger?: boolean;
  highlight?: boolean;
  disabled?: boolean;
  icon: "reload" | "switch-server" | "check-updates" | "install-update" | "about" | "quit";
}

type DesktopMenuEntry = DesktopMenuAction | { kind: "separator" };

/**
 * Compact upward desktop utility menu hosted in the Sidebar footer so desktop
 * clients stay 100% headless at the top while keeping Refresh, Switch Server,
 * About, and Quit one click away.
 */
export default function ZeronDesktopMenu() {
  const { t } = useTranslation();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popupRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [brandName, setBrandName] = useState(
    DEFAULT_ZERON_BRANDING.product_name,
  );
  const [popupBox, setPopupBox] = useState<{
    bottom: number;
    left: number;
  } | null>(null);

  const zeronBridge = getZeronDesktopBridge();
  const octopBridge = getDesktopBridge();
  const {
    available: updaterAvailable,
    state: updateState,
    checkForUpdates,
    installAndRestart,
  } = useDesktopUpdater();
  const isRemoteClient = Boolean(zeronBridge);
  const visible = isRemoteClient || isDesktopShell();
  const hasReadyUpdate = updateState?.phase === "ready";

  useEffect(() => {
    if (!visible) return;
    let cancelled = false;
    void getZeronBranding().then((branding) => {
      if (!cancelled && branding.product_name) {
        setBrandName(branding.product_name);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [visible]);

  useLayoutEffect(() => {
    if (!open) {
      setPopupBox(null);
      return;
    }
    const place = () => {
      const trigger = triggerRef.current;
      if (!trigger) return;
      const rect = trigger.getBoundingClientRect();
      setPopupBox({
        bottom: Math.max(8, window.innerHeight - rect.top + 6),
        left: Math.max(8, Math.min(rect.left - 140, window.innerWidth - 208)),
      });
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
        triggerRef.current?.contains(target) ||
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

  const entries = useMemo<DesktopMenuEntry[]>(() => {
    const reloadItem: DesktopMenuAction = {
      kind: "command",
      id: "reload",
      label: t("desktopTitleBar.reload", "刷新页面"),
      shortcut: "Ctrl+R",
      icon: "reload",
    };
    const switchServerItem: DesktopMenuAction = {
      kind: "command",
      id: "switch-server",
      label: t("desktopTitleBar.switchServer", "切换服务器…"),
      icon: "switch-server",
    };

    const updateItem: DesktopMenuAction | null = (() => {
      if (!updaterAvailable) return null;
      if (updateState?.phase === "ready") {
        const ver = updateState.latestVersion ? ` v${updateState.latestVersion}` : "";
        return {
          kind: "command",
          id: "install-update",
          label: t("desktopTitleBar.restartToUpdate", "重启并更新{{version}}", {
            version: ver,
          }),
          highlight: true,
          icon: "install-update",
        };
      }
      if (updateState?.phase === "installing") {
        return {
          kind: "command",
          id: "install-update",
          label: t("desktopTitleBar.installingUpdate", "正在启动更新…"),
          disabled: true,
          icon: "install-update",
        };
      }
      if (
        updateState?.phase === "downloading" ||
        updateState?.phase === "verifying"
      ) {
        const pct =
          updateState.phase === "downloading" && updateState.progress !== null
            ? ` (${updateState.progress}%)`
            : "";
        return {
          kind: "command",
          id: "check-updates",
          label: t("desktopTitleBar.downloadingUpdate", "正在下载更新{{percent}}…", {
            percent: pct,
          }),
          disabled: true,
          icon: "check-updates",
        };
      }
      if (updateState?.phase === "checking") {
        return {
          kind: "command",
          id: "check-updates",
          label: t("desktopTitleBar.checkingUpdates", "正在检查更新…"),
          disabled: true,
          icon: "check-updates",
        };
      }
      return {
        kind: "command",
        id: "check-updates",
        label: t("desktopTitleBar.checkUpdates", "检查更新"),
        icon: "check-updates",
      };
    })();

    const aboutItem: DesktopMenuAction = {
      kind: "command",
      id: "about",
      label: t("desktopTitleBar.about", "关于 {{brand}}", {
        brand: brandName,
      }),
      icon: "about",
    };
    const quitItem: DesktopMenuAction = {
      kind: "command",
      id: "quit",
      label: t("desktopTitleBar.quit", "退出"),
      danger: true,
      icon: "quit",
    };

    if (isRemoteClient) {
      return [
        ...(updateItem?.highlight
          ? [updateItem, { kind: "separator" as const }]
          : []),
        reloadItem,
        switchServerItem,
        { kind: "separator" },
        ...(updateItem && !updateItem.highlight ? [updateItem] : []),
        aboutItem,
        quitItem,
      ];
    }

    return [
      ...(updateItem?.highlight
        ? [updateItem, { kind: "separator" as const }]
        : []),
      reloadItem,
      ...(updateItem && !updateItem.highlight ? [updateItem] : []),
      aboutItem,
      { kind: "separator" },
      quitItem,
    ];
  }, [brandName, isRemoteClient, t, updateState, updaterAvailable]);

  const runCommand = (id: DesktopWindowCommandId) => {
    setOpen(false);
    if (id === "check-updates") {
      void checkForUpdates();
      return;
    }
    if (id === "install-update") {
      void installAndRestart();
      return;
    }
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

  if (!visible) return null;

  const renderIcon = (kind: DesktopMenuAction["icon"]) => {
    switch (kind) {
      case "reload":
        return <RefreshCw size={14} strokeWidth={1.9} aria-hidden="true" />;
      case "switch-server":
        return (
          <ArrowLeftRight size={14} strokeWidth={1.9} aria-hidden="true" />
        );
      case "check-updates":
        return <Download size={14} strokeWidth={1.9} aria-hidden="true" />;
      case "install-update":
        return <Sparkles size={14} strokeWidth={1.9} aria-hidden="true" />;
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
            style={{ bottom: popupBox.bottom, left: popupBox.left }}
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
                  key={`${entry.id}-${idx}`}
                  type="button"
                  role="menuitem"
                  disabled={entry.disabled}
                  className={cx(
                    styles.menuItem,
                    entry.highlight && styles.menuItemHighlight,
                    entry.danger && styles.menuItemDanger,
                    entry.disabled && styles.menuItemDisabled,
                  )}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => {
                    if (!entry.disabled) runCommand(entry.id);
                  }}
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

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        data-testid="zeron-desktop-footer-menu"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("desktopTitleBar.menuAriaLabel", "{{brand}} 应用菜单", {
          brand: brandName,
        })}
        title={t("desktopTitleBar.menuAriaLabel", "{{brand}} 应用菜单", {
          brand: brandName,
        })}
        className={cx(styles.trigger, open && styles.triggerOpen)}
        onMouseDown={(event) => event.preventDefault()}
        onClick={() => setOpen((prev) => !prev)}
      >
        <MoreHorizontal size={15} strokeWidth={1.9} aria-hidden="true" />
        {hasReadyUpdate ? (
          <span
            className={styles.updateDot}
            data-testid="zeron-desktop-update-dot"
            aria-hidden="true"
          />
        ) : null}
      </button>
      {popup}
    </>
  );
}
