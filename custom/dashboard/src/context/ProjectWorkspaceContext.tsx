import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { message } from "@/utils/antdMessage";
import { getAuthToken } from "@/api/request";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { projectsApi } from "@custom/api/projects";
import {
  getLocalSidecarDesktopBridge,
  getZeronDesktopBridge,
  type ConnectedDeviceSummary,
  type DesktopDeviceInfo,
  type DesktopTunnelStatus,
  type LocalDirEntry,
  type LocalFileReadResult,
  type LocalPathStat,
  type ProjectBinding,
  type ProjectSummary,
  type ThreadExecutionMode,
  type ThreadProjectAssignment,
} from "@custom/types/desktopWorkspace";

export type SidebarViewMode = "projects" | "experts";

const SIDEBAR_MODE_KEY = "zeron:project-sidebar:mode";
const COLLAPSED_PROJECTS_KEY = "zeron:project-folders-collapsed";

function readSidebarMode(): SidebarViewMode {
  try {
    const raw = localStorage.getItem(SIDEBAR_MODE_KEY);
    if (raw === "experts" || raw === "projects") return raw;
  } catch {
    /* ignore */
  }
  return "projects";
}

function readCollapsedProjects(): Set<string> {
  try {
    const raw = localStorage.getItem(COLLAPSED_PROJECTS_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw) as unknown;
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((item): item is string => typeof item === "string"));
    }
  } catch {
    /* ignore */
  }
  return new Set();
}

function basenameOfPath(rawPath: string): string {
  const parts = rawPath.trim().replace(/\\/g, "/").replace(/\/+$/, "").split("/").filter(Boolean);
  return parts[parts.length - 1] || rawPath.trim() || "本地项目";
}

export interface ProjectOnlineState {
  online: boolean;
  isLocalThisDevice: boolean;
  localPath: string;
  source: "desktop-ipc" | "tunnel" | "local-host" | "offline";
}

interface ProjectWorkspaceContextValue {
  isDesktopApp: boolean;
  isLocalSidecar: boolean;
  deviceInfo: DesktopDeviceInfo | null;
  tunnelStatus: DesktopTunnelStatus | null;
  projects: ProjectSummary[];
  threadAssignments: Record<string, ThreadProjectAssignment>;
  connectedDevices: ConnectedDeviceSummary[];
  loading: boolean;
  draftProjectId: string | null;
  setDraftProjectId: (
    projectId: string | null,
    executionMode?: ThreadExecutionMode,
  ) => void;
  draftExecutionMode: ThreadExecutionMode;
  setDraftExecutionMode: (mode: ThreadExecutionMode) => void;
  sidebarViewMode: SidebarViewMode;
  setSidebarViewMode: (mode: SidebarViewMode) => void;
  collapsedProjects: Set<string>;
  toggleProjectCollapsed: (projectId: string) => void;
  expandProject: (projectId: string) => void;
  refreshProjects: () => Promise<void>;
  createProjectFromPicker: (opts?: {
    defaultAgentId?: string | null;
  }) => Promise<ProjectSummary | null>;
  createProjectWithoutFolder: (
    name: string,
    defaultAgentId?: string | null,
  ) => Promise<ProjectSummary | null>;
  rebindProjectFolder: (projectId: string) => Promise<ProjectSummary | null>;
  updateProject: (
    projectId: string,
    patch: {
      name?: string;
      default_agent_id?: string | null;
      clear_default_agent?: boolean;
      allow_execute?: boolean;
    },
  ) => Promise<ProjectSummary | null>;
  deleteProject: (projectId: string) => Promise<boolean>;
  assignThreadToProject: (
    threadId: string,
    projectId: string,
    agentId: string,
    executionMode?: ThreadExecutionMode,
  ) => Promise<ThreadProjectAssignment | null>;
  unassignThread: (threadId: string) => Promise<boolean>;
  setThreadExecutionMode: (
    threadId: string,
    executionMode: ThreadExecutionMode,
  ) => Promise<ThreadProjectAssignment | null>;
  getProjectById: (projectId: string | null | undefined) => ProjectSummary | null;
  getAssignmentForThread: (
    threadId: string | null | undefined,
  ) => ThreadProjectAssignment | null;
  getProjectForThread: (
    threadId: string | null | undefined,
  ) => ProjectSummary | null;
  getProjectOnlineState: (
    project: ProjectSummary | null | undefined,
  ) => ProjectOnlineState;
  getBindingForCurrentDevice: (
    project: ProjectSummary | null | undefined,
  ) => ProjectBinding | null;
  listProjectDir: (
    projectId: string,
    relPath?: string,
  ) => Promise<{ rootPath: string; path: string; entries: LocalDirEntry[] }>;
  readProjectFile: (
    projectId: string,
    relPath: string,
  ) => Promise<LocalFileReadResult>;
  writeProjectFile: (
    projectId: string,
    relPath: string,
    content: string,
  ) => Promise<boolean>;
  statProjectPaths: (
    projectId: string,
    paths: string[],
  ) => Promise<Record<string, LocalPathStat>>;
  openInFileManager: (projectId: string, relPath?: string) => Promise<boolean>;
  openWithDefaultApp: (projectId: string, relPath: string) => Promise<boolean>;
}

const ProjectWorkspaceContext = createContext<ProjectWorkspaceContextValue | null>(
  null,
);

export function ProjectWorkspaceProvider({ children }: { children: ReactNode }) {
  const user = useCurrentUser();
  const desktopBridge = useMemo(() => getZeronDesktopBridge(), []);
  const sidecarBridge = useMemo(() => getLocalSidecarDesktopBridge(), []);
  const isDesktopApp = Boolean(desktopBridge);
  const isLocalSidecar = !desktopBridge && Boolean(sidecarBridge?.openDirectoryPicker);

  const [deviceInfo, setDeviceInfo] = useState<DesktopDeviceInfo | null>(() =>
    isLocalSidecar
      ? { deviceId: "local-host", hostname: "localhost", platform: "local" }
      : null,
  );
  const [tunnelStatus, setTunnelStatus] = useState<DesktopTunnelStatus | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [threadAssignments, setThreadAssignments] = useState<
    Record<string, ThreadProjectAssignment>
  >({});
  const [connectedDevices, setConnectedDevices] = useState<ConnectedDeviceSummary[]>(
    [],
  );
  const [loading, setLoading] = useState(false);
  const [draftProjectId, setDraftProjectIdState] = useState<string | null>(null);
  const [draftExecutionMode, setDraftExecutionMode] =
    useState<ThreadExecutionMode>("local");
  const [sidebarViewMode, setSidebarViewModeState] = useState<SidebarViewMode>(() =>
    readSidebarMode(),
  );
  const [collapsedProjects, setCollapsedProjects] = useState<Set<string>>(() =>
    readCollapsedProjects(),
  );

  const lastSyncedTokenRef = useRef<string | null | undefined>(undefined);
  const deviceInfoRef = useRef<DesktopDeviceInfo | null>(deviceInfo);
  deviceInfoRef.current = deviceInfo;
  const projectsRef = useRef<ProjectSummary[]>(projects);
  projectsRef.current = projects;
  const lastRefreshAtRef = useRef<number>(0);

  const setDraftProjectId = useCallback(
    (projectId: string | null, executionMode?: ThreadExecutionMode) => {
      setDraftProjectIdState(projectId);
      if (!projectId) {
        setDraftExecutionMode("local");
        return;
      }
      if (executionMode) {
        setDraftExecutionMode(executionMode);
        return;
      }
      const target = projectsRef.current.find((p) => p.project_id === projectId);
      setDraftExecutionMode(target?.bindings?.length ? "local" : "cloud");
    },
    [],
  );

  const setSidebarViewMode = useCallback((mode: SidebarViewMode) => {
    setSidebarViewModeState(mode);
    try {
      localStorage.setItem(SIDEBAR_MODE_KEY, mode);
    } catch {
      /* ignore */
    }
  }, []);

  const toggleProjectCollapsed = useCallback((projectId: string) => {
    setCollapsedProjects((prev) => {
      const next = new Set(prev);
      if (next.has(projectId)) next.delete(projectId);
      else next.add(projectId);
      try {
        localStorage.setItem(COLLAPSED_PROJECTS_KEY, JSON.stringify([...next]));
      } catch {
        /* ignore */
      }
      return next;
    });
  }, []);

  const expandProject = useCallback((projectId: string) => {
    setCollapsedProjects((prev) => {
      if (!prev.has(projectId)) return prev;
      const next = new Set(prev);
      next.delete(projectId);
      try {
        localStorage.setItem(COLLAPSED_PROJECTS_KEY, JSON.stringify([...next]));
      } catch {
        /* ignore */
      }
      return next;
    });
  }, []);

  // Load device identity & subscribe to Electron main-process tunnel events.
  useEffect(() => {
    if (!desktopBridge) return;
    let cancelled = false;
    void desktopBridge
      .getDeviceInfo()
      .then((info) => {
        if (!cancelled && info) setDeviceInfo(info);
      })
      .catch(() => {});
    void desktopBridge
      .getTunnelStatus()
      .then((status) => {
        if (!cancelled && status) setTunnelStatus(status);
      })
      .catch(() => {});
    const unsubscribe = desktopBridge.onTunnelStatusChange((status) => {
      if (!cancelled) setTunnelStatus(status);
    });
    return () => {
      cancelled = true;
      unsubscribe();
    };
  }, [desktopBridge]);

  // Keep Electron main-process WS tunnel authenticated with the latest JWT token.
  useEffect(() => {
    if (!desktopBridge) return;
    const syncToken = () => {
      const token = user ? getAuthToken() : null;
      if (token === lastSyncedTokenRef.current) return;
      lastSyncedTokenRef.current = token;
      void desktopBridge.syncAuthSession(token).catch(() => {});
    };
    syncToken();
    const timer = window.setInterval(syncToken, 10_000);
    window.addEventListener("storage", syncToken);
    window.addEventListener("focus", syncToken);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("storage", syncToken);
      window.removeEventListener("focus", syncToken);
    };
  }, [desktopBridge, user]);

  const syncBindingsToDesktop = useCallback(
    async (list: ProjectSummary[], devId: string | null) => {
      if (!desktopBridge || !devId) return;
      const mine = list
        .map((project) => {
          const binding = project.bindings.find((b) => b.device_id === devId);
          if (!binding) return null;
          return {
            projectId: project.project_id,
            localPath: binding.local_path,
            allowExecute: project.allow_execute,
          };
        })
        .filter((item): item is NonNullable<typeof item> => item !== null);
      try {
        await desktopBridge.syncProjectBindings(mine);
      } catch {
        /* non-fatal */
      }
    },
    [desktopBridge],
  );

  const refreshProjects = useCallback(
    async (opts?: { silent?: boolean }) => {
      if (!user) {
        setProjects([]);
        setThreadAssignments({});
        setConnectedDevices([]);
        return;
      }
      lastRefreshAtRef.current = Date.now();
      if (!opts?.silent) setLoading(true);
      try {
        const data = await projectsApi.list();
        setProjects(data.projects ?? []);
        const map: Record<string, ThreadProjectAssignment> = {};
        for (const item of data.thread_assignments ?? []) {
          map[item.thread_id] = item;
        }
        setThreadAssignments(map);
        setConnectedDevices(data.connected_devices ?? []);
        await syncBindingsToDesktop(
          data.projects ?? [],
          deviceInfoRef.current?.deviceId ?? null,
        );
      } catch {
        /* keep prior state on transient failure */
      } finally {
        if (!opts?.silent) setLoading(false);
      }
    },
    [syncBindingsToDesktop, user],
  );

  useEffect(() => {
    if (!user) {
      setProjects([]);
      setThreadAssignments({});
      setDraftProjectId(null);
      return;
    }
    void refreshProjects();
  }, [refreshProjects, setDraftProjectId, user]);

  // In browser mode (no Electron desktop bridge), silently refresh project
  // online status on tab focus/visibility and periodically when any project has
  // a desktop binding, so newly-connected desktop tunnels are picked up without
  // requiring a manual page reload.
  const hasAnyDesktopBoundProject = useMemo(
    () => projects.some((p) => p.bindings.length > 0),
    [projects],
  );

  useEffect(() => {
    if (desktopBridge || isLocalSidecar || !user) return;
    const maybeSilentRefresh = () => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - lastRefreshAtRef.current < 3000) return;
      void refreshProjects({ silent: true });
    };
    window.addEventListener("focus", maybeSilentRefresh);
    document.addEventListener("visibilitychange", maybeSilentRefresh);
    const timer = hasAnyDesktopBoundProject
      ? window.setInterval(maybeSilentRefresh, 20_000)
      : null;
    return () => {
      window.removeEventListener("focus", maybeSilentRefresh);
      document.removeEventListener("visibilitychange", maybeSilentRefresh);
      if (timer !== null) window.clearInterval(timer);
    };
  }, [desktopBridge, hasAnyDesktopBoundProject, isLocalSidecar, refreshProjects, user]);

  // Re-sync grants whenever deviceInfo finishes loading or tunnel reconnects.
  useEffect(() => {
    if (!desktopBridge || !deviceInfo?.deviceId) return;
    void syncBindingsToDesktop(projects, deviceInfo.deviceId);
  }, [desktopBridge, deviceInfo?.deviceId, projects, syncBindingsToDesktop]);

  useEffect(() => {
    if (tunnelStatus?.connected && user) {
      void refreshProjects();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tunnelStatus?.connected]);

  const pickLocalFolder = useCallback(
    async (title?: string): Promise<{ path: string; name: string } | null> => {
      if (desktopBridge) {
        return desktopBridge.pickDirectory({ title });
      }
      if (sidecarBridge?.openDirectoryPicker) {
        const picked = await sidecarBridge.openDirectoryPicker();
        if (!picked) return null;
        return { path: picked, name: basenameOfPath(picked) };
      }
      return null;
    },
    [desktopBridge, sidecarBridge],
  );

  const createProjectFromPicker = useCallback(
    async (opts?: {
      defaultAgentId?: string | null;
    }): Promise<ProjectSummary | null> => {
      const picked = await pickLocalFolder("选择本地项目文件夹");
      if (!picked) return null;
      const dev = deviceInfoRef.current;
      try {
        const res = await projectsApi.create({
          name: picked.name || basenameOfPath(picked.path),
          default_agent_id: opts?.defaultAgentId ?? null,
          allow_execute: true,
          device_id: dev?.deviceId ?? (isLocalSidecar ? "local-host" : null),
          local_path: picked.path,
          hostname: dev?.hostname ?? "",
          platform: dev?.platform ?? "",
          reuse_existing: true,
        });
        const nextList = [
          res.project,
          ...projects.filter((p) => p.project_id !== res.project.project_id),
        ];
        setProjects(nextList);
        expandProject(res.project.project_id);
        await syncBindingsToDesktop(nextList, dev?.deviceId ?? null);
        // Refresh once so server-side online flag catches up with grants.sync
        window.setTimeout(() => void refreshProjects(), 350);
        message.success(
          res.reused
            ? `已关联已有项目「${res.project.name}」`
            : `已添加本地项目「${res.project.name}」`,
        );
        return res.project;
      } catch (err) {
        message.error(
          err instanceof Error ? err.message : "创建本地项目失败，请重试",
        );
        return null;
      }
    },
    [
      expandProject,
      isLocalSidecar,
      pickLocalFolder,
      projects,
      refreshProjects,
      syncBindingsToDesktop,
    ],
  );

  const createProjectWithoutFolder = useCallback(
    async (
      name: string,
      defaultAgentId?: string | null,
    ): Promise<ProjectSummary | null> => {
      const trimmed = name.trim();
      if (!trimmed) return null;
      try {
        const res = await projectsApi.create({
          name: trimmed,
          default_agent_id: defaultAgentId ?? null,
          allow_execute: true,
          reuse_existing: false,
        });
        setProjects((prev) => [res.project, ...prev]);
        expandProject(res.project.project_id);
        message.success(`已创建项目「${res.project.name}」`);
        return res.project;
      } catch (err) {
        message.error(err instanceof Error ? err.message : "创建项目失败");
        return null;
      }
    },
    [expandProject],
  );

  const rebindProjectFolder = useCallback(
    async (projectId: string): Promise<ProjectSummary | null> => {
      const picked = await pickLocalFolder("重新选择本机项目文件夹");
      if (!picked) return null;
      const dev = deviceInfoRef.current;
      const devId = dev?.deviceId ?? (isLocalSidecar ? "local-host" : "");
      if (!devId) {
        message.warning("请在桌面端客户端中绑定本机文件夹");
        return null;
      }
      try {
        const res = await projectsApi.upsertBinding(projectId, {
          device_id: devId,
          local_path: picked.path,
          hostname: dev?.hostname ?? "",
          platform: dev?.platform ?? "",
        });
        const nextList = projects.map((p) =>
          p.project_id === projectId ? res.project : p,
        );
        setProjects(nextList);
        await syncBindingsToDesktop(nextList, devId);
        window.setTimeout(() => void refreshProjects(), 350);
        message.success(`已重新绑定本地目录：${picked.path}`);
        return res.project;
      } catch (err) {
        message.error(err instanceof Error ? err.message : "绑定目录失败");
        return null;
      }
    },
    [isLocalSidecar, pickLocalFolder, projects, refreshProjects, syncBindingsToDesktop],
  );

  const updateProject = useCallback(
    async (
      projectId: string,
      patch: {
        name?: string;
        default_agent_id?: string | null;
        clear_default_agent?: boolean;
        allow_execute?: boolean;
      },
    ): Promise<ProjectSummary | null> => {
      try {
        const res = await projectsApi.update(projectId, patch);
        const nextList = projects.map((p) =>
          p.project_id === projectId ? res.project : p,
        );
        setProjects(nextList);
        await syncBindingsToDesktop(nextList, deviceInfoRef.current?.deviceId ?? null);
        return res.project;
      } catch (err) {
        message.error(err instanceof Error ? err.message : "更新项目失败");
        return null;
      }
    },
    [projects, syncBindingsToDesktop],
  );

  const deleteProject = useCallback(
    async (projectId: string): Promise<boolean> => {
      try {
        await projectsApi.remove(projectId);
        const nextList = projects.filter((p) => p.project_id !== projectId);
        setProjects(nextList);
        setThreadAssignments((prev) => {
          const next: Record<string, ThreadProjectAssignment> = {};
          for (const [tid, row] of Object.entries(prev)) {
            if (row.project_id !== projectId) next[tid] = row;
          }
          return next;
        });
        if (draftProjectId === projectId) setDraftProjectId(null);
        await syncBindingsToDesktop(nextList, deviceInfoRef.current?.deviceId ?? null);
        return true;
      } catch (err) {
        message.error(err instanceof Error ? err.message : "删除项目失败");
        return false;
      }
    },
    [draftProjectId, projects, setDraftProjectId, syncBindingsToDesktop],
  );

  const assignThreadToProject = useCallback(
    async (
      threadId: string,
      projectId: string,
      agentId: string,
      executionMode?: ThreadExecutionMode,
    ): Promise<ThreadProjectAssignment | null> => {
      try {
        const targetProject = projectsRef.current.find(
          (p) => p.project_id === projectId,
        );
        const resolvedMode: ThreadExecutionMode =
          executionMode ??
          (targetProject?.bindings?.length ? "local" : "cloud");
        const res = await projectsApi.assignThread(projectId, threadId, {
          agent_id: agentId,
          execution_mode: resolvedMode,
        });
        setThreadAssignments((prev) => ({
          ...prev,
          [threadId]: res.assignment,
        }));
        expandProject(projectId);
        return res.assignment;
      } catch (err) {
        message.error(err instanceof Error ? err.message : "绑定会话到项目失败");
        return null;
      }
    },
    [expandProject],
  );

  const unassignThread = useCallback(async (threadId: string): Promise<boolean> => {
    try {
      await projectsApi.unassignThread(threadId);
      setThreadAssignments((prev) => {
        if (!(threadId in prev)) return prev;
        const next = { ...prev };
        delete next[threadId];
        return next;
      });
      return true;
    } catch (err) {
      message.error(err instanceof Error ? err.message : "移出项目失败");
      return false;
    }
  }, []);

  const setThreadExecutionMode = useCallback(
    async (
      threadId: string,
      executionMode: ThreadExecutionMode,
    ): Promise<ThreadProjectAssignment | null> => {
      try {
        const res = await projectsApi.setThreadMode(threadId, executionMode);
        setThreadAssignments((prev) => ({
          ...prev,
          [threadId]: res.assignment,
        }));
        return res.assignment;
      } catch (err) {
        message.error(err instanceof Error ? err.message : "切换执行模式失败");
        return null;
      }
    },
    [],
  );

  const projectById = useMemo(() => {
    const map = new Map<string, ProjectSummary>();
    for (const p of projects) map.set(p.project_id, p);
    return map;
  }, [projects]);

  const getProjectById = useCallback(
    (projectId: string | null | undefined) => {
      if (!projectId) return null;
      return projectById.get(projectId) ?? null;
    },
    [projectById],
  );

  const getAssignmentForThread = useCallback(
    (threadId: string | null | undefined) => {
      if (!threadId) return null;
      return threadAssignments[threadId] ?? null;
    },
    [threadAssignments],
  );

  const getProjectForThread = useCallback(
    (threadId: string | null | undefined) => {
      const assignment = getAssignmentForThread(threadId);
      if (!assignment) return null;
      return projectById.get(assignment.project_id) ?? null;
    },
    [getAssignmentForThread, projectById],
  );

  const getBindingForCurrentDevice = useCallback(
    (project: ProjectSummary | null | undefined): ProjectBinding | null => {
      if (!project) return null;
      const devId = deviceInfo?.deviceId;
      if (devId) {
        const mine = project.bindings.find((b) => b.device_id === devId);
        if (mine) return mine;
      }
      return project.bindings[0] ?? null;
    },
    [deviceInfo?.deviceId],
  );

  const getProjectOnlineState = useCallback(
    (project: ProjectSummary | null | undefined): ProjectOnlineState => {
      if (!project) {
        return {
          online: false,
          isLocalThisDevice: false,
          localPath: "",
          source: "offline",
        };
      }
      const myDev = deviceInfo?.deviceId;
      const myBinding = myDev
        ? project.bindings.find((b) => b.device_id === myDev) ?? null
        : null;
      const activeLocalOnThisDesktop = Boolean(
        desktopBridge &&
          myBinding &&
          tunnelStatus?.activeProjectIds.includes(project.project_id),
      );
      if (activeLocalOnThisDesktop && tunnelStatus?.connected) {
        return {
          online: true,
          isLocalThisDevice: true,
          localPath: myBinding!.local_path,
          source: "desktop-ipc",
        };
      }
      if (project.online) {
        return {
          online: true,
          isLocalThisDevice: Boolean(myDev && project.active_device_id === myDev),
          localPath: project.active_local_path || myBinding?.local_path || project.bindings[0]?.local_path || "",
          source: project.active_source === "local-host" ? "local-host" : "tunnel",
        };
      }
      return {
        online: false,
        isLocalThisDevice: Boolean(myBinding),
        localPath: myBinding?.local_path || project.bindings[0]?.local_path || "",
        source: "offline",
      };
    },
    [desktopBridge, deviceInfo?.deviceId, tunnelStatus],
  );

  const canUseDirectDesktopIpc = useCallback(
    (projectId: string) =>
      Boolean(
        desktopBridge && tunnelStatus?.activeProjectIds.includes(projectId),
      ),
    [desktopBridge, tunnelStatus?.activeProjectIds],
  );

  const listProjectDir = useCallback(
    async (projectId: string, relPath = "") => {
      if (canUseDirectDesktopIpc(projectId) && desktopBridge) {
        const res = await desktopBridge.listProjectDir(projectId, relPath);
        if (res.ok) {
          return {
            rootPath: res.rootPath ?? "",
            path: res.path ?? relPath,
            entries: res.entries ?? [],
          };
        }
        throw new Error(res.error || "读取本地目录失败");
      }
      const res = await projectsApi.listDir(
        projectId,
        relPath,
        deviceInfo?.deviceId,
      );
      return {
        rootPath: res.rootPath ?? "",
        path: res.path ?? relPath,
        entries: res.entries ?? [],
      };
    },
    [canUseDirectDesktopIpc, desktopBridge, deviceInfo?.deviceId],
  );

  const readProjectFile = useCallback(
    async (projectId: string, relPath: string): Promise<LocalFileReadResult> => {
      if (canUseDirectDesktopIpc(projectId) && desktopBridge) {
        return desktopBridge.readProjectFile(projectId, relPath);
      }
      return projectsApi.readFile(projectId, relPath, deviceInfo?.deviceId);
    },
    [canUseDirectDesktopIpc, desktopBridge, deviceInfo?.deviceId],
  );

  const writeProjectFile = useCallback(
    async (projectId: string, relPath: string, content: string) => {
      if (canUseDirectDesktopIpc(projectId) && desktopBridge) {
        const res = await desktopBridge.writeProjectFile(projectId, relPath, content);
        if (!res.ok) throw new Error(res.error || "保存文件失败");
        return true;
      }
      const res = await projectsApi.writeFile(
        projectId,
        relPath,
        content,
        deviceInfo?.deviceId,
      );
      return Boolean(res.ok);
    },
    [canUseDirectDesktopIpc, desktopBridge, deviceInfo?.deviceId],
  );

  const statProjectPaths = useCallback(
    async (
      projectId: string,
      paths: string[],
    ): Promise<Record<string, LocalPathStat>> => {
      if (!paths.length) return {};
      if (canUseDirectDesktopIpc(projectId) && desktopBridge) {
        const res = await desktopBridge.statProjectPaths(projectId, paths);
        return res.ok && res.stats ? res.stats : {};
      }
      const res = await projectsApi.statPaths(
        projectId,
        paths,
        deviceInfo?.deviceId,
      );
      return res.ok && res.stats ? res.stats : {};
    },
    [canUseDirectDesktopIpc, desktopBridge, deviceInfo?.deviceId],
  );

  const openInFileManager = useCallback(
    async (projectId: string, relPath = "") => {
      if (!desktopBridge) {
        message.info("请在桌面客户端中使用「在资源管理器中打开」");
        return false;
      }
      const res = await desktopBridge.openInFileManager(projectId, relPath);
      if (!res.ok) {
        message.error(res.error || "无法打开资源管理器");
        return false;
      }
      return true;
    },
    [desktopBridge],
  );

  const openWithDefaultApp = useCallback(
    async (projectId: string, relPath: string) => {
      if (!desktopBridge) {
        message.info("请在桌面客户端中使用「默认应用打开」");
        return false;
      }
      const res = await desktopBridge.openWithDefaultApp(projectId, relPath);
      if (!res.ok) {
        message.error(res.error || "无法使用默认应用打开文件");
        return false;
      }
      return true;
    },
    [desktopBridge],
  );

  const value = useMemo<ProjectWorkspaceContextValue>(
    () => ({
      isDesktopApp,
      isLocalSidecar,
      deviceInfo,
      tunnelStatus,
      projects,
      threadAssignments,
      connectedDevices,
      loading,
      draftProjectId,
      setDraftProjectId,
      draftExecutionMode,
      setDraftExecutionMode,
      sidebarViewMode,
      setSidebarViewMode,
      collapsedProjects,
      toggleProjectCollapsed,
      expandProject,
      refreshProjects,
      createProjectFromPicker,
      createProjectWithoutFolder,
      rebindProjectFolder,
      updateProject,
      deleteProject,
      assignThreadToProject,
      unassignThread,
      setThreadExecutionMode,
      getProjectById,
      getAssignmentForThread,
      getProjectForThread,
      getProjectOnlineState,
      getBindingForCurrentDevice,
      listProjectDir,
      readProjectFile,
      writeProjectFile,
      statProjectPaths,
      openInFileManager,
      openWithDefaultApp,
    }),
    [
      assignThreadToProject,
      collapsedProjects,
      connectedDevices,
      createProjectFromPicker,
      createProjectWithoutFolder,
      deleteProject,
      deviceInfo,
      draftExecutionMode,
      draftProjectId,
      expandProject,
      getAssignmentForThread,
      getBindingForCurrentDevice,
      getProjectById,
      getProjectForThread,
      getProjectOnlineState,
      isDesktopApp,
      isLocalSidecar,
      listProjectDir,
      loading,
      openInFileManager,
      openWithDefaultApp,
      projects,
      readProjectFile,
      rebindProjectFolder,
      refreshProjects,
      setDraftProjectId,
      setSidebarViewMode,
      setThreadExecutionMode,
      sidebarViewMode,
      statProjectPaths,
      threadAssignments,
      toggleProjectCollapsed,
      tunnelStatus,
      unassignThread,
      updateProject,
      writeProjectFile,
    ],
  );

  return (
    <ProjectWorkspaceContext.Provider value={value}>
      {children}
    </ProjectWorkspaceContext.Provider>
  );
}

export function useProjectWorkspace(): ProjectWorkspaceContextValue {
  const ctx = useContext(ProjectWorkspaceContext);
  if (!ctx) {
    throw new Error(
      "useProjectWorkspace must be used inside ProjectWorkspaceProvider",
    );
  }
  return ctx;
}
