import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  Menu,
  nativeImage,
  net,
  shell,
  Tray,
  type IpcMainInvokeEvent,
  type MenuItemConstructorOptions,
} from "electron";
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import {
  AuthorizedWorkspaceStore,
  resolveSafePath,
} from "../src/authorized-workspaces";
import { loadOrCreateDeviceIdentity, type DeviceIdentity } from "../src/device-identity";
import { LocalTerminalManager } from "../src/local-terminal-manager";
import { executeWorkspaceOp } from "../src/local-workspace-executor";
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

let deviceIdentity: DeviceIdentity | null = null;
let workspaceStore: AuthorizedWorkspaceStore | null = null;
let tunnelClient: WorkspaceTunnelClient | null = null;
let terminalManager: LocalTerminalManager | null = null;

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
  tunnelClient?.shutdown();
  terminalManager?.killAll();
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
  const win = new BrowserWindow({
    title: BRAND_TITLE,
    width: 1380,
    height: 860,
    minWidth: 1024,
    minHeight: 680,
    show: false,
    icon: resolveIconPath(),
    webPreferences: {
      preload: connectPreloadPath(),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webSecurity: true,
    },
  });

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

  win.on("close", (event) => {
    if (!quitting && tray) {
      event.preventDefault();
      win.hide();
    }
  });

  win.once("ready-to-show", () => {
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
  const win = ensureWindow();
  void win.loadURL(`${origin}/login`);
  win.show();
  win.focus();
}

function installMenu(): void {
  const template: MenuItemConstructorOptions[] = [
    {
      label: "平台",
      submenu: [
        {
          label: "切换企业服务器地址…",
          click: () => openServerConnectPage(null),
        },
        {
          label: "重新加载",
          accelerator: "CmdOrCtrl+R",
          click: () => mainWindow?.webContents.reload(),
        },
        { type: "separator" },
        {
          label: `关于 ${BRAND_TITLE}`,
          click: () => {
            const tunnel = tunnelClient?.getStatus();
            void dialog.showMessageBox({
              type: "info",
              title: `关于 ${BRAND_TITLE}`,
              message: BRAND_TITLE,
              detail: [
                `版本：v${app.getVersion()}`,
                `运行模式：企业客户端（云边协同本地工作区）`,
                `当前服务器：${activeOrigin ?? "未连接"}`,
                `本机设备：${deviceIdentity?.deviceId ?? "-"}`,
                `工作区隧道：${tunnel?.connected ? "已连接" : "未连接"}`,
              ].join("\n"),
            });
          },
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
    { role: "viewMenu" },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function installTray(): void {
  const iconFile = resolveIconPath();
  if (!iconFile) return;
  try {
    const img = nativeImage.createFromPath(iconFile);
    if (img.isEmpty()) return;
    tray = new Tray(img);
    tray.setToolTip(BRAND_TITLE);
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
    initWorkspaceServices();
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
