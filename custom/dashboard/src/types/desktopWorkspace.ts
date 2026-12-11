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

export interface LocalDirEntry {
  name: string;
  path: string;
  isDir: boolean;
  size: number;
  mtimeMs: number;
}

export interface LocalFileReadResult {
  ok: boolean;
  kind?: "text" | "image" | "binary";
  path?: string;
  size?: number;
  mimeType?: string;
  content?: string;
  dataUrl?: string;
  truncated?: boolean;
  error?: string;
}

export interface LocalPathStat {
  exists: boolean;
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

export interface ZeronUpdaterBridge {
  getState(): Promise<DesktopUpdateState | null>;
  checkForUpdates(): Promise<DesktopUpdateState | null>;
  installAndRestart(): Promise<{ ok: boolean; error?: string }>;
  onStateChange(cb: (state: DesktopUpdateState) => void): () => void;
}

export interface DesktopWindowControlsBridge {
  minimize(): void;
  toggleMaximize(): void;
  close(): void;
  isMaximized(): Promise<boolean>;
  onMaximizedChange(cb: (maximized: boolean) => void): () => void;
}

export interface ZeronDesktopBridge {
  readonly isDesktop: true;
  readonly mode: "remote" | "local";
  setWindowChrome?(theme: DesktopWindowChromeTheme): void;
  windowCommand?(id: DesktopWindowCommandId): Promise<{ ok: boolean }>;
  onWindowFullscreenChange?(cb: (fullscreen: boolean) => void): () => void;
  windowControls?: DesktopWindowControlsBridge;
  updater?: ZeronUpdaterBridge;
  getDeviceInfo(): Promise<DesktopDeviceInfo>;
  pickDirectory(opts?: {
    title?: string;
    defaultPath?: string;
  }): Promise<DesktopPickedDirectory | null>;
  syncAuthSession(accessToken: string | null): Promise<{ ok: boolean }>;
  syncProjectBindings(
    bindings: DesktopProjectBindingInput[],
  ): Promise<{ activeProjectIds: string[] }>;
  getTunnelStatus(): Promise<DesktopTunnelStatus>;
  onTunnelStatusChange(cb: (status: DesktopTunnelStatus) => void): () => void;
  listProjectDir(
    projectId: string,
    relPath?: string,
  ): Promise<{
    ok: boolean;
    rootPath?: string;
    path?: string;
    entries?: LocalDirEntry[];
    error?: string;
  }>;
  readProjectFile(
    projectId: string,
    relPath: string,
  ): Promise<LocalFileReadResult>;
  writeProjectFile(
    projectId: string,
    relPath: string,
    content: string,
  ): Promise<{
    ok: boolean;
    path?: string;
    size?: number;
    mtimeMs?: number;
    error?: string;
  }>;
  statProjectPaths(
    projectId: string,
    paths: string[],
  ): Promise<{
    ok: boolean;
    stats?: Record<string, LocalPathStat>;
    error?: string;
  }>;
  openInFileManager(
    projectId: string,
    relPath?: string,
  ): Promise<{ ok: boolean; error?: string }>;
  openWithDefaultApp(
    projectId: string,
    relPath: string,
  ): Promise<{ ok: boolean; error?: string }>;
  terminal: {
    create(projectId: string): Promise<{
      ok: boolean;
      sessionId?: string;
      cwd?: string;
      shellLabel?: string;
      error?: string;
    }>;
    write(sessionId: string, input: string): Promise<{ ok: boolean }>;
    kill(sessionId: string): Promise<{ ok: boolean }>;
    killAll(): Promise<{ ok: boolean }>;
    onData(
      cb: (payload: {
        sessionId: string;
        chunk: string;
        stream: "stdout" | "stderr";
      }) => void,
    ): () => void;
    onExit(
      cb: (payload: { sessionId: string; code: number | null }) => void,
    ): () => void;
  };
}

export interface ProjectBinding {
  device_id: string;
  hostname: string;
  platform: string;
  local_path: string;
  last_seen_at: number;
  updated_at: number;
}

export interface ProjectSummary {
  project_id: string;
  name: string;
  default_agent_id: string | null;
  allow_execute: boolean;
  sort_order: number;
  created_at: number;
  updated_at: number;
  bindings: ProjectBinding[];
  online: boolean;
  active_device_id: string | null;
  active_local_path: string | null;
  active_source: string | null;
}

export type ThreadExecutionMode = "local" | "cloud";

export interface ThreadProjectAssignment {
  thread_id: string;
  project_id: string;
  agent_id: string;
  execution_mode: ThreadExecutionMode;
  assigned_at: number;
  updated_at: number;
}

export interface ConnectedDeviceSummary {
  device_id: string;
  hostname: string;
  platform: string;
  connected_at: number;
  last_seen_at: number;
  project_ids: string[];
}

export interface ProjectsOverviewResponse {
  projects: ProjectSummary[];
  thread_assignments: ThreadProjectAssignment[];
  connected_devices: ConnectedDeviceSummary[];
}

export function getZeronDesktopBridge(): ZeronDesktopBridge | null {
  if (typeof window === "undefined") return null;
  const candidate = (window as unknown as { zeronDesktop?: ZeronDesktopBridge })
    .zeronDesktop;
  return candidate && candidate.isDesktop ? candidate : null;
}

export function getZeronUpdaterBridge(): ZeronUpdaterBridge | null {
  if (typeof window === "undefined") return null;
  const win = window as unknown as {
    zeronDesktop?: ZeronDesktopBridge;
    zeronUpdater?: ZeronUpdaterBridge;
  };
  if (win.zeronDesktop?.isDesktop && win.zeronDesktop.updater) {
    return win.zeronDesktop.updater;
  }
  return win.zeronUpdater ?? null;
}

export function getLocalSidecarDesktopBridge(): {
  openDirectoryPicker?: () => Promise<string | null>;
} | null {
  if (typeof window === "undefined") return null;
  const candidate = (
    window as unknown as {
      octopDesktop?: { openDirectoryPicker?: () => Promise<string | null> };
    }
  ).octopDesktop;
  return candidate ?? null;
}
