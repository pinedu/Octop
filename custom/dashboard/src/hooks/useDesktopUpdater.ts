import { useCallback, useEffect, useState } from "react";
import {
  getZeronUpdaterBridge,
  type DesktopUpdateState,
} from "@custom/types/desktopWorkspace";

export interface UseDesktopUpdaterResult {
  available: boolean;
  state: DesktopUpdateState | null;
  checkForUpdates: () => Promise<DesktopUpdateState | null>;
  installAndRestart: () => Promise<{ ok: boolean; error?: string }>;
}

/**
 * Subscribe to the desktop shell auto-updater state (works identically for both
 * remote enterprise clients and local standalone clients; no-op in browsers).
 */
export function useDesktopUpdater(): UseDesktopUpdaterResult {
  const bridge = getZeronUpdaterBridge();
  const [state, setState] = useState<DesktopUpdateState | null>(null);

  useEffect(() => {
    if (!bridge) return;
    let active = true;
    void bridge
      .getState()
      .then((initial) => {
        if (active && initial) {
          setState(initial);
        }
      })
      .catch(() => undefined);

    const unsubscribe = bridge.onStateChange((next) => {
      if (active) setState(next);
    });

    return () => {
      active = false;
      unsubscribe();
    };
  }, [bridge]);

  const checkForUpdates = useCallback(async () => {
    if (!bridge) return null;
    try {
      const next = await bridge.checkForUpdates();
      if (next) setState(next);
      return next;
    } catch {
      return null;
    }
  }, [bridge]);

  const installAndRestart = useCallback(async () => {
    if (!bridge) {
      return { ok: false, error: "当前环境不支持桌面端自动更新。" };
    }
    try {
      return await bridge.installAndRestart();
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : String(err),
      };
    }
  }, [bridge]);

  return {
    available: Boolean(bridge),
    state,
    checkForUpdates,
    installAndRestart,
  };
}
