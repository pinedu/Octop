import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  Menu,
  nativeImage,
  nativeTheme,
  net,
  shell,
  Tray,
  type IpcMainEvent,
  type IpcMainInvokeEvent,
  type MenuItemConstructorOptions,
} from "electron";
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import {
  AuthorizedWorkspaceStore,
  resolveSafePath,
} from "../src/authorized-workspaces";
import {
  DesktopAutoUpdater,
  type DesktopUpdateState,
} from "../src/desktop-updater";
import { loadOrCreateDeviceIdentity, type DeviceIdentity } from "../src/device-identity";
import { LocalTerminalManager } from "../src/local-terminal-manager";
import { executeWorkspaceOp } from "../src/local-workspace-executor";
import {
  buildWindowsTitleBarOverlay,
  defaultWindowBackground,
  formatAboutDetail,
  loadSavedWindowTheme,
  MAC_TRAFFIC_LIGHT_POSITION,
  OBSIDIAN_SURFACE_BACKGROUND,
  parseDesktopChromeTheme,
  parseDesktopWindowCommand,
  resolveWindowTheme,
  saveWindowTheme,
  type DesktopWindowCommandId,
  type ResolvedWindowTheme,
} from "../src/window-chrome";
import {
  WorkspaceTunnelClient,
  type TunnelStatusSnapshot,
} from "../src/workspace-tunnel-client";

const BRAND_TITLE = "ZERON 薪莫愁";
const BRAND_APP_ID = "com.zeron.xinmouchou";
const DEFAULT_SERVER_URL = (process.env.ZERON_DEFAULT_SERVER_URL ?? "").trim();

interface RemoteServerConfig {
  serverUrl: string;
}

interface ProbeOutcome {
  ok: boolean;
  normalizedUrl?: string;
  brandName?: string;
  error?: string;
}

let mainWindow: BrowserWindow | null = null;
let tray: Tray | null = null;
let activeOrigin: string | null = null;
let lastConnectError: string | null = null;
let quitting = false;
let currentTheme: ResolvedWindowTheme = {
  mode: "light",
  scheme: "system",
  backgroundColor: defaultWindowBackground("light"),
};

let deviceIdentity: DeviceIdentity | null = null;
let workspaceStore: AuthorizedWorkspaceStore | null = null;
let tunnelClient: WorkspaceTunnelClient | null = null;
let terminalManager: LocalTerminalManager | null = null;
let desktopUpdater: DesktopAutoUpdater | null = null;

function configPath(): string {
  return join(app.getPath("userData"), "server-config.json");
}

function normalizeServerUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const candidate = /^https?:\/\//i.test(trimmed)
    ? trimmed
    : `https://${trimmed}`;
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return null;
    }
    return parsed.origin;
  } catch {
    return null;
  }
}

function loadSavedServerUrl(): string {
  const file = configPath();
  if (!existsSync(file)) return "";
  try {
    const parsed = JSON.parse(readFileSync(file, "utf8")) as Partial<RemoteServerConfig>;
    return normalizeServerUrl(parsed.serverUrl ?? "") ?? "";
  } catch {
    return "";
  }
}

function saveServerUrl(url: string): void {
  const file = configPath();
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, JSON.stringify({ serverUrl: url }, null, 2), "utf8");
}

function resolveStartupServerUrl(): string {
  const envUrl = normalizeServerUrl(process.env.ZERON_SERVER_URL ?? "");
  if (envUrl) return envUrl;
  const saved = loadSavedServerUrl();
  if (saved) return saved;
  return normalizeServerUrl(DEFAULT_SERVER_URL) ?? "";
}

function sendToMainWindow(channel: string, payload: unknown): void {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  try {
    mainWindow.webContents.send(channel, payload);
  } catch {
    // Window may be navigating or closing.
  }
}

function initWorkspaceServices(): void {
  const userDataDir = app.getPath("userData");
  deviceIdentity = loadOrCreateDeviceIdentity(userDataDir);
  workspaceStore = new AuthorizedWorkspaceStore(userDataDir);
  tunnelClient = new WorkspaceTunnelClient(
    deviceIdentity,
    workspaceStore,
    (snapshot: TunnelStatusSnapshot) => {
      sendToMainWindow("zeron:desktop:tunnel-status-event", snapshot);
    },
  );
  terminalManager = new LocalTerminalManager({
    onData: (payload) => sendToMainWindow("zeron:desktop:term-data", payload),
    onExit: (payload) => sendToMainWindow("zeron:desktop:term-exit", payload),
  });
}

function teardownWorkspaceServices(): void {
  desktopUpdater?.stopScheduler();
  tunnelClient?.shutdown();
  terminalManager?.killAll();
}

async function launchDownloadedInstaller(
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

function shouldEnableAutoUpdateScheduler(): boolean {
  return app.isPackaged || process.env.ZERON_DESKTOP_ENABLE_DEV_UPDATE === "1";
}

function initDesktopUpdater(): void {
  const stagingDir = join(app.getPath("temp"), "zeron-desktop-update");
  desktopUpdater = new DesktopAutoUpdater({
    edition: "remote",
    currentVersion: app.getVersion(),
    platform: process.platform,
    arch: process.arch,
    stagingDir,
    serverOrigin: resolveStartupServerUrl() || null,
    fetchImpl: (url, init) => net.fetch(url, init),
    beforeInstall: async () => {
      quitting = true;
      teardownWorkspaceServices();
      return { ok: true };
    },
    launchInstaller: launchDownloadedInstaller,
    onInstallFailure: async () => {
      quitting = false;
      initWorkspaceServices();
    },
    quitApp: () => {
      quitting = true;
      app.quit();
    },
    onStateChange: (state) => {
      sendToMainWindow("zeron:desktop:update-state", state);
      updateTrayMenu(state);
      installMenu();
      if (mainWindow && !mainWindow.isDestroyed()) {
        if (state.phase === "downloading" && state.manual && state.progress !== null) {
          mainWindow.setProgressBar(Math.max(0.01, Math.min(1, state.progress / 100)));
        } else {
          mainWindow.setProgressBar(-1);
        }
      }
    },
  });
}

async function checkUpdatesFromNativeMenu(): Promise<void> {
  if (!desktopUpdater) return;
  const result = await desktopUpdater.checkForUpdates({ manual: true });
  const winVisible = Boolean(mainWindow && !mainWindow.isDestroyed() && mainWindow.isVisible());
  if (result.phase === "ready" && result.latestVersion && !winVisible) {
    const choice = await dialog.showMessageBox({
      type: "info",
      buttons: ["立即重启并更新", "稍后"],
      defaultId: 0,
      cancelId: 1,
      title: `${BRAND_TITLE} 发现新版本`,
      message: `新版本 v${result.latestVersion} 已下载完成`,
      detail: "点击「立即重启并更新」将静默覆盖安装并自动重新打开应用。",
    });
    if (choice.response === 0) {
      await triggerInstallFromNativeMenu();
    }
    return;
  }
  if (!winVisible && (result.phase === "up-to-date" || result.phase === "error")) {
    await dialog.showMessageBox({
      type: result.phase === "error" ? "error" : "info",
      buttons: ["好"],
      title: `检查更新 — ${BRAND_TITLE}`,
      message: result.phase === "error" ? "检查更新失败" : "当前已是最新版本",
      detail:
        result.phase === "error"
          ? result.error ?? "请稍后重试。"
          : `当前版本 v${result.currentVersion}。`,
    });
  }
}

async function triggerInstallFromNativeMenu(): Promise<void> {
  if (!desktopUpdater) return;
  const res = await desktopUpdater.installAndRestart();
  if (!res.ok) {
    const options = {
      type: "error" as const,
      buttons: ["好"],
      title: `更新失败 — ${BRAND_TITLE}`,
      message: "无法启动更新安装程序",
      detail: res.error ?? "请稍后重试。",
    };
    if (mainWindow && !mainWindow.isDestroyed()) {
      await dialog.showMessageBox(mainWindow, options);
    } else {
      await dialog.showMessageBox(options);
    }
  }
}

function assertTrustedDashboardEvent(event: IpcMainInvokeEvent): void {
  if (!activeOrigin) {
    throw new Error("desktop session is not connected to a server");
  }
  const senderUrl = event.senderFrame?.url ?? "";
  let parsed: URL;
  try {
    parsed = new URL(senderUrl);
  } catch {
    throw new Error("untrusted IPC sender frame");
  }
  if (parsed.origin !== activeOrigin) {
    throw new Error("cross-origin IPC call rejected");
  }
}

function isTrustedWindowChromeEvent(event: IpcMainEvent | IpcMainInvokeEvent): boolean {
  if (!mainWindow || mainWindow.isDestroyed()) return false;
  if (event.sender !== mainWindow.webContents) return false;
  if (event.senderFrame && event.senderFrame !== mainWindow.webContents.mainFrame) {
    return false;
  }
  const senderUrl = event.senderFrame?.url ?? "";
  if (!senderUrl) return false;
  try {
    const parsed = new URL(senderUrl);
    if (parsed.protocol === "file:") return true;
    return Boolean(activeOrigin && parsed.origin === activeOrigin);
  } catch {
    return false;
  }
}

function concealNativeMenuBar(win: BrowserWindow): void {
  if (process.platform === "darwin" || win.isDestroyed()) return;
  win.setAutoHideMenuBar(true);
  win.setMenuBarVisibility(false);
  win.removeMenu();
}

function applyThemeToWindow(win: BrowserWindow, theme: ResolvedWindowTheme): void {
  if (win.isDestroyed()) return;
  try {
    win.setBackgroundColor(theme.backgroundColor);
  } catch {
    // Ignore on platforms where background color cannot be updated dynamically.
  }
  if (process.platform === "win32" && !win.isFullScreen()) {
    try {
      win.setTitleBarOverlay(buildWindowsTitleBarOverlay(theme.mode, true));
    } catch {
      // Ignore if titleBarOverlay is unavailable.
    }
  }
}

function showAboutDialog(): void {
  const options = {
    type: "info" as const,
    title: `关于 ${BRAND_TITLE}`,
    message: BRAND_TITLE,
    detail: formatAboutDetail({
      version: app.getVersion(),
      serverUrl: activeOrigin,
    }),
  };
  if (mainWindow && !mainWindow.isDestroyed()) {
    void dialog.showMessageBox(mainWindow, options);
  } else {
    void dialog.showMessageBox(options);
  }
}

function runDesktopWindowCommand(id: DesktopWindowCommandId): void {
  switch (id) {
    case "reload":
      mainWindow?.webContents.reload();
      break;
    case "switch-server":
      openServerConnectPage(null);
      break;
    case "check-updates":
      void desktopUpdater?.checkForUpdates({ manual: true });
      break;
    case "install-update":
      void triggerInstallFromNativeMenu();
      break;
    case "about":
      showAboutDialog();
      break;
    case "quit":
      quitting = true;
      app.quit();
      break;
  }
}

function installWindowShortcuts(win: BrowserWindow): void {
  if (process.platform === "darwin") return;
  win.webContents.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown") return;
    const key = input.key.toLowerCase();
    const ctrlOnly = input.control && !input.alt && !input.meta && !input.shift;

    if (!input.control && !input.alt && !input.meta && !input.shift && key === "f11") {
      event.preventDefault();
      win.setFullScreen(!win.isFullScreen());
      return;
    }

    if (ctrlOnly && key === "r") {
      event.preventDefault();
      win.webContents.reload();
      return;
    }

    if (ctrlOnly && key === "q") {
      event.preventDefault();
      quitting = true;
      app.quit();
      return;
    }

    if (ctrlOnly && key === "0") {
      event.preventDefault();
      win.webContents.setZoomLevel(0);
      return;
    }

    if (ctrlOnly && (key === "=" || key === "+")) {
      event.preventDefault();
      win.webContents.setZoomLevel(Math.min(4, win.webContents.getZoomLevel() + 0.5));
      return;
    }

    if (ctrlOnly && key === "-") {
      event.preventDefault();
      win.webContents.setZoomLevel(Math.max(-3, win.webContents.getZoomLevel() - 0.5));
    }
  });
}

async function probeRemoteServer(rawUrl: string): Promise<ProbeOutcome> {
  const normalized = normalizeServerUrl(rawUrl);
  if (!normalized) {
    return {
      ok: false,
      error: "服务器地址格式无效，请输入有效的 HTTP/HTTPS 地址。",
    };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const healthRes = await net.fetch(`${normalized}/api/health`, {
      method: "GET",
      signal: controller.signal,
    });
    if (!healthRes.ok) {
      return {
        ok: false,
        error: `服务器健康检查失败 (HTTP ${healthRes.status})。`,
      };
    }
    let brandName = BRAND_TITLE;
    try {
      const brandRes = await net.fetch(`${normalized}/api/ext/branding`, {
        method: "GET",
        signal: controller.signal,
      });
      if (brandRes.ok) {
        const data = (await brandRes.json()) as { product_name?: string };
        if (data.product_name) brandName = data.product_name;
      }
    } catch {
      // Optional branding probe — health check already succeeded.
    }
    return { ok: true, normalizedUrl: normalized, brandName };
  } catch (err) {
    const detail = err instanceof Error ? err.message : String(err);
    return {
      ok: false,
      error: `无法连接到 ${normalized}：${detail}`,
    };
  } finally {
    clearTimeout(timer);
  }
}

function connectHtmlPath(): string {
  return join(__dirname, "../renderer/server-connect.html");
}

function connectPreloadPath(): string {
  return join(__dirname, "../preload/connect.js");
}

function resolveIconPath(): string | undefined {
  const candidates = [
    join(process.resourcesPath, "icon.png"),
    join(process.resourcesPath, "icon.ico"),
    join(__dirname, "../../resources/icon.png"),
  ];
  return candidates.find((p) => existsSync(p));
}

function isExternalUrl(target: string): boolean {
  try {
    const parsed = new URL(target);
    if (parsed.protocol === "file:") return false;
    if (activeOrigin && parsed.origin === activeOrigin) return false;
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

function ensureWindow(): BrowserWindow {
  if (mainWindow && !mainWindow.isDestroyed()) {
    return mainWindow;
  }
  const frameChrome =
    process.platform === "darwin"
      ? {
          titleBarStyle: "hidden" as const,
          trafficLightPosition: { ...MAC_TRAFFIC_LIGHT_POSITION },
        }
      : {
          titleBarStyle: "hidden" as const,
          autoHideMenuBar: true,
          ...(process.platform === "win32"
            ? {
                titleBarOverlay: buildWindowsTitleBarOverlay(currentTheme.mode, true),
              }
            : {}),
        };

  const win = new BrowserWindow({
    title: BRAND_TITLE,
    width: 1380,
    height: 860,
    minWidth: 1024,
    minHeight: 680,
    show: false,
    icon: resolveIconPath(),
    backgroundColor: currentTheme.backgroundColor,
    ...frameChrome,
    webPreferences: {
      preload: connectPreloadPath(),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webSecurity: true,
    },
  });

  concealNativeMenuBar(win);
  installWindowShortcuts(win);

  win.webContents.setWindowOpenHandler(({ url }) => {
    if (isExternalUrl(url)) {
      void shell.openExternal(url);
      return { action: "deny" };
    }
    return { action: "allow" };
  });

  win.webContents.on("will-navigate", (event, url) => {
    if (isExternalUrl(url)) {
      event.preventDefault();
      void shell.openExternal(url);
    }
  });

  win.on("enter-full-screen", () => {
    if (process.platform === "win32" && !win.isDestroyed()) {
      win.setTitleBarOverlay(buildWindowsTitleBarOverlay(currentTheme.mode, false));
    }
    sendToMainWindow("zeron:desktop:window-fullscreen", true);
  });

  win.on("leave-full-screen", () => {
    if (process.platform === "win32" && !win.isDestroyed()) {
      win.setTitleBarOverlay(buildWindowsTitleBarOverlay(currentTheme.mode, true));
    }
    sendToMainWindow("zeron:desktop:window-fullscreen", false);
  });

  win.on("maximize", () => {
    sendToMainWindow("zeron:desktop:window-maximized", true);
  });

  win.on("unmaximize", () => {
    sendToMainWindow("zeron:desktop:window-maximized", false);
  });

  win.on("close", (event) => {
    if (!quitting && tray) {
      event.preventDefault();
      win.hide();
    }
  });

  win.webContents.on("did-finish-load", () => {
    if (desktopUpdater) {
      sendToMainWindow("zeron:desktop:update-state", desktopUpdater.getState());
    }
  });

  win.once("ready-to-show", () => {
    concealNativeMenuBar(win);
    const initialTheme: ResolvedWindowTheme = activeOrigin
      ? currentTheme
      : {
          mode: "dark",
          scheme: currentTheme.scheme,
          backgroundColor: OBSIDIAN_SURFACE_BACKGROUND,
        };
    applyThemeToWindow(win, initialTheme);
    win.show();
  });

  mainWindow = win;
  return win;
}

function openServerConnectPage(errorMessage: string | null = null): void {
  lastConnectError = errorMessage;
  activeOrigin = null;
  tunnelClient?.setSession("", null);
  terminalManager?.killAll();
  const win = ensureWindow();
  applyThemeToWindow(win, {
    mode: "dark",
    scheme: currentTheme.scheme,
    backgroundColor: OBSIDIAN_SURFACE_BACKGROUND,
  });
  void win.loadFile(connectHtmlPath());
  win.show();
  win.focus();
}

function loadRemoteServer(origin: string): void {
  if (activeOrigin && activeOrigin !== origin) {
    tunnelClient?.setSession("", null);
    terminalManager?.killAll();
  }
  activeOrigin = origin;
  lastConnectError = null;
  if (desktopUpdater) {
    desktopUpdater.setServerOrigin(origin);
    if (shouldEnableAutoUpdateScheduler()) {
      desktopUpdater.startScheduler();
    }
  }
  const win = ensureWindow();
  void win.loadURL(`${origin}/login`);
  win.show();
  win.focus();
}

function installMenu(): void {
  // On Windows/Linux, keep the native Win32 menu bar permanently absent so
  // pressing Alt never reveals a retro "File / Edit / View" bar. Everyday
  // editing shortcuts work natively in Chromium, and app shortcuts are wired
  // via `installWindowShortcuts`.
  if (process.platform !== "darwin") {
    Menu.setApplicationMenu(null);
    return;
  }

  const updateState = desktopUpdater?.getState();
  const updateMenuItem: MenuItemConstructorOptions =
    updateState?.phase === "ready" && updateState.latestVersion
      ? {
          label: `重启并更新到 v${updateState.latestVersion}`,
          click: () => void triggerInstallFromNativeMenu(),
        }
      : updateState?.phase === "downloading" || updateState?.phase === "verifying"
        ? {
            label: `正在下载更新${updateState.latestVersion ? ` v${updateState.latestVersion}` : ""}${updateState.progress !== null ? ` (${updateState.progress}%)` : "…"}`,
            enabled: false,
          }
        : {
            label: "检查更新…",
            click: () => void checkUpdatesFromNativeMenu(),
          };

  const template: MenuItemConstructorOptions[] = [
    {
      label: BRAND_TITLE,
      submenu: [
        {
          label: `关于 ${BRAND_TITLE}`,
          click: () => showAboutDialog(),
        },
        updateMenuItem,
        { type: "separator" },
        {
          label: "切换服务器…",
          click: () => openServerConnectPage(null),
        },
        {
          label: "刷新页面",
          accelerator: "CmdOrCtrl+R",
          click: () => mainWindow?.webContents.reload(),
        },
        { type: "separator" },
        {
          label: "退出",
          accelerator: "CmdOrCtrl+Q",
          click: () => {
            quitting = true;
            app.quit();
          },
        },
      ],
    },
    { role: "editMenu" },
    { role: "windowMenu" },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function updateTrayMenu(state?: DesktopUpdateState): void {
  if (!tray) return;
  const current = state ?? desktopUpdater?.getState();
  const updateItem: MenuItemConstructorOptions =
    current?.phase === "ready" && current.latestVersion
      ? {
          label: `重启并更新到 v${current.latestVersion}`,
          click: () => void triggerInstallFromNativeMenu(),
        }
      : current?.phase === "downloading" || current?.phase === "verifying"
        ? {
            label: `正在下载更新${current.latestVersion ? ` v${current.latestVersion}` : ""}${current.progress !== null ? ` (${current.progress}%)` : "…"}`,
            enabled: false,
          }
        : {
            label: "检查更新…",
            click: () => void checkUpdatesFromNativeMenu(),
          };

  tray.setToolTip(
    current?.phase === "ready" && current.latestVersion
      ? `${BRAND_TITLE} — 新版本 v${current.latestVersion} 已就绪`
      : BRAND_TITLE,
  );

  tray.setContextMenu(
    Menu.buildFromTemplate([
      {
        label: `打开 ${BRAND_TITLE}`,
        click: () => {
          const win = ensureWindow();
          win.show();
          win.focus();
        },
      },
      updateItem,
      {
        label: "切换服务器地址…",
        click: () => openServerConnectPage(null),
      },
      { type: "separator" },
      {
        label: "退出",
        click: () => {
          quitting = true;
          app.quit();
        },
      },
    ]),
  );
}

function installTray(): void {
  const iconFile = resolveIconPath();
  if (!iconFile) return;
  try {
    const img = nativeImage.createFromPath(iconFile);
    if (img.isEmpty()) return;
    tray = new Tray(img);
    updateTrayMenu();
    tray.on("click", () => {
      const win = ensureWindow();
      win.show();
      win.focus();
    });
  } catch {
    tray = null;
  }
}

function registerIpc(): void {
  // ── Server Connect Page IPC ─────────────────────────────────────────────
  ipcMain.handle("zeron:connect:get-state", () => ({
    savedUrl: loadSavedServerUrl(),
    defaultUrl: normalizeServerUrl(DEFAULT_SERVER_URL) ?? "",
    version: app.getVersion(),
    error: lastConnectError,
    theme: {
      mode: currentTheme.mode,
      scheme: currentTheme.scheme,
    },
  }));

  ipcMain.handle("zeron:connect:probe", async (_event, rawUrl: string) =>
    probeRemoteServer(rawUrl),
  );

  ipcMain.handle("zeron:connect:apply", async (_event, rawUrl: string) => {
    const probed = await probeRemoteServer(rawUrl);
    if (!probed.ok || !probed.normalizedUrl) {
      return probed;
    }
    saveServerUrl(probed.normalizedUrl);
    loadRemoteServer(probed.normalizedUrl);
    return probed;
  });

  // ── Desktop Window Chrome & Theme Sync IPC ──────────────────────────────
  ipcMain.on("zeron:desktop:window-chrome-theme", (event, rawTheme: unknown) => {
    if (!isTrustedWindowChromeEvent(event)) return;
    const parsed = parseDesktopChromeTheme(rawTheme);
    if (!parsed) return;
    const scheme = parsed.scheme ?? parsed.mode;
    const backgroundColor = parsed.backgroundColor ?? defaultWindowBackground(parsed.mode);
    currentTheme = {
      mode: parsed.mode,
      scheme,
      backgroundColor,
    };
    nativeTheme.themeSource = scheme;
    try {
      const shouldPersistBg = scheme === parsed.mode;
      saveWindowTheme(
        app.getPath("userData"),
        shouldPersistBg ? { scheme, backgroundColor } : { scheme },
      );
    } catch {
      // Ignore disk persistence errors.
    }
    if (mainWindow && !mainWindow.isDestroyed()) {
      applyThemeToWindow(mainWindow, currentTheme);
    }
  });

  ipcMain.handle("zeron:desktop:window-command", (event, rawId: unknown) => {
    if (!isTrustedWindowChromeEvent(event)) {
      return { ok: false };
    }
    const id = parseDesktopWindowCommand(rawId);
    if (!id) return { ok: false };
    runDesktopWindowCommand(id);
    return { ok: true };
  });

  ipcMain.on("zeron:desktop:window-minimize", (event) => {
    if (!isTrustedWindowChromeEvent(event)) return;
    mainWindow?.minimize();
  });

  ipcMain.on("zeron:desktop:window-toggle-maximize", (event) => {
    if (!isTrustedWindowChromeEvent(event)) return;
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (mainWindow.isMaximized()) {
      mainWindow.unmaximize();
    } else {
      mainWindow.maximize();
    }
  });

  ipcMain.on("zeron:desktop:window-close", (event) => {
    if (!isTrustedWindowChromeEvent(event)) return;
    mainWindow?.close();
  });

  ipcMain.handle("zeron:desktop:window-is-maximized", (event) => {
    if (!isTrustedWindowChromeEvent(event)) return false;
    return Boolean(mainWindow && !mainWindow.isDestroyed() && mainWindow.isMaximized());
  });

  // ── Desktop Auto-Update IPC ─────────────────────────────────────────────
  ipcMain.handle("zeron:desktop:update-get-state", (event) => {
    if (!isTrustedWindowChromeEvent(event)) return null;
    return desktopUpdater?.getState() ?? null;
  });

  ipcMain.handle("zeron:desktop:update-check", async (event) => {
    if (!isTrustedWindowChromeEvent(event)) return null;
    return (await desktopUpdater?.checkForUpdates({ manual: true })) ?? null;
  });

  ipcMain.handle("zeron:desktop:update-install", async (event) => {
    if (!isTrustedWindowChromeEvent(event)) {
      return { ok: false, error: "未受信任的更新调用来源。" };
    }
    return (await desktopUpdater?.installAndRestart()) ?? {
      ok: false,
      error: "更新服务尚未初始化。",
    };
  });

  // ── Desktop Local Project Workspace & Studio Terminal IPC ──────────────
  ipcMain.handle("zeron:desktop:device-info", (event) => {
    assertTrustedDashboardEvent(event);
    return deviceIdentity;
  });

  ipcMain.handle(
    "zeron:desktop:pick-directory",
    async (
      event,
      opts?: { title?: string; defaultPath?: string },
    ): Promise<{ path: string; name: string } | null> => {
      assertTrustedDashboardEvent(event);
      if (!workspaceStore) return null;
      const owner = BrowserWindow.fromWebContents(event.sender) ?? mainWindow;
      const result = await dialog.showOpenDialog(owner ?? undefined, {
        title: opts?.title || "选择本地项目文件夹",
        defaultPath:
          opts?.defaultPath && existsSync(opts.defaultPath) ? opts.defaultPath : undefined,
        properties: ["openDirectory", "createDirectory"],
      });
      if (result.canceled || result.filePaths.length === 0) {
        return null;
      }
      const chosen = workspaceStore.authorizeDirectory(result.filePaths[0]);
      const name = basename(chosen) || chosen;
      return { path: chosen, name };
    },
  );

  ipcMain.handle("zeron:desktop:sync-auth", (event, accessToken: string | null) => {
    assertTrustedDashboardEvent(event);
    if (tunnelClient && activeOrigin) {
      tunnelClient.setSession(activeOrigin, accessToken);
    }
    return { ok: true };
  });

  ipcMain.handle(
    "zeron:desktop:sync-projects",
    (
      event,
      bindings: Array<{ projectId: string; localPath: string; allowExecute?: boolean }>,
    ) => {
      assertTrustedDashboardEvent(event);
      if (!workspaceStore) return { activeProjectIds: [] };
      const list = Array.isArray(bindings) ? bindings : [];
      const active = workspaceStore.syncProjectBindings(list);
      tunnelClient?.pushGrants();
      return { activeProjectIds: active.map((item) => item.projectId) };
    },
  );

  ipcMain.handle("zeron:desktop:tunnel-status", (event) => {
    assertTrustedDashboardEvent(event);
    return (
      tunnelClient?.getStatus() ?? {
        connected: false,
        connecting: false,
        deviceId: deviceIdentity?.deviceId ?? "",
        hostname: deviceIdentity?.hostname ?? "",
        platform: deviceIdentity?.platform ?? process.platform,
        activeProjectIds: [],
        error: null,
      }
    );
  });

  ipcMain.handle(
    "zeron:desktop:fs-list",
    async (event, payload: { projectId: string; relPath?: string }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      return executeWorkspaceOp(grant.localPath, "fs_list", { path: payload?.relPath ?? "" });
    },
  );

  ipcMain.handle(
    "zeron:desktop:fs-read",
    async (event, payload: { projectId: string; relPath: string }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      return executeWorkspaceOp(grant.localPath, "fs_read", { path: payload?.relPath ?? "" });
    },
  );

  ipcMain.handle(
    "zeron:desktop:fs-write",
    async (event, payload: { projectId: string; relPath: string; content: string }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      return executeWorkspaceOp(grant.localPath, "fs_write", {
        path: payload?.relPath ?? "",
        content: payload?.content ?? "",
      });
    },
  );

  ipcMain.handle(
    "zeron:desktop:fs-stat",
    async (event, payload: { projectId: string; paths: string[] }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      return executeWorkspaceOp(grant.localPath, "fs_stat", { paths: payload?.paths ?? [] });
    },
  );

  ipcMain.handle(
    "zeron:desktop:open-in-explorer",
    async (event, payload: { projectId: string; relPath?: string }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      try {
        const target = resolveSafePath(grant.localPath, payload?.relPath ?? "");
        if (payload?.relPath && statSync(target.absPath).isFile()) {
          shell.showItemInFolder(target.absPath);
          return { ok: true };
        }
        const err = await shell.openPath(target.absPath);
        return err ? { ok: false, error: err } : { ok: true };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : String(err) };
      }
    },
  );

  ipcMain.handle(
    "zeron:desktop:open-default-app",
    async (event, payload: { projectId: string; relPath: string }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      try {
        const target = resolveSafePath(grant.localPath, payload?.relPath ?? "");
        const err = await shell.openPath(target.absPath);
        return err ? { ok: false, error: err } : { ok: true };
      } catch (err) {
        return { ok: false, error: err instanceof Error ? err.message : String(err) };
      }
    },
  );

  ipcMain.handle(
    "zeron:desktop:term-create",
    (event, payload: { projectId: string }) => {
      assertTrustedDashboardEvent(event);
      const grant = workspaceStore?.getGrant(payload?.projectId ?? "");
      if (!grant) return { ok: false, error: "项目文件夹未在本机授权或未绑定" };
      if (!grant.allowExecute) {
        return { ok: false, error: "当前项目已关闭本地命令行执行权限" };
      }
      if (!terminalManager) return { ok: false, error: "终端服务未就绪" };
      const created = terminalManager.createSession(grant.projectId, grant.localPath);
      return { ok: true, ...created };
    },
  );

  ipcMain.handle(
    "zeron:desktop:term-write",
    (event, payload: { sessionId: string; input: string }) => {
      assertTrustedDashboardEvent(event);
      const ok = terminalManager?.write(payload?.sessionId ?? "", payload?.input ?? "") ?? false;
      return { ok };
    },
  );

  ipcMain.handle(
    "zeron:desktop:term-kill",
    (event, payload: { sessionId: string }) => {
      assertTrustedDashboardEvent(event);
      const ok = terminalManager?.killSession(payload?.sessionId ?? "") ?? false;
      return { ok };
    },
  );

  ipcMain.handle("zeron:desktop:term-kill-all", (event) => {
    assertTrustedDashboardEvent(event);
    terminalManager?.killAll();
    return { ok: true };
  });
}

const singleLock = app.requestSingleInstanceLock();
if (!singleLock) {
  app.quit();
} else {
  if (process.platform === "win32") {
    app.setAppUserModelId(BRAND_APP_ID);
  }

  app.on("second-instance", () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });

  app.on("before-quit", () => {
    quitting = true;
    teardownWorkspaceServices();
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") {
      quitting = true;
      teardownWorkspaceServices();
      app.quit();
    }
  });

  void app.whenReady().then(async () => {
    const savedTheme = loadSavedWindowTheme(app.getPath("userData"));
    nativeTheme.themeSource = savedTheme.scheme;
    currentTheme = resolveWindowTheme(savedTheme, nativeTheme.shouldUseDarkColors);

    nativeTheme.on("updated", () => {
      if (currentTheme.scheme !== "system") return;
      const nextMode = nativeTheme.shouldUseDarkColors ? "dark" : "light";
      currentTheme = {
        mode: nextMode,
        scheme: "system",
        backgroundColor: defaultWindowBackground(nextMode),
      };
      if (mainWindow && !mainWindow.isDestroyed()) {
        applyThemeToWindow(mainWindow, currentTheme);
      }
      sendToMainWindow("zeron:connect:theme-event", {
        mode: currentTheme.mode,
        scheme: currentTheme.scheme,
      });
    });

    initWorkspaceServices();
    initDesktopUpdater();
    registerIpc();
    installMenu();
    installTray();

    const startupUrl = resolveStartupServerUrl();
    if (!startupUrl) {
      openServerConnectPage(null);
      return;
    }
    const probed = await probeRemoteServer(startupUrl);
    if (probed.ok && probed.normalizedUrl) {
      loadRemoteServer(probed.normalizedUrl);
    } else {
      openServerConnectPage(
        probed.error ?? `无法连接预设服务器 ${startupUrl}，请检查网络或重新填写地址。`,
      );
    }
  });
}
