import { request } from "@/api/request";
import type {
  LocalDirEntry,
  LocalFileReadResult,
  LocalPathStat,
  ProjectSummary,
  ProjectsOverviewResponse,
  ThreadExecutionMode,
  ThreadProjectAssignment,
} from "@custom/types/desktopWorkspace";

export const projectsApi = {
  list(): Promise<ProjectsOverviewResponse> {
    return request<ProjectsOverviewResponse>("/ext/projects");
  },

  create(body: {
    name: string;
    default_agent_id?: string | null;
    allow_execute?: boolean;
    device_id?: string | null;
    local_path?: string | null;
    hostname?: string;
    platform?: string;
    reuse_existing?: boolean;
  }): Promise<{ project: ProjectSummary; reused: boolean }> {
    return request<{ project: ProjectSummary; reused: boolean }>(
      "/ext/projects",
      {
        method: "POST",
        body: JSON.stringify(body),
      },
    );
  },

  update(
    projectId: string,
    body: {
      name?: string;
      default_agent_id?: string | null;
      clear_default_agent?: boolean;
      allow_execute?: boolean;
    },
  ): Promise<{ project: ProjectSummary }> {
    return request<{ project: ProjectSummary }>(
      `/ext/projects/${encodeURIComponent(projectId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(body),
      },
    );
  },

  remove(projectId: string): Promise<{ ok: boolean; project_id: string }> {
    return request<{ ok: boolean; project_id: string }>(
      `/ext/projects/${encodeURIComponent(projectId)}`,
      { method: "DELETE" },
    );
  },

  upsertBinding(
    projectId: string,
    body: {
      device_id: string;
      local_path: string;
      hostname?: string;
      platform?: string;
    },
  ): Promise<{ project: ProjectSummary }> {
    return request<{ project: ProjectSummary }>(
      `/ext/projects/${encodeURIComponent(projectId)}/binding`,
      {
        method: "PUT",
        body: JSON.stringify(body),
      },
    );
  },

  assignThread(
    projectId: string,
    threadId: string,
    body: { agent_id?: string; execution_mode?: ThreadExecutionMode } = {},
  ): Promise<{ assignment: ThreadProjectAssignment }> {
    return request<{ assignment: ThreadProjectAssignment }>(
      `/ext/projects/${encodeURIComponent(projectId)}/threads/${encodeURIComponent(threadId)}`,
      {
        method: "PUT",
        body: JSON.stringify(body),
      },
    );
  },

  unassignThread(
    threadId: string,
  ): Promise<{ ok: boolean; removed: boolean; thread_id: string }> {
    return request<{ ok: boolean; removed: boolean; thread_id: string }>(
      `/ext/projects/threads/${encodeURIComponent(threadId)}`,
      { method: "DELETE" },
    );
  },

  setThreadMode(
    threadId: string,
    executionMode: ThreadExecutionMode,
  ): Promise<{ assignment: ThreadProjectAssignment }> {
    return request<{ assignment: ThreadProjectAssignment }>(
      `/ext/projects/threads/${encodeURIComponent(threadId)}/mode`,
      {
        method: "PATCH",
        body: JSON.stringify({ execution_mode: executionMode }),
      },
    );
  },

  listDir(
    projectId: string,
    relPath = "",
    deviceId?: string | null,
  ): Promise<{
    ok: boolean;
    rootPath?: string;
    path?: string;
    entries?: LocalDirEntry[];
  }> {
    const params = new URLSearchParams();
    if (relPath) params.set("path", relPath);
    if (deviceId) params.set("device_id", deviceId);
    const qs = params.toString();
    return request(
      `/ext/projects/${encodeURIComponent(projectId)}/fs/list${qs ? `?${qs}` : ""}`,
    );
  },

  readFile(
    projectId: string,
    relPath: string,
    deviceId?: string | null,
  ): Promise<LocalFileReadResult> {
    const params = new URLSearchParams({ path: relPath });
    if (deviceId) params.set("device_id", deviceId);
    return request<LocalFileReadResult>(
      `/ext/projects/${encodeURIComponent(projectId)}/fs/file?${params.toString()}`,
    );
  },

  writeFile(
    projectId: string,
    relPath: string,
    content: string,
    deviceId?: string | null,
  ): Promise<{ ok: boolean; path?: string; size?: number; mtimeMs?: number }> {
    const params = new URLSearchParams();
    if (deviceId) params.set("device_id", deviceId);
    const qs = params.toString();
    return request(
      `/ext/projects/${encodeURIComponent(projectId)}/fs/file${qs ? `?${qs}` : ""}`,
      {
        method: "PUT",
        body: JSON.stringify({ path: relPath, content }),
      },
    );
  },

  statPaths(
    projectId: string,
    paths: string[],
    deviceId?: string | null,
  ): Promise<{ ok: boolean; stats?: Record<string, LocalPathStat> }> {
    const params = new URLSearchParams();
    if (deviceId) params.set("device_id", deviceId);
    const qs = params.toString();
    return request(
      `/ext/projects/${encodeURIComponent(projectId)}/fs/stat${qs ? `?${qs}` : ""}`,
      {
        method: "POST",
        body: JSON.stringify({ paths }),
      },
    );
  },
};
