/**
 * ZERON 薪莫愁 — Local Sidecar Preload Overlay
 *
 * Keeps the entire upstream `window.octopDesktop` & `window.octopShell` bridge
 * intact and additionally exposes `window.zeronUpdater` so the Dashboard update
 * banner and desktop utility menu work identically in both Remote and Local modes.
 */

import "../../../desktop/src/preload/index";
import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";
import type { DesktopUpdateState } from "../src/desktop-updater";

function subscribe<T>(channel: string, cb: (payload: T) => void): () => void {
  const listener = (_event: IpcRendererEvent, payload: T) => cb(payload);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
}

contextBridge.exposeInMainWorld("zeronUpdater", {
  getState: (): Promise<DesktopUpdateState | null> =>
    ipcRenderer.invoke("zeron:desktop:update-get-state"),
  checkForUpdates: (): Promise<DesktopUpdateState | null> =>
    ipcRenderer.invoke("zeron:desktop:update-check"),
  installAndRestart: (): Promise<{ ok: boolean; error?: string }> =>
    ipcRenderer.invoke("zeron:desktop:update-install"),
  onStateChange: (cb: (state: DesktopUpdateState) => void): (() => void) =>
    subscribe<DesktopUpdateState>("zeron:desktop:update-state", cb),
});
