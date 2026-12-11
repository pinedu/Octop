import { contextBridge, ipcRenderer, type IpcRendererEvent } from "electron";

export interface ServerProbeResult {
  ok: boolean;
  normalizedUrl?: string;
  brandName?: string;
  error?: string;
}

export interface DesktopDeviceInfo {
  deviceId: string;
  hostname: string;
  platform: string;
}

export interface DesktopPickedDirectory {
  path: string;
  name: string;
}

export interface DesktopTunnelStatus {
  connected: boolean;
  connecting: boolean;
  deviceId: string;
  hostname: string;
  platform: string;
  activeProjectIds: string[];
  error: string | null;
}

export interface DesktopProjectBindingInput {
  projectId: string;
  localPath: string;
  allowExecute?: boolean;
}

export interface DesktopDirEntry {
  name: string;
  path: string;
  isDir: boolean;
  size: number;
  mtimeMs: number;
}

export interface DesktopWindowChromeTheme {
  mode: "light" | "dark";
  scheme?: "system" | "light" | "dark";
  backgroundColor?: string;
}

export type DesktopWindowCommandId =
  | "reload"
  | "switch-server"
  | "check-updates"
  | "install-update"
  | "about"
  | "quit";

export type DesktopUpdatePhase =
  | "idle"
  | "checking"
  | "downloading"
  | "verifying"
  | "ready"
  | "installing"
  | "up-to-date"
  | "error";

export interface DesktopUpdateState {
  phase: DesktopUpdatePhase;
  currentVersion: string;
  latestVersion: string | null;
  releaseTag: string | null;
  releaseNotes: string | null;
  progress: number | null;
  downloadedBytes: number;
  totalBytes: number;
  error: string | null;
  checkedAt: number | null;
  manual: boolean;
}

function subscribe<T>(channel: string, cb: (payload: T) => void): () => void {
  const listener = (_event: IpcRendererEvent, payload: T) => cb(payload);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
}

const windowControlsBridge = {
  minimize: (): void => ipcRenderer.send("zeron:desktop:window-minimize"),
  toggleMaximize: (): void => ipcRenderer.send("zeron:desktop:window-toggle-maximize"),
  close: (): void => ipcRenderer.send("zeron:desktop:window-close"),
  isMaximized: (): Promise<boolean> =>
    ipcRenderer.invoke("zeron:desktop:window-is-maximized"),
  onMaximizedChange: (cb: (maximized: boolean) => void): (() => void) =>
    subscribe<boolean>("zeron:desktop:window-maximized", cb),
};

const updaterBridge = {
  getState: (): Promise<DesktopUpdateState | null> =>
    ipcRenderer.invoke("zeron:desktop:update-get-state"),
  checkForUpdates: (): Promise<DesktopUpdateState | null> =>
    ipcRenderer.invoke("zeron:desktop:update-check"),
  installAndRestart: (): Promise<{ ok: boolean; error?: string }> =>
    ipcRenderer.invoke("zeron:desktop:update-install"),
  onStateChange: (cb: (state: DesktopUpdateState) => void): (() => void) =>
    subscribe<DesktopUpdateState>("zeron:desktop:update-state", cb),
};

contextBridge.exposeInMainWorld("zeronConnect", {
  getInitialState: (): Promise<{
    savedUrl: string;
    defaultUrl: string;
    version: string;
    error: string | null;
    theme: {
      mode: "light" | "dark";
      scheme: "system" | "light" | "dark";
    };
  }> => ipcRenderer.invoke("zeron:connect:get-state"),

  probeServer: (rawUrl: string): Promise<ServerProbeResult> =>
    ipcRenderer.invoke("zeron:connect:probe", rawUrl),

  connectServer: (rawUrl: string): Promise<ServerProbeResult> =>
    ipcRenderer.invoke("zeron:connect:apply", rawUrl),

  windowCommand: (id: DesktopWindowCommandId): Promise<{ ok: boolean }> =>
    ipcRenderer.invoke("zeron:desktop:window-command", id),

  onThemeChange: (
    cb: (theme: { mode: "light" | "dark"; scheme: "system" | "light" | "dark" }) => void,
  ): (() => void) =>
    subscribe<{ mode: "light" | "dark"; scheme: "system" | "light" | "dark" }>(
      "zeron:connect:theme-event",
      cb,
    ),

  windowControls: windowControlsBridge,
});

contextBridge.exposeInMainWorld("zeronDesktop", {
  isDesktop: true as const,
  mode: "remote" as const,

  setWindowChrome: (theme: DesktopWindowChromeTheme): void =>
    ipcRenderer.send("zeron:desktop:window-chrome-theme", theme),

  windowCommand: (id: DesktopWindowCommandId): Promise<{ ok: boolean }> =>
    ipcRenderer.invoke("zeron:desktop:window-command", id),

  onWindowFullscreenChange: (cb: (fullscreen: boolean) => void): (() => void) =>
    subscribe<boolean>("zeron:desktop:window-fullscreen", cb),

  windowControls: windowControlsBridge,

  updater: updaterBridge,

  getDeviceInfo: (): Promise<DesktopDeviceInfo> =>
    ipcRenderer.invoke("zeron:desktop:device-info"),

  pickDirectory: (opts?: {
    title?: string;
    defaultPath?: string;
  }): Promise<DesktopPickedDirectory | null> =>
    ipcRenderer.invoke("zeron:desktop:pick-directory", opts ?? {}),

  syncAuthSession: (accessToken: string | null): Promise<{ ok: boolean }> =>
    ipcRenderer.invoke("zeron:desktop:sync-auth", accessToken),

  syncProjectBindings: (
    bindings: DesktopProjectBindingInput[],
  ): Promise<{ activeProjectIds: string[] }> =>
    ipcRenderer.invoke("zeron:desktop:sync-projects", bindings),

  getTunnelStatus: (): Promise<DesktopTunnelStatus> =>
    ipcRenderer.invoke("zeron:desktop:tunnel-status"),

  onTunnelStatusChange: (cb: (status: DesktopTunnelStatus) => void): (() => void) =>
    subscribe<DesktopTunnelStatus>("zeron:desktop:tunnel-status-event", cb),

  listProjectDir: (
    projectId: string,
    relPath = "",
  ): Promise<{
    ok: boolean;
    rootPath?: string;
    path?: string;
    entries?: DesktopDirEntry[];
    error?: string;
  }> => ipcRenderer.invoke("zeron:desktop:fs-list", { projectId, relPath }),

  readProjectFile: (
    projectId: string,
    relPath: string,
  ): Promise<{
    ok: boolean;
    kind?: "text" | "image" | "binary";
    path?: string;
    size?: number;
    mimeType?: string;
    content?: string;
    dataUrl?: string;
    truncated?: boolean;
    error?: string;
  }> => ipcRenderer.invoke("zeron:desktop:fs-read", { projectId, relPath }),

  writeProjectFile: (
    projectId: string,
    relPath: string,
    content: string,
  ): Promise<{ ok: boolean; path?: string; size?: number; mtimeMs?: number; error?: string }> =>
    ipcRenderer.invoke("zeron:desktop:fs-write", { projectId, relPath, content }),

  statProjectPaths: (
    projectId: string,
    paths: string[],
  ): Promise<{
    ok: boolean;
    stats?: Record<string, { exists: boolean; isDir: boolean; size: number; mtimeMs: number }>;
    error?: string;
  }> => ipcRenderer.invoke("zeron:desktop:fs-stat", { projectId, paths }),

  openInFileManager: (projectId: string, relPath = ""): Promise<{ ok: boolean; error?: string }> =>
    ipcRenderer.invoke("zeron:desktop:open-in-explorer", { projectId, relPath }),

  openWithDefaultApp: (
    projectId: string,
    relPath: string,
  ): Promise<{ ok: boolean; error?: string }> =>
    ipcRenderer.invoke("zeron:desktop:open-default-app", { projectId, relPath }),

  terminal: {
    create: (
      projectId: string,
    ): Promise<{
      ok: boolean;
      sessionId?: string;
      cwd?: string;
      shellLabel?: string;
      error?: string;
    }> => ipcRenderer.invoke("zeron:desktop:term-create", { projectId }),

    write: (sessionId: string, input: string): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke("zeron:desktop:term-write", { sessionId, input }),

    kill: (sessionId: string): Promise<{ ok: boolean }> =>
      ipcRenderer.invoke("zeron:desktop:term-kill", { sessionId }),

    killAll: (): Promise<{ ok: boolean }> => ipcRenderer.invoke("zeron:desktop:term-kill-all"),

    onData: (
      cb: (payload: { sessionId: string; chunk: string; stream: "stdout" | "stderr" }) => void,
    ): (() => void) => subscribe("zeron:desktop:term-data", cb),

    onExit: (
      cb: (payload: { sessionId: string; code: number | null }) => void,
    ): (() => void) => subscribe("zeron:desktop:term-exit", cb),
  },
});

contextBridge.exposeInMainWorld("zeronUpdater", updaterBridge);
