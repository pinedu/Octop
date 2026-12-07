import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Dropdown, Input, Modal, Tooltip } from "antd";
import type { MenuProps } from "antd";
import {
  ChevronRight,
  Clock,
  Folder,
  FolderInput,
  FolderOpen,
  FolderOutput,
  FolderPlus,
  GitFork,
  GraduationCap,
  Link2,
  Loader2,
  MessageSquare,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Search,
  Settings2,
  SquarePen,
  Trash2,
} from "lucide-react";
import cx from "classnames";
import { useTranslation } from "react-i18next";
import type { OctopAgent } from "@/context/AgentContext";
import { octopThreadsApi } from "@/api/modules/octopThreads";
import { sortSessions, toSession, type Session } from "@/pages/Chat/hooks/useSessions";
import { onSessionEvent, onStreamEvent } from "@/pages/Chat/hooks/chatStore";
import { useSessionWorkIds } from "@/pages/Chat/hooks/useSessionWorkIds";
import {
  resolveSessionWorkStatus,
  type SessionWorkStatus,
} from "@/pages/Chat/utils/sessionWorkStatus";
import {
  confirmDeleteConversation,
  deleteConversation,
} from "@/pages/Chat/utils/deleteConversation";
import { formatThreadTitle } from "@/pages/Chat/utils/threadTitle";
import { isImeComposing } from "@/utils/ime";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import type { ProjectSummary } from "@custom/types/desktopWorkspace";
import ProjectSettingsModal from "./ProjectSettingsModal";
import styles from "./index.module.less";

export interface ProjectChatSidebarProps {
  agents: OctopAgent[];
  activeId: string | null;
  activeAgentId: string | null;
  activeSessions: Session[];
  onSelect: (sessionId: string, agentId: string) => void;
  onNewChat: (agentId: string) => void;
  onDeleteActive: (
    id: string,
    compact: boolean,
  ) => void | Promise<boolean | null | void>;
  onRenameActive: (id: string, name: string) => void;
  onPinActive: (id: string, pinned: boolean) => void;
  onFork: (id: string, agentId?: string | null) => void;
  onShare?: (id: string, agentId?: string | null) => void;
  activeForkDisabled?: boolean;
  /** Optional switcher callback to toggle back to upstream Expert grouping. */
  onSwitchToExpertsView?: () => void;
}

interface IndexedSession {
  session: Session;
  agentId: string;
}

const SESSION_FETCH_LIMIT = 50;

function isInternalSubagentThread(row: {
  thread_id?: string | null;
  session_key?: string | null;
  title?: string | null;
}): boolean {
  const tid = (row.thread_id ?? "").trim();
  const sk = (row.session_key ?? "").trim();
  const title = (row.title ?? "").trim();
  if (tid.includes("~")) return true;
  if (sk.includes(":peer:")) return true;
  if (title.startsWith("来自团队 ")) return true;
  return false;
}

function shortExpertLabel(name: string | undefined): string | null {
  if (!name) return null;
  const trimmed = name.trim();
  if (!trimmed || trimmed === "智能助手") return null;
  const dotIdx = trimmed.indexOf("·");
  return (dotIdx > 0 ? trimmed.slice(0, dotIdx) : trimmed).trim();
}

const ChatSessionRow = memo(function ChatSessionRow({
  item,
  expertLabel,
  isActive,
  workStatus,
  currentProjectId,
  projects,
  onSelect,
  onRename,
  onPin,
  onFork,
  onShare,
  onDelete,
  onMoveToProject,
  onRemoveFromProject,
  forkDisabled,
}: {
  item: IndexedSession;
  expertLabel?: string | null;
  isActive: boolean;
  workStatus: SessionWorkStatus;
  currentProjectId: string | null;
  projects: ProjectSummary[];
  onSelect: () => void;
  onRename: (name: string) => void;
  onPin: (pinned: boolean) => void;
  onFork: () => void;
  onShare?: () => void;
  onDelete: (compact: boolean) => void | Promise<boolean | null | void>;
  onMoveToProject: (projectId: string) => void;
  onRemoveFromProject: () => void;
  forkDisabled?: boolean;
}) {
  const { t } = useTranslation();
  const { session } = item;
  const [editing, setEditing] = useState(false);
  const [editValue, setEditValue] = useState(session.name);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!editing) setEditValue(session.name);
  }, [editing, session.name]);

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [editing]);

  const commit = useCallback(() => {
    const trimmed = editValue.trim();
    if (trimmed && trimmed !== session.name) {
      onRename(trimmed);
    } else {
      setEditValue(session.name);
    }
    setEditing(false);
  }, [editValue, onRename, session.name]);

  const moveTargets = projects.filter((p) => p.project_id !== currentProjectId);

  const menuItems: MenuProps["items"] = [
    ...(moveTargets.length > 0
      ? [
          {
            key: "move-project",
            label: "移动到项目",
            icon: <FolderInput size={14} />,
            children: moveTargets.map((proj) => ({
              key: `move:${proj.project_id}`,
              label: proj.name,
              icon: <Folder size={13} />,
              onClick: ({ domEvent }: { domEvent: { stopPropagation(): void } }) => {
                domEvent.stopPropagation();
                onMoveToProject(proj.project_id);
              },
            })),
          },
        ]
      : []),
    ...(currentProjectId
      ? [
          {
            key: "remove-from-project",
            label: "移出到聊天",
            icon: <FolderOutput size={14} />,
            onClick: ({ domEvent }: { domEvent: { stopPropagation(): void } }) => {
              domEvent.stopPropagation();
              onRemoveFromProject();
            },
          },
        ]
      : []),
    ...(moveTargets.length > 0 || currentProjectId
      ? [{ type: "divider" as const }]
      : []),
    {
      key: "pin",
      label: session.pinned ? t("chat.unpin", "取消置顶") : t("chat.pin", "置顶"),
      icon: session.pinned ? <PinOff size={14} /> : <Pin size={14} />,
      onClick: ({ domEvent }) => {
        domEvent.stopPropagation();
        onPin(!session.pinned);
      },
    },
    {
      key: "rename",
      label: t("common.rename", "重命名"),
      icon: <Pencil size={14} />,
      onClick: ({ domEvent }) => {
        domEvent.stopPropagation();
        setEditing(true);
      },
    },
    ...(onShare
      ? [
          {
            key: "share",
            label: t("chat.publicShare.action", "分享链接"),
            icon: <Link2 size={14} />,
            onClick: ({ domEvent }: { domEvent: { stopPropagation(): void } }) => {
              domEvent.stopPropagation();
              onShare();
            },
          },
        ]
      : []),
    {
      key: "fork",
      label: t("chat.fork", "分叉"),
      icon: <GitFork size={14} />,
      disabled: Boolean(forkDisabled) || !session.hasActivity,
      onClick: ({ domEvent }) => {
        domEvent.stopPropagation();
        onFork();
      },
    },
    {
      key: "delete",
      label: t("common.delete", "删除"),
      icon: <Trash2 size={14} />,
      danger: true,
      onClick: ({ domEvent }) => {
        domEvent.stopPropagation();
        confirmDeleteConversation(t, (compact) => onDelete(compact));
      },
    },
  ];

  return (
    <div
      className={cx(styles.sessionRow, isActive && styles.sessionRowActive)}
      onClick={() => {
        if (!editing) onSelect();
      }}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" && !editing) onSelect();
      }}
    >
      <span className={styles.sessionIcon}>
        <MessageSquare size={13} strokeWidth={1.8} />
      </span>
      {editing ? (
        <input
          ref={inputRef}
          className={styles.sessionEditInput}
          value={editValue}
          onChange={(e) => setEditValue(e.target.value)}
          onBlur={commit}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => {
            if (isImeComposing(e)) return;
            if (e.key === "Enter") commit();
            if (e.key === "Escape") {
              setEditValue(session.name);
              setEditing(false);
            }
          }}
        />
      ) : (
        <span className={styles.sessionTitle} title={session.name}>
          {session.name}
        </span>
      )}
      {!editing ? (
        <span className={styles.sessionRight}>
          {expertLabel ? (
            <span className={styles.expertTag} title={expertLabel}>
              {expertLabel}
            </span>
          ) : null}
          {session.pinned ? (
            <span className={styles.pinIcon} title={t("chat.pin", "置顶")}>
              <Pin size={11} />
            </span>
          ) : null}
          {workStatus === "working" ? (
            <span
              className={styles.runningRing}
              title={t("chat.sessionWorking", "正在执行")}
            >
              <Loader2 size={13} strokeWidth={2.4} />
            </span>
          ) : workStatus === "waiting" ? (
            <span
              className={styles.waitingIcon}
              title={t("chat.sessionWaiting", "等待确认")}
            >
              <Clock size={12} strokeWidth={2.2} />
            </span>
          ) : null}
          <Dropdown
            menu={{ items: menuItems }}
            trigger={["click"]}
            placement="bottomRight"
          >
            <button
              type="button"
              className={styles.sessionMoreBtn}
              aria-label={t("common.more", "更多")}
              onClick={(e) => e.stopPropagation()}
            >
              <MoreHorizontal size={14} />
            </button>
          </Dropdown>
        </span>
      ) : null}
    </div>
  );
});

export default function ProjectChatSidebar({
  agents,
  activeId,
  activeAgentId,
  activeSessions,
  onSelect,
  onNewChat,
  onDeleteActive,
  onRenameActive,
  onPinActive,
  onFork,
  onShare,
  activeForkDisabled,
  onSwitchToExpertsView,
}: ProjectChatSidebarProps) {
  const { t } = useTranslation();
  const {
    isDesktopApp,
    isLocalSidecar,
    projects,
    threadAssignments,
    draftProjectId,
    setDraftProjectId,
    collapsedProjects,
    toggleProjectCollapsed,
    expandProject,
    createProjectFromPicker,
    createProjectWithoutFolder,
    rebindProjectFolder,
    deleteProject,
    assignThreadToProject,
    unassignThread,
    getProjectOnlineState,
    openInFileManager,
  } = useProjectWorkspace();

  const liveWorkingIds = useSessionWorkIds();
  const [byAgent, setByAgent] = useState<Record<string, Session[]>>({});
  const [searchQuery, setSearchQuery] = useState("");
  const [settingsProject, setSettingsProject] = useState<ProjectSummary | null>(
    null,
  );
  const [webCreateOpen, setWebCreateOpen] = useState(false);
  const [webProjectName, setWebProjectName] = useState("");

  const agentKey = useMemo(
    () =>
      [...agents]
        .map((a) => a.agent_id)
        .sort()
        .join(","),
    [agents],
  );

  const agentNameMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const a of agents) {
      map[a.agent_id] = a.name;
    }
    return map;
  }, [agents]);

  const defaultChatAgentId = useMemo(() => {
    const assistant = agents.find((a) => a.agent_id.endsWith("-assistant"));
    if (assistant) return assistant.agent_id;
    if (activeAgentId && agents.some((a) => a.agent_id === activeAgentId)) {
      return activeAgentId;
    }
    return agents[0]?.agent_id ?? null;
  }, [activeAgentId, agents]);

  const fetchAgentThreads = useCallback(async (agentId: string) => {
    if (!agentId) return;
    try {
      const rows = await octopThreadsApi.list(agentId, SESSION_FETCH_LIMIT);
      const userThreads = rows.filter((r) => !isInternalSubagentThread(r));
      setByAgent((prev) => ({
        ...prev,
        [agentId]: sortSessions(userThreads.map(toSession)),
      }));
    } catch {
      /* ignore individual agent error */
    }
  }, []);

  useEffect(() => {
    const ids = agentKey.split(",").filter(Boolean);
    if (ids.length === 0) {
      setByAgent({});
      return;
    }
    void Promise.all(ids.map((id) => fetchAgentThreads(id)));
  }, [agentKey, fetchAgentThreads]);

  // Keep active agent live sessions synchronized (filtering internal subagent peer threads)
  useEffect(() => {
    if (!activeAgentId) return;
    if (activeSessions.length === 0) return;
    setByAgent((prev) => {
      const merged = new Map<string, Session>();
      for (const s of prev[activeAgentId] ?? []) merged.set(s.id, s);
      for (const s of activeSessions) {
        if (s.id.includes("~") || s.name.trim().startsWith("来自团队 ")) {
          continue;
        }
        merged.set(s.id, s);
      }
      return {
        ...prev,
        [activeAgentId]: sortSessions([...merged.values()]),
      };
    });
  }, [activeAgentId, activeSessions]);

  useEffect(() => {
    return onSessionEvent((event) => {
      if (event.kind === "sessionDeleted") {
        setByAgent((prev) => {
          const next: Record<string, Session[]> = {};
          for (const [aid, list] of Object.entries(prev)) {
            next[aid] = list.filter((s) => s.id !== event.sessionId);
          }
          return next;
        });
        return;
      }
      const target = event.agentId || activeAgentId;
      if (target) void fetchAgentThreads(target);
    });
  }, [activeAgentId, fetchAgentThreads]);

  useEffect(() => {
    return onStreamEvent((event) => {
      if (event.kind === "streamStart" || event.kind === "streamEnd") {
        if (activeAgentId) {
          void fetchAgentThreads(activeAgentId);
        }
      }
    });
  }, [activeAgentId, fetchAgentThreads]);

  // Ensure active thread's project stays expanded
  useEffect(() => {
    if (!activeId) return;
    const assigned = threadAssignments[activeId];
    if (assigned?.project_id) {
      expandProject(assigned.project_id);
    }
  }, [activeId, expandProject, threadAssignments]);

  // Aggregate unique sessions across all enabled agents (excluding empty unstarted placeholders)
  const allIndexedSessions = useMemo<IndexedSession[]>(() => {
    const dedup = new Map<string, IndexedSession>();
    for (const [agentId, list] of Object.entries(byAgent)) {
      for (const session of list) {
        if (
          session.id.includes("~") ||
          session.name.trim().startsWith("来自团队 ")
        ) {
          continue;
        }
        if (!session.hasActivity && session.id !== activeId) {
          continue;
        }
        if (!dedup.has(session.id)) {
          dedup.set(session.id, { session, agentId });
        }
      }
    }
    return [...dedup.values()].sort((a, b) => {
      if (Boolean(a.session.pinned) !== Boolean(b.session.pinned)) {
        return a.session.pinned ? -1 : 1;
      }
      const timeOf = (val: unknown): number => {
        if (typeof val === "number") return val;
        if (typeof val === "string") {
          const parsed = Date.parse(val);
          return Number.isFinite(parsed) ? parsed : 0;
        }
        return 0;
      };
      return timeOf(b.session.updatedAt) - timeOf(a.session.updatedAt);
    });
  }, [activeId, byAgent]);

  const query = searchQuery.trim().toLowerCase();

  const { sessionsByProject, standaloneChats } = useMemo(() => {
    const grouped: Record<string, IndexedSession[]> = {};
    for (const p of projects) grouped[p.project_id] = [];
    const chats: IndexedSession[] = [];

    for (const item of allIndexedSessions) {
      const assignment = threadAssignments[item.session.id];
      const pid = assignment?.project_id;
      if (pid && pid in grouped) {
        grouped[pid].push(item);
      } else {
        chats.push(item);
      }
    }
    return { sessionsByProject: grouped, standaloneChats: chats };
  }, [allIndexedSessions, projects, threadAssignments]);

  const filteredProjects = useMemo(() => {
    if (!query) return projects;
    return projects.filter((project) => {
      if (project.name.toLowerCase().includes(query)) return true;
      const list = sessionsByProject[project.project_id] ?? [];
      return list.some((i) => i.session.name.toLowerCase().includes(query));
    });
  }, [projects, query, sessionsByProject]);

  const filteredStandalone = useMemo(() => {
    if (!query) return standaloneChats;
    return standaloneChats.filter((i) =>
      i.session.name.toLowerCase().includes(query),
    );
  }, [query, standaloneChats]);

  const handleAddProject = useCallback(async () => {
    if (isDesktopApp || isLocalSidecar) {
      await createProjectFromPicker({ defaultAgentId: defaultChatAgentId });
      return;
    }
    setWebProjectName("");
    setWebCreateOpen(true);
  }, [
    createProjectFromPicker,
    defaultChatAgentId,
    isDesktopApp,
    isLocalSidecar,
  ]);

  const handleStartProjectChat = useCallback(
    (project: ProjectSummary) => {
      const targetAgent =
        (project.default_agent_id &&
        agents.some((a) => a.agent_id === project.default_agent_id)
          ? project.default_agent_id
          : null) ?? defaultChatAgentId;
      setDraftProjectId(
        project.project_id,
        project.bindings.length > 0 ? "local" : "cloud",
      );
      expandProject(project.project_id);
      if (targetAgent) {
        onNewChat(targetAgent);
      }
    },
    [agents, defaultChatAgentId, expandProject, onNewChat, setDraftProjectId],
  );

  const patchLocal = useCallback(
    (agentId: string, updater: (prev: Session[]) => Session[]) => {
      setByAgent((prev) => ({
        ...prev,
        [agentId]: sortSessions(updater(prev[agentId] ?? [])),
      }));
    },
    [],
  );

  const handleSessionRename = useCallback(
    (agentId: string, sessionId: string, name: string) => {
      const next = formatThreadTitle(name) || name.trim();
      if (!next) return;
      if (agentId === activeAgentId) {
        onRenameActive(sessionId, next);
      } else {
        void octopThreadsApi.rename(agentId, sessionId, next).catch(() => {});
      }
      patchLocal(agentId, (prev) =>
        prev.map((s) => (s.id === sessionId ? { ...s, name: next } : s)),
      );
    },
    [activeAgentId, onRenameActive, patchLocal],
  );

  const handleSessionPin = useCallback(
    (agentId: string, sessionId: string, pinned: boolean) => {
      if (agentId === activeAgentId) {
        onPinActive(sessionId, pinned);
      } else {
        void octopThreadsApi
          .patch(agentId, sessionId, { pinned })
          .catch(() => {});
      }
      patchLocal(agentId, (prev) =>
        prev.map((s) => (s.id === sessionId ? { ...s, pinned } : s)),
      );
    },
    [activeAgentId, onPinActive, patchLocal],
  );

  const handleSessionDelete = useCallback(
    async (agentId: string, sessionId: string, compact: boolean) => {
      if (agentId === activeAgentId) {
        const res = await onDeleteActive(sessionId, compact);
        if (res === true) {
          patchLocal(agentId, (prev) => prev.filter((s) => s.id !== sessionId));
        }
        return res;
      }
      const deleted = await deleteConversation(agentId, sessionId, compact, t);
      if (deleted === true) {
        patchLocal(agentId, (prev) => prev.filter((s) => s.id !== sessionId));
      }
      return deleted;
    },
    [activeAgentId, onDeleteActive, patchLocal, t],
  );

  const confirmDeleteProject = useCallback(
    (project: ProjectSummary) => {
      Modal.confirm({
        title: `删除项目「${project.name}」？`,
        content: "删除项目不会删除本机文件夹中的任何文件，原项目下的历史会话会自动移回「聊天」区保留。",
        okText: "删除",
        okType: "danger",
        cancelText: "取消",
        onOk: async () => {
          await deleteProject(project.project_id);
        },
      });
    },
    [deleteProject],
  );

  return (
    <div className={styles.root}>
      <div className={styles.toolbar}>
        <div className={styles.searchWrap}>
          <Search size={13} className={styles.searchIcon} strokeWidth={2} />
          <input
            type="search"
            className={styles.searchInput}
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={t("projects.searchPlaceholder", "搜索项目或会话...")}
            aria-label={t("projects.searchPlaceholder", "搜索项目或会话...")}
          />
        </div>
        {onSwitchToExpertsView ? (
          <Tooltip title="切换为按专家分组视图">
            <button
              type="button"
              className={styles.viewToggleBtn}
              onClick={onSwitchToExpertsView}
              aria-label="切换为按专家分组视图"
            >
              <GraduationCap size={14} strokeWidth={1.9} />
            </button>
          </Tooltip>
        ) : null}
      </div>

      <div className={styles.scrollArea}>
        {/* ── 左侧中部：项目文件夹各个分组的对话管理 ─────────────────── */}
        <div className={styles.projectsZone}>
          <div className={styles.sectionHeader}>
            <span className={styles.sectionTitle}>
              {t("projects.sectionTitle", "项目文件夹")}
              {projects.length > 0 ? (
                <span className={styles.sectionCount}>{projects.length}</span>
              ) : null}
            </span>
            <Tooltip
              title={
                isDesktopApp || isLocalSidecar
                  ? "选择本地文件夹添加项目分组"
                  : "创建项目文件夹分组"
              }
            >
              <button
                type="button"
                className={styles.sectionActionBtn}
                onClick={() => void handleAddProject()}
                aria-label="添加项目文件夹"
              >
                <Plus size={15} strokeWidth={2} />
              </button>
            </Tooltip>
          </div>

          <div className={styles.projectsScroll}>
            {filteredProjects.length === 0 ? (
              query ? (
                <div className={styles.emptyHint}>没有匹配的项目分组</div>
              ) : (
                <div className={styles.emptyProjectsBox}>
                  <span>按项目文件夹分组管理对话，点击即可动态切入对应会话。</span>
                  <button
                    type="button"
                    className={styles.emptyAddProjectBtn}
                    onClick={() => void handleAddProject()}
                  >
                    <FolderPlus size={14} />
                    <span>
                      {isDesktopApp || isLocalSidecar
                        ? "添加本地项目文件夹"
                        : "创建项目分组"}
                    </span>
                  </button>
                </div>
              )
            ) : (
              filteredProjects.map((project) => {
                const onlineState = getProjectOnlineState(project);
                const collapsed =
                  !query && collapsedProjects.has(project.project_id);
                const rawChildren = sessionsByProject[project.project_id] ?? [];
                const children = query
                  ? rawChildren.filter(
                      (c) =>
                        project.name.toLowerCase().includes(query) ||
                        c.session.name.toLowerCase().includes(query),
                    )
                  : rawChildren;
                const isDraftHere =
                  !activeId && draftProjectId === project.project_id;

                const projectMenuItems: MenuProps["items"] = [
                  ...(isDesktopApp && onlineState.isLocalThisDevice
                    ? [
                        {
                          key: "open-explorer",
                          label: "在资源管理器中打开",
                          icon: <FolderOpen size={14} />,
                          onClick: ({
                            domEvent,
                          }: {
                            domEvent: { stopPropagation(): void };
                          }) => {
                            domEvent.stopPropagation();
                            void openInFileManager(project.project_id);
                          },
                        },
                      ]
                    : []),
                  ...(isDesktopApp || isLocalSidecar
                    ? [
                        {
                          key: "rebind",
                          label: onlineState.localPath
                            ? "更改本地文件夹…"
                            : "绑定本地文件夹…",
                          icon: <FolderPlus size={14} />,
                          onClick: ({
                            domEvent,
                          }: {
                            domEvent: { stopPropagation(): void };
                          }) => {
                            domEvent.stopPropagation();
                            void rebindProjectFolder(project.project_id);
                          },
                        },
                      ]
                    : []),
                  {
                    key: "settings",
                    label: "项目设置 / 重命名",
                    icon: <Settings2 size={14} />,
                    onClick: ({ domEvent }) => {
                      domEvent.stopPropagation();
                      setSettingsProject(project);
                    },
                  },
                  { type: "divider" },
                  {
                    key: "delete",
                    label: "删除项目",
                    icon: <Trash2 size={14} />,
                    danger: true,
                    onClick: ({ domEvent }) => {
                      domEvent.stopPropagation();
                      confirmDeleteProject(project);
                    },
                  },
                ];

                return (
                  <div key={project.project_id} className={styles.projectBlock}>
                    <div
                      className={cx(
                        styles.projectRow,
                        isDraftHere && styles.projectRowDraft,
                      )}
                      onClick={() => toggleProjectCollapsed(project.project_id)}
                      title={
                        onlineState.localPath
                          ? `${project.name} · ${onlineState.localPath}`
                          : project.name
                      }
                    >
                      <ChevronRight
                        size={13}
                        strokeWidth={2}
                        className={cx(
                          styles.projectChevron,
                          !collapsed && styles.projectChevronOpen,
                        )}
                      />
                      <span className={styles.projectFolderIcon}>
                        {collapsed ? (
                          <Folder size={15} strokeWidth={1.9} />
                        ) : (
                          <FolderOpen size={15} strokeWidth={1.9} />
                        )}
                      </span>
                      <span className={styles.projectName}>{project.name}</span>
                      {rawChildren.length > 0 ? (
                        <span className={styles.projectCountBadge}>
                          {rawChildren.length}
                        </span>
                      ) : null}
                      <Tooltip
                        title={
                          onlineState.online
                            ? `本机已连接 · ${onlineState.localPath}`
                            : onlineState.localPath
                            ? `本机未连接 · ${onlineState.localPath}`
                            : "云端项目分组（可在桌面端绑定本机目录）"
                        }
                      >
                        <span
                          className={cx(
                            styles.statusDot,
                            onlineState.online
                              ? styles.statusDotOnline
                              : styles.statusDotOffline,
                          )}
                        />
                      </Tooltip>
                      <span className={styles.projectActions}>
                        <Tooltip title="在该项目分组新建对话">
                          <button
                            type="button"
                            className={styles.iconBtn}
                            aria-label="在该项目分组新建对话"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleStartProjectChat(project);
                            }}
                          >
                            <SquarePen size={13} strokeWidth={1.9} />
                          </button>
                        </Tooltip>
                        <Dropdown
                          menu={{ items: projectMenuItems }}
                          trigger={["click"]}
                          placement="bottomRight"
                        >
                          <button
                            type="button"
                            className={styles.iconBtn}
                            aria-label="项目操作"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <MoreHorizontal size={14} />
                          </button>
                        </Dropdown>
                      </span>
                    </div>

                    {!collapsed ? (
                      <div className={styles.projectChildren}>
                        {children.length === 0 ? (
                          <div className={styles.projectEmptySessions}>
                            暂无会话，点击右侧图标新建
                          </div>
                        ) : (
                          children.map((item) => {
                            const status = resolveSessionWorkStatus(
                              item.session,
                              liveWorkingIds,
                            );
                            return (
                              <ChatSessionRow
                                key={item.session.id}
                                item={item}
                                expertLabel={shortExpertLabel(
                                  agentNameMap[item.agentId],
                                )}
                                isActive={activeId === item.session.id}
                                workStatus={status}
                                currentProjectId={project.project_id}
                                projects={projects}
                                onSelect={() => {
                                  setDraftProjectId(null);
                                  onSelect(item.session.id, item.agentId);
                                }}
                                onRename={(name) =>
                                  handleSessionRename(
                                    item.agentId,
                                    item.session.id,
                                    name,
                                  )
                                }
                                onPin={(pinned) =>
                                  handleSessionPin(
                                    item.agentId,
                                    item.session.id,
                                    pinned,
                                  )
                                }
                                onFork={() => onFork(item.session.id, item.agentId)}
                                onShare={
                                  onShare
                                    ? () => onShare(item.session.id, item.agentId)
                                    : undefined
                                }
                                onDelete={(compact) =>
                                  handleSessionDelete(
                                    item.agentId,
                                    item.session.id,
                                    compact,
                                  )
                                }
                                onMoveToProject={(targetProjectId) =>
                                  void assignThreadToProject(
                                    item.session.id,
                                    targetProjectId,
                                    item.agentId,
                                  )
                                }
                                onRemoveFromProject={() =>
                                  void unassignThread(item.session.id)
                                }
                                forkDisabled={
                                  item.agentId === activeAgentId
                                    ? activeForkDisabled
                                    : false
                                }
                              />
                            );
                          })
                        )}
                      </div>
                    ) : null}
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* ── 左侧下方：历史聊天记录区（独立滚动，动态切入对应对话） ──── */}
        <div className={styles.historyZone}>
          <div className={styles.sectionHeader}>
            <span className={styles.sectionTitle}>
              {t("projects.chatsSectionTitle", "聊天记录")}
              {standaloneChats.length > 0 ? (
                <span className={styles.sectionCount}>
                  {standaloneChats.length}
                </span>
              ) : null}
            </span>
          </div>

          <div className={styles.historyScroll}>
            {filteredStandalone.length === 0 ? (
              <div className={styles.emptyHint}>
                <MessageSquare size={14} strokeWidth={1.6} />
                <span>
                  {query
                    ? t("chat.noSearchResults", "没有匹配的会话")
                    : t("projects.noStandaloneChats", "发起对话后，记录将保存在此处")}
                </span>
              </div>
            ) : (
              filteredStandalone.map((item) => {
                const status = resolveSessionWorkStatus(
                  item.session,
                  liveWorkingIds,
                );
                return (
                  <ChatSessionRow
                    key={item.session.id}
                    item={item}
                    expertLabel={shortExpertLabel(agentNameMap[item.agentId])}
                    isActive={activeId === item.session.id}
                    workStatus={status}
                    currentProjectId={null}
                    projects={projects}
                    onSelect={() => {
                      setDraftProjectId(null);
                      onSelect(item.session.id, item.agentId);
                    }}
                    onRename={(name) =>
                      handleSessionRename(item.agentId, item.session.id, name)
                    }
                    onPin={(pinned) =>
                      handleSessionPin(item.agentId, item.session.id, pinned)
                    }
                    onFork={() => onFork(item.session.id, item.agentId)}
                    onShare={
                      onShare
                        ? () => onShare(item.session.id, item.agentId)
                        : undefined
                    }
                    onDelete={(compact) =>
                      handleSessionDelete(item.agentId, item.session.id, compact)
                    }
                    onMoveToProject={(targetProjectId) =>
                      void assignThreadToProject(
                        item.session.id,
                        targetProjectId,
                        item.agentId,
                      )
                    }
                    onRemoveFromProject={() => {}}
                    forkDisabled={
                      item.agentId === activeAgentId ? activeForkDisabled : false
                    }
                  />
                );
              })
            )}
          </div>
        </div>
      </div>

      <ProjectSettingsModal
        project={settingsProject}
        agents={agents}
        onClose={() => setSettingsProject(null)}
      />

      <Modal
        open={webCreateOpen}
        title="新建项目空间"
        okText="创建"
        cancelText="取消"
        onCancel={() => setWebCreateOpen(false)}
        onOk={async () => {
          if (!webProjectName.trim()) return;
          await createProjectWithoutFolder(webProjectName, defaultChatAgentId);
          setWebCreateOpen(false);
        }}
        destroyOnClose
      >
        <p style={{ marginBottom: 10, color: "var(--fn-text-secondary)", fontSize: 13 }}>
          当前为浏览器模式，可先创建项目分组管理会话；打开 ZERON 薪莫愁桌面端后可一键绑定本机文件夹。
        </p>
        <Input
          autoFocus
          value={webProjectName}
          onChange={(e) => setWebProjectName(e.target.value)}
          placeholder="例如：薪资核算系统"
          onPressEnter={async () => {
            if (!webProjectName.trim()) return;
            await createProjectWithoutFolder(webProjectName, defaultChatAgentId);
            setWebCreateOpen(false);
          }}
        />
      </Modal>
    </div>
  );
}
