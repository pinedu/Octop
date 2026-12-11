/**
 * ZERON 薪莫愁 — Local Sidecar Mode Auto-Updater Bridge
 *
 * Wired into upstream `desktop/src/main/index.ts` purely at Vite compile time
 * via `custom/desktop/electron.vite.config.ts` (zero edits to upstream source).
 *
 * Uses the same central server private-GitHub proxy (`/api/ext/desktop/releases/*`)
 * with `edition=local` so standalone installers download updates in the background,
 * verify SHA-256, cleanly stop the Python sidecar, and silently upgrade via NSIS
 * `/S --updated --force-run`.
 */

import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  net,
  shell,
  type IpcMainInvokeEvent,
} from "electron";
import { spawn } from "node:child_process";
import { join } from "node:path";
import type { UpdateCheckResult } from "../../../desktop/src/shared/ipc-contract";
import {
  DesktopAutoUpdater,
  resolveLocalUpdateServerOrigin,
  type BeforeInstallResult,
  type DesktopUpdateState,
} from "../src/desktop-updater";

export interface LocalUpdaterHooks {
  getAppVersion: () => string;
  stopBackendForUpdate: () => Promise<BeforeInstallResult>;
  restartBackendAfterFailure: () => Promise<void>;
  quitApp: () => void;
  log?: {
    info?: (msg: string) => void;
    warn?: (msg: string) => void;
    error?: (msg: string) => void;
  };
}

export interface LocalUpdaterController {
  checkForUpstreamPanel: (includePrerelease: boolean) => Promise<UpdateCheckResult>;
  installFromUpstreamPanel: () => Promise<void>;
  stop: () => void;
}

const DEFAULT_SERVER_URL = (process.env.ZERON_DEFAULT_SERVER_URL ?? "").trim();

function isTrustedMainWindowEvent(event: IpcMainInvokeEvent): boolean {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (!win || win.isDestroyed()) return false;
  return !event.senderFrame || event.senderFrame === win.webContents.mainFrame;
}

function broadcastState(state: DesktopUpdateState): void {
  for (const win of BrowserWindow.getAllWindows()) {
    if (win.isDestroyed() || win.webContents.isDestroyed()) continue;
    try {
      win.webContents.send("zeron:desktop:update-state", state);
      if (state.phase === "downloading" && state.manual && state.progress !== null) {
        win.setProgressBar(Math.max(0.01, Math.min(1, state.progress / 100)));
      } else {
        win.setProgressBar(-1);
      }
    } catch {
      // Window may be navigating or closing.
    }
  }
}

async function launchInstallerDetached(
  installerPath: string,
  args: readonly string[],
): Promise<void> {
  if (process.platform === "win32" && installerPath.toLowerCase().endsWith(".exe")) {
    await new Promise<void>((resolve, reject) => {
      const child = spawn(installerPath, [...args], {
        detached: true,
        stdio: "ignore",
        windowsHide: true,
      });
      child.once("error", reject);
      child.once("spawn", () => {
        child.unref();
        resolve();
      });
    });
    return;
  }
  const failure = await shell.openPath(installerPath);
  if (failure) {
    throw new Error(failure);
  }
}

export function attachLocalDesktopUpdater(
  hooks: LocalUpdaterHooks,
): LocalUpdaterController {
  const serverOrigin = resolveLocalUpdateServerOrigin({
    envUrl: process.env.ZERON_DESKTOP_UPDATE_URL,
    userDataDir: app.getPath("userData"),
    defaultServerUrl: DEFAULT_SERVER_URL,
  });

  const updater = new DesktopAutoUpdater({
    edition: "local",
    currentVersion: hooks.getAppVersion(),
    platform: process.platform,
    arch: process.arch,
    stagingDir: join(app.getPath("temp"), "zeron-desktop-update"),
    serverOrigin,
    fetchImpl: (url, init) => net.fetch(url, init),
    beforeInstall: hooks.stopBackendForUpdate,
    launchInstaller: launchInstallerDetached,
    onInstallFailure: hooks.restartBackendAfterFailure,
    quitApp: hooks.quitApp,
    onStateChange: broadcastState,
    logger: hooks.log,
  });

  ipcMain.handle("zeron:desktop:update-get-state", (event) => {
    if (!isTrustedMainWindowEvent(event)) return null;
    return updater.getState();
  });

  ipcMain.handle("zeron:desktop:update-check", async (event) => {
    if (!isTrustedMainWindowEvent(event)) return null;
    return updater.checkForUpdates({ manual: true });
  });

  ipcMain.handle("zeron:desktop:update-install", async (event) => {
    if (!isTrustedMainWindowEvent(event)) {
      return { ok: false, error: "未受信任的更新调用来源。" };
    }
    return updater.installAndRestart();
  });

  app.on("web-contents-created", (_event, contents) => {
    contents.on("did-finish-load", () => {
      if (contents.isDestroyed()) return;
      try {
        contents.send("zeron:desktop:update-state", updater.getState());
      } catch {
        // Ignore transient navigation errors.
      }
    });
  });

  // Push initial state to any already-open windows.
  for (const win of BrowserWindow.getAllWindows()) {
    if (!win.isDestroyed()) {
      win.webContents.on("did-finish-load", () => {
        if (!win.isDestroyed()) {
          win.webContents.send("zeron:desktop:update-state", updater.getState());
        }
      });
    }
  }

  if (
    serverOrigin &&
    (app.isPackaged || process.env.ZERON_DESKTOP_ENABLE_DEV_UPDATE === "1")
  ) {
    updater.startScheduler();
  }

  return {
    async checkForUpstreamPanel(includePrerelease: boolean): Promise<UpdateCheckResult> {
      const state = await updater.checkForUpdates({
        manual: true,
        includePrerelease,
      });
      if (state.phase === "error") {
        return {
          status: "error",
          currentVersion: state.currentVersion,
          latestVersion: state.latestVersion,
          error: state.error,
        };
      }
      if (
        state.phase === "ready" ||
        state.phase === "downloading" ||
        state.phase === "verifying"
      ) {
        return {
          status: "update-available",
          currentVersion: state.currentVersion,
          latestVersion: state.latestVersion,
          error: null,
        };
      }
      return {
        status: "up-to-date",
        currentVersion: state.currentVersion,
        latestVersion: state.latestVersion ?? state.currentVersion,
        error: null,
      };
    },

    async installFromUpstreamPanel(): Promise<void> {
      if (!updater.getReadyInstaller()) {
        await updater.checkForUpdates({ manual: true });
      }
      const res = await updater.installAndRestart();
      if (!res.ok) {
        const win = BrowserWindow.getAllWindows()[0] ?? null;
        const options = {
          type: "error" as const,
          buttons: ["好"],
          message: "升级失败",
          detail: res.error ?? "请稍后重试。",
          noLink: true,
        };
        if (win && !win.isDestroyed()) {
          await dialog.showMessageBox(win, options);
        } else {
          await dialog.showMessageBox(options);
        }
      }
    },

    stop(): void {
      updater.stopScheduler();
    },
  };
}
