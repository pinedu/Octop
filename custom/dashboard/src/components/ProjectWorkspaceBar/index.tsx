import { useMemo, useRef, useState } from "react";
import { Input, Modal, Popover } from "antd";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Folder,
  FolderOpen,
  FolderPlus,
  FolderX,
  GraduationCap,
  Search,
  ShieldAlert,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import cx from "classnames";
import { useNavigate } from "react-router-dom";
import { useAgent } from "@/context/AgentContext";
import { EMPTY_CHAT_SESSION_KEY, PENDING_THREAD_ID } from "@/pages/Chat/constants";
import type { HitlSessionPolicy } from "@/pages/Chat/utils/hitlSessionPolicy";
import { message } from "@/utils/antdMessage";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import {
  findDefaultGeneralAssistant,
  isDefaultGeneralAssistant,
} from "@custom/utils/teamMemberGuard";
import styles from "./index.module.less";

export const OPEN_STUDIO_DOCK_EVENT = "zeron:studio-dock:open";

export function emitOpenStudioDock(
  tab?: "files" | "deliverables" | "terminal" | "browser",
) {
  window.dispatchEvent(
    new CustomEvent(OPEN_STUDIO_DOCK_EVENT, { detail: { tab } }),
  );
}

interface ProjectWorkspaceBarProps {
  agentId: string | null | undefined;
  threadId: string | null | undefined;
  hitlPolicy?: HitlSessionPolicy;
  onHitlPolicyChange?: (policy: HitlSessionPolicy) => void;
  lockThreadSettings?: boolean;
}

function isDraftThread(threadId: string | null | undefined): boolean {
  return (
    !threadId ||
    threadId === EMPTY_CHAT_SESSION_KEY ||
    threadId === PENDING_THREAD_ID
  );
}

export default function ProjectWorkspaceBar({
  agentId,
  threadId,
  hitlPolicy,
  onHitlPolicyChange,
  lockThreadSettings = false,
}: ProjectWorkspaceBarProps) {
  const navigate = useNavigate();
  const { agents, setActiveAgent } = useAgent();
  const {
    isDesktopApp,
    isLocalSidecar,
    projects,
    draftProjectId,
    setDraftProjectId,
    draftExecutionMode,
    setDraftExecutionMode,
    getProjectById,
    getAssignmentForThread,
    getProjectOnlineState,
    createProjectFromPicker,
    createProjectWithoutFolder,
    rebindProjectFolder,
    assignThreadToProject,
    unassignThread,
    setThreadExecutionMode,
  } = useProjectWorkspace();

  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const [policyMenuOpen, setPolicyMenuOpen] = useState(false);
  const [groupSearch, setGroupSearch] = useState("");
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [newGroupName, setNewGroupName] = useState("");
  const [creatingGroup, setCreatingGroup] = useState(false);
  const webFolderInputRef = useRef<HTMLInputElement | null>(null);

  const isDraft = isDraftThread(threadId);
  const assignment = !isDraft ? getAssignmentForThread(threadId) : null;
  const activeProject = isDraft
    ? getProjectById(draftProjectId)
    : assignment
    ? getProjectById(assignment.project_id)
    : null;

  const executionMode = isDraft
    ? draftExecutionMode
    : assignment?.execution_mode ?? "local";
  const onlineState = getProjectOnlineState(activeProject);
  const hasDesktopBinding = Boolean(activeProject?.bindings?.length);
  const needsLocal =
    Boolean(activeProject) && hasDesktopBinding && executionMode === "local";
  const isOfflineBlocked = needsLocal && !onlineState.online;

  const activeAgent = useMemo(
    () => agents.find((a) => a.agent_id === agentId) ?? null,
    [agentId, agents],
  );
  const defaultAssistant = useMemo(
    () => findDefaultGeneralAssistant(agents),
    [agents],
  );
  const showExplicitExpertPill = Boolean(
    activeAgent && !isDefaultGeneralAssistant(activeAgent),
  );

  const filteredProjects = useMemo(() => {
    const q = groupSearch.trim().toLowerCase();
    if (!q) return projects;
    return projects.filter((p) => p.name.toLowerCase().includes(q));
  }, [groupSearch, projects]);

  const applyCreatedOrPickedProject = async (
    projectId: string,
    mode: "local" | "cloud",
  ) => {
    if (isDraft) {
      setDraftProjectId(projectId, mode);
    } else if (threadId && agentId) {
      await assignThreadToProject(threadId, projectId, agentId, mode);
    }
  };

  const handleSelectProject = async (projectId: string) => {
    setProjectMenuOpen(false);
    setGroupSearch("");
    const chosen = getProjectById(projectId);
    const mode = chosen?.bindings?.length ? "local" : "cloud";
    await applyCreatedOrPickedProject(projectId, mode);
  };

  const handleConfirmCreateGroup = async () => {
    const trimmed = newGroupName.trim();
    if (!trimmed) return;
    setCreatingGroup(true);
    try {
      const created = await createProjectWithoutFolder(trimmed, null);
      if (created) {
        setCreateModalOpen(false);
        setNewGroupName("");
        await applyCreatedOrPickedProject(created.project_id, "cloud");
      }
    } finally {
      setCreatingGroup(false);
    }
  };

  const handlePickLocalFolder = async () => {
    setProjectMenuOpen(false);
    setGroupSearch("");
    if (isDesktopApp || isLocalSidecar) {
      const created = await createProjectFromPicker({ defaultAgentId: null });
      if (created) {
        await applyCreatedOrPickedProject(created.project_id, "local");
      }
      return;
    }

    const win = window as Window & {
      showDirectoryPicker?: () => Promise<{ name?: string }>;
    };
    if (typeof win.showDirectoryPicker === "function") {
      try {
        const handle = await win.showDirectoryPicker();
        const folderName = (handle?.name || "").trim();
        if (folderName) {
          const existing = projects.find((p) => p.name === folderName);
          if (existing) {
            const existingOnline = getProjectOnlineState(existing).online;
            await applyCreatedOrPickedProject(
              existing.project_id,
              existing.bindings.length > 0 && existingOnline ? "local" : "cloud",
            );
            if (!existingOnline) {
              message.info(
                `浏览器无法直接挂载本机目录，已按云端分组「${existing.name}」继续；如需读写本机文件请使用桌面端。`,
              );
            }
          } else {
            const created = await createProjectWithoutFolder(folderName, null);
            if (created) {
              await applyCreatedOrPickedProject(created.project_id, "cloud");
              message.info(
                `浏览器无法直接挂载本机目录，已创建云端分组「${created.name}」；如需读写本机文件请使用桌面端。`,
              );
            }
          }
        }
        return;
      } catch {
        // User cancelled directory picker
        return;
      }
    }

    webFolderInputRef.current?.click();
  };

  const handleWebFolderSelected = async (
    e: React.ChangeEvent<HTMLInputElement>,
  ) => {
    const files = e.target.files;
    if (!files || files.length === 0) return;
    const rel =
      (files[0] as File & { webkitRelativePath?: string }).webkitRelativePath ||
      "";
    const folderName = rel.split("/")[0]?.trim() || "";
    e.target.value = "";
    if (!folderName) return;
    const existing = projects.find((p) => p.name === folderName);
    if (existing) {
      const existingOnline = getProjectOnlineState(existing).online;
      await applyCreatedOrPickedProject(
        existing.project_id,
        existing.bindings.length > 0 && existingOnline ? "local" : "cloud",
      );
      if (!existingOnline) {
        message.info(
          `浏览器无法直接挂载本机目录，已按云端分组「${existing.name}」继续；如需读写本机文件请使用桌面端。`,
        );
      }
      return;
    }
    const created = await createProjectWithoutFolder(folderName, null);
    if (created) {
      await applyCreatedOrPickedProject(created.project_id, "cloud");
      message.info(
        `浏览器无法直接挂载本机目录，已创建云端分组「${created.name}」；如需读写本机文件请使用桌面端。`,
      );
    }
  };

  const handleUnbindProject = async () => {
    setProjectMenuOpen(false);
    setGroupSearch("");
    if (isDraft) {
      setDraftProjectId(null);
      return;
    }
    if (threadId) {
      await unassignThread(threadId);
    }
  };

  const handleClearExpertSelection = () => {
    if (!defaultAssistant) return;
    setActiveAgent(defaultAssistant.agent_id);
    navigate("/chat", { replace: true });
  };

  const groupPopoverContent = (
    <div className={styles.groupMenu}>
      <div className={styles.searchWrap}>
        <Search size={14} style={{ flexShrink: 0 }} />
        <input
          className={styles.searchInput}
          value={groupSearch}
          onChange={(e) => setGroupSearch(e.target.value)}
          placeholder="搜索分组"
        />
      </div>

      <div className={styles.groupList}>
        {filteredProjects.length > 0 ? (
          filteredProjects.map((proj) => {
            const selected = activeProject?.project_id === proj.project_id;
            return (
              <button
                key={proj.project_id}
                type="button"
                className={cx(
                  styles.groupItem,
                  selected && styles.groupItemSelected,
                )}
                onClick={() => void handleSelectProject(proj.project_id)}
              >
                <Folder size={16} strokeWidth={1.8} className={styles.groupItemIcon} />
                <span className={styles.groupItemLabel}>{proj.name}</span>
                {selected ? (
                  <Check
                    size={16}
                    strokeWidth={2.2}
                    style={{ color: "#10b981", flexShrink: 0 }}
                  />
                ) : null}
              </button>
            );
          })
        ) : (
          <div className={styles.groupEmpty}>
            {projects.length === 0 ? "暂无分组，可点击下方新建" : "无匹配分组"}
          </div>
        )}
      </div>

      <div className={styles.divider} />

      <button
        type="button"
        className={styles.groupItem}
        onClick={() => {
          setProjectMenuOpen(false);
          setNewGroupName("");
          setCreateModalOpen(true);
        }}
      >
        <FolderPlus size={16} strokeWidth={1.8} className={styles.groupItemIcon} />
        <span className={styles.groupItemLabel}>新建分组</span>
      </button>

      <button
        type="button"
        className={styles.groupItem}
        onClick={() => void handlePickLocalFolder()}
      >
        <FolderOpen size={16} strokeWidth={1.8} className={styles.groupItemIcon} />
        <span className={styles.groupItemLabel}>选择本地文件夹</span>
      </button>

      <button
        type="button"
        className={cx(styles.groupItem, !activeProject && styles.groupItemSelected)}
        onClick={() => void handleUnbindProject()}
      >
        <FolderX size={16} strokeWidth={1.8} className={styles.groupItemIcon} />
        <span className={styles.groupItemLabel}>不使用分组</span>
        {!activeProject ? (
          <Check
            size={16}
            strokeWidth={2.2}
            style={{ color: "#10b981", flexShrink: 0 }}
          />
        ) : null}
      </button>
    </div>
  );

  const allowAllAccess = hitlPolicy?.mode === "allow_all";

  const policyPopoverContent = onHitlPolicyChange ? (
    <div className={styles.policyMenu}>
      <button
        type="button"
        className={cx(
          styles.policyOption,
          !allowAllAccess && styles.policyOptionActive,
        )}
        onClick={() => {
          onHitlPolicyChange({ mode: "ask" });
          setPolicyMenuOpen(false);
        }}
      >
        <div className={styles.policyOptionHead}>
          <span className={styles.policyOptionTitle}>
            <ShieldCheck size={15} style={{ color: "#10b981" }} />
            <span>敏感操作前确认</span>
          </span>
          {!allowAllAccess ? (
            <Check size={15} style={{ color: "#10b981" }} />
          ) : null}
        </div>
        <div className={styles.policyOptionDesc}>
          涉及写文件或高风险执行前征求您的确认
        </div>
      </button>

      <button
        type="button"
        className={cx(
          styles.policyOption,
          allowAllAccess && styles.policyOptionActive,
        )}
        onClick={() => {
          onHitlPolicyChange({ mode: "allow_all" });
          setPolicyMenuOpen(false);
        }}
      >
        <div className={styles.policyOptionHead}>
          <span className={styles.policyOptionTitle} style={{ color: "#dc4c42" }}>
            <ShieldAlert size={15} />
            <span>允许完全访问</span>
          </span>
          {allowAllAccess ? (
            <Check size={15} style={{ color: "#10b981" }} />
          ) : null}
        </div>
        <div className={styles.policyOptionDesc}>
          允许智能体自主调用工具与读写工作区文件
        </div>
      </button>
    </div>
  ) : null;

  return (
    <div className={styles.tray}>
      <div className={styles.trayLeft}>
        <Popover
          trigger="click"
          placement="topLeft"
          arrow={false}
          open={projectMenuOpen}
          onOpenChange={(open) => {
            setProjectMenuOpen(open);
            if (!open) setGroupSearch("");
          }}
          overlayClassName={styles.groupPopoverOverlay}
          content={groupPopoverContent}
        >
          <button
            type="button"
            className={cx(
              styles.trayTrigger,
              projectMenuOpen && styles.trayTriggerOpen,
            )}
            data-testid="workbuddy-group-trigger"
          >
            <Folder size={14} strokeWidth={1.85} style={{ flexShrink: 0 }} />
            <span className={styles.trayTriggerLabel}>
              {activeProject ? activeProject.name : "不使用分组"}
            </span>
            {projectMenuOpen ? (
              <ChevronUp size={13} className={styles.chevron} />
            ) : (
              <ChevronDown size={13} className={styles.chevron} />
            )}
          </button>
        </Popover>

        {onHitlPolicyChange ? (
          <Popover
            trigger="click"
            placement="topLeft"
            arrow={false}
            open={lockThreadSettings ? false : policyMenuOpen}
            onOpenChange={lockThreadSettings ? undefined : setPolicyMenuOpen}
            overlayClassName={styles.groupPopoverOverlay}
            content={policyPopoverContent}
          >
            <button
              type="button"
              disabled={lockThreadSettings}
              className={cx(
                styles.trayTrigger,
                allowAllAccess && styles.trayTriggerAllowAll,
                policyMenuOpen && styles.trayTriggerOpen,
              )}
              data-testid="workbuddy-access-trigger"
            >
              {allowAllAccess ? (
                <ShieldAlert size={14} strokeWidth={1.9} style={{ flexShrink: 0 }} />
              ) : (
                <ShieldCheck size={14} strokeWidth={1.9} style={{ flexShrink: 0 }} />
              )}
              <span className={styles.trayTriggerLabel}>
                {allowAllAccess ? "允许完全访问" : "敏感操作前确认"}
              </span>
              {policyMenuOpen ? (
                <ChevronUp size={13} className={styles.chevron} />
              ) : (
                <ChevronDown size={13} className={styles.chevron} />
              )}
            </button>
          </Popover>
        ) : null}

        {showExplicitExpertPill && activeAgent ? (
          <span className={styles.expertContextPill}>
            {activeAgent.kind === "team" ? (
              <Users size={12} style={{ flexShrink: 0 }} />
            ) : (
              <GraduationCap size={12} style={{ flexShrink: 0 }} />
            )}
            <span className={styles.trayTriggerLabel}>{activeAgent.name}</span>
            {isDraft && defaultAssistant ? (
              <button
                type="button"
                className={styles.expertContextClose}
                title="退出专家模式，回到默认对话"
                onClick={handleClearExpertSelection}
              >
                <X size={11} />
              </button>
            ) : null}
          </span>
        ) : null}

        {isOfflineBlocked && activeProject ? (
          <span className={styles.offlineBanner}>
            <span>本机目录离线</span>
            {isDesktopApp || isLocalSidecar ? (
              <button
                type="button"
                className={styles.offlineAction}
                onClick={() => void rebindProjectFolder(activeProject.project_id)}
              >
                重新绑定
              </button>
            ) : null}
            <button
              type="button"
              className={styles.offlineAction}
              onClick={() => {
                if (isDraft) {
                  setDraftExecutionMode("cloud");
                } else if (threadId) {
                  void setThreadExecutionMode(threadId, "cloud");
                }
              }}
            >
              切云端继续聊
            </button>
          </span>
        ) : null}
      </div>

      <input
        ref={webFolderInputRef}
        type="file"
        style={{ display: "none" }}
        // @ts-expect-error webkitdirectory is standard across modern Chromium/WebKit browsers
        webkitdirectory=""
        directory=""
        onChange={(e) => void handleWebFolderSelected(e)}
      />

      <Modal
        title="新建分组"
        open={createModalOpen}
        confirmLoading={creatingGroup}
        okText="创建"
        cancelText="取消"
        onOk={() => void handleConfirmCreateGroup()}
        onCancel={() => {
          setCreateModalOpen(false);
          setNewGroupName("");
        }}
        destroyOnHidden
      >
        <Input
          autoFocus
          value={newGroupName}
          onChange={(e) => setNewGroupName(e.target.value)}
          onPressEnter={() => void handleConfirmCreateGroup()}
          placeholder="请输入分组名称，例如：人社厅平台"
          maxLength={60}
        />
      </Modal>
    </div>
  );
}
