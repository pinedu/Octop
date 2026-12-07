import React, {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Spin, Tooltip } from "antd";
import {
  BookOpen,
  FileCheck2,
  FilePen,
  FolderOpen,
  GitBranch,
  Globe,
  Maximize2,
  PanelBottom,
  PanelRight,
  Puzzle,
  RefreshCw,
  Terminal as TerminalIcon,
  X,
} from "lucide-react";
import cx from "classnames";
import { useTranslation } from "react-i18next";
import BrowserWorkspace, {
  type PanelMode,
} from "@/components/BrowserWorkspace";
import type { DisplayEnvironment } from "@/api/types/browser";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { resolveBrowserProfile } from "@/utils/browserProfile";
import type { DockTab, DockTabId } from "@/pages/Chat/hooks/useChatDockPanel";
import { dockFileBasename } from "@/pages/Chat/utils/dockFilePath";
import { EMPTY_CHAT_SESSION_KEY, PENDING_THREAD_ID } from "@/pages/Chat/constants";
import WorkspaceDrawer from "@/pages/Agent/Workspace/components/WorkspaceDrawer";
import FilePanelContent from "@/pages/Chat/components/FilePanelContent";
import ChatGitPanel from "@/pages/Chat/components/ChatGitPanel";
import GitHistoryPanelContent from "@/pages/Chat/components/GitHistoryPanelContent";
import TurnDiffPanelContent from "@/pages/Chat/components/TurnDiffPanelContent";
import KnowledgeCitationPanelContent from "@/pages/Chat/components/KnowledgeCitationPanelContent";
import ChatDockToolUiContent from "@/pages/Chat/components/ChatDockToolUiContent";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import StudioFilesView from "./StudioFilesView";
import StudioDeliverablesView, {
  normalizeDeliverablePaths,
  type DeliverableInput,
} from "./StudioDeliverablesView";
import StudioLocalTerminal from "./StudioLocalTerminal";
import styles from "./index.module.less";

const TerminalPage = lazy(() => import("@/pages/Control/Terminal"));

export type StudioPrimaryTab = "files" | "deliverables" | "terminal" | "browser";

interface StudioDockProps {
  mode: PanelMode;
  onModeChange: (mode: PanelMode) => void;
  onClose: () => void;
  style?: React.CSSProperties;
  agentId: string;
  filePaths: DeliverableInput[];
  agentNameById?: Record<string, string>;
  openTabs: DockTab[];
  activeTabId: DockTabId | null;
  onSelectTab: (id: DockTabId) => void;
  onCloseTab: (id: DockTabId) => void;
  onOpenFile: (path: string, agentId?: string | null) => void;
  onOpenGitHistory?: () => void;
  browserEnvironment?: DisplayEnvironment;
  bridgeConnectionId?: string | null;
  threadId?: string | null;
  isStreamingTurn?: boolean;
  surfaceVisible?: boolean;
  primaryTab: StudioPrimaryTab;
  onPrimaryTabChange: (tab: StudioPrimaryTab) => void;
  showingSpecialTab: boolean;
  onShowSpecialTab: (show: boolean) => void;
}

const SPECIAL_TAB_KINDS = new Set<DockTab["kind"]>([
  "file",
  "knowledge",
  "turnDiff",
  "git",
  "gitHistory",
  "toolUi",
]);

function isDraftThread(threadId: string | null | undefined): boolean {
  return (
    !threadId ||
    threadId === EMPTY_CHAT_SESSION_KEY ||
    threadId === PENDING_THREAD_ID
  );
}

/**
 * View 2 unified right-hand Studio work panel:
 * 4 top tabs (文件 | 产物 | 终端 | 浏览器) + upstream special-tab compatibility +
 * bottom deliverable quick strip ("本轮产物" + "定位文件").
 */
export default function StudioDock({
  mode,
  onModeChange,
  onClose,
  style,
  agentId,
  filePaths,
  agentNameById,
  openTabs,
  activeTabId,
  onSelectTab,
  onCloseTab,
  onOpenFile,
  onOpenGitHistory,
  browserEnvironment = "desktop",
  bridgeConnectionId = null,
  threadId = null,
  isStreamingTurn = false,
  surfaceVisible = true,
  primaryTab,
  onPrimaryTabChange,
  showingSpecialTab,
  onShowSpecialTab,
}: StudioDockProps) {
  const { t } = useTranslation();
  const currentUser = useCurrentUser();
  const {
    isDesktopApp,
    draftProjectId,
    draftExecutionMode,
    getProjectById,
    getAssignmentForThread,
    getProjectOnlineState,
    openInFileManager,
  } = useProjectWorkspace();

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
  const useLocalProject = Boolean(
    activeProject &&
      activeProject.bindings.length > 0 &&
      executionMode === "local",
  );

  const [selectedLocalFile, setSelectedLocalFile] = useState<string | null>(null);
  const [terminalEngine, setTerminalEngine] = useState<"local" | "cloud">("local");

  // Keep-alive flags so browser & terminals don't lose state on tab switches
  const [browserMounted, setBrowserMounted] = useState(primaryTab === "browser");
  const [terminalMounted, setTerminalMounted] = useState(
    primaryTab === "terminal",
  );
  const [cloudWorkspaceMounted, setCloudWorkspaceMounted] = useState(
    primaryTab === "files" && !useLocalProject,
  );
  const browserRefreshRef = useRef<(() => void) | null>(null);
  const [fileActionsById, setFileActionsById] = useState<
    Record<string, ReactNode>
  >({});
  const [knowledgeActionsById, setKnowledgeActionsById] = useState<
    Record<string, ReactNode>
  >({});
  const fileActionsHandlersRef = useRef<
    Record<string, (actions: ReactNode | null) => void>
  >({});
  const knowledgeActionsHandlersRef = useRef<
    Record<string, (actions: ReactNode | null) => void>
  >({});

  useEffect(() => {
    const openFileIds = new Set(
      openTabs.filter((tab) => tab.kind === "file").map((tab) => tab.id),
    );
    const openKnowledgeIds = new Set(
      openTabs.filter((tab) => tab.kind === "knowledge").map((tab) => tab.id),
    );
    for (const id of Object.keys(fileActionsHandlersRef.current)) {
      if (!openFileIds.has(id)) {
        delete fileActionsHandlersRef.current[id];
      }
    }
    for (const id of Object.keys(knowledgeActionsHandlersRef.current)) {
      if (!openKnowledgeIds.has(id)) {
        delete knowledgeActionsHandlersRef.current[id];
      }
    }
    setFileActionsById((prev) => {
      let changed = false;
      const next: Record<string, ReactNode> = {};
      for (const id of Object.keys(prev)) {
        if (openFileIds.has(id)) {
          next[id] = prev[id];
        } else {
          changed = true;
        }
      }
      return changed ? next : prev;
    });
    setKnowledgeActionsById((prev) => {
      let changed = false;
      const next: Record<string, ReactNode> = {};
      for (const id of Object.keys(prev)) {
        if (openKnowledgeIds.has(id)) {
          next[id] = prev[id];
        } else {
          changed = true;
        }
      }
      return changed ? next : prev;
    });
  }, [openTabs]);

  useEffect(() => {
    if (primaryTab === "browser") setBrowserMounted(true);
    if (primaryTab === "terminal") setTerminalMounted(true);
    if (primaryTab === "files" && !useLocalProject) {
      setCloudWorkspaceMounted(true);
    }
  }, [primaryTab, useLocalProject]);

  // Reset selected file when switching projects
  useEffect(() => {
    setSelectedLocalFile(null);
  }, [activeProject?.project_id]);

  const specialTabs = useMemo(
    () => openTabs.filter((tab) => SPECIAL_TAB_KINDS.has(tab.kind)),
    [openTabs],
  );
  const activeSpecialTab = useMemo(() => {
    if (!showingSpecialTab || specialTabs.length === 0) return null;
    return (
      specialTabs.find((tab) => tab.id === activeTabId) ??
      specialTabs[specialTabs.length - 1] ??
      null
    );
  }, [activeTabId, showingSpecialTab, specialTabs]);

  const deliverables = useMemo(
    () => normalizeDeliverablePaths(filePaths),
    [filePaths],
  );

  const sessionId = bridgeConnectionId
    ? null
    : resolveBrowserProfile(currentUser?.id);

  const handleBrowserRefreshReady = useCallback((refresh: () => void) => {
    browserRefreshRef.current = refresh;
  }, []);

  const getFileActionsHandler = useCallback((tabId: string) => {
    const existing = fileActionsHandlersRef.current[tabId];
    if (existing) return existing;
    const handler = (actions: ReactNode | null) => {
      setFileActionsById((prev) => {
        if (actions == null) {
          if (!(tabId in prev)) return prev;
          const next = { ...prev };
          delete next[tabId];
          return next;
        }
        if (prev[tabId] === actions) return prev;
        return { ...prev, [tabId]: actions };
      });
    };
    fileActionsHandlersRef.current[tabId] = handler;
    return handler;
  }, []);

  const getKnowledgeActionsHandler = useCallback((tabId: string) => {
    const existing = knowledgeActionsHandlersRef.current[tabId];
    if (existing) return existing;
    const handler = (actions: ReactNode | null) => {
      setKnowledgeActionsById((prev) => {
        if (actions == null) {
          if (!(tabId in prev)) return prev;
          const next = { ...prev };
          delete next[tabId];
          return next;
        }
        if (prev[tabId] === actions) return prev;
        return { ...prev, [tabId]: actions };
      });
    };
    knowledgeActionsHandlersRef.current[tabId] = handler;
    return handler;
  }, []);

  const activeSpecialActions = useMemo(() => {
    if (activeSpecialTab?.kind === "file") {
      return fileActionsById[activeSpecialTab.id] ?? null;
    }
    if (activeSpecialTab?.kind === "knowledge") {
      return knowledgeActionsById[activeSpecialTab.id] ?? null;
    }
    return null;
  }, [activeSpecialTab, fileActionsById, knowledgeActionsById]);

  const handleSelectPrimary = (tab: StudioPrimaryTab) => {
    onShowSpecialTab(false);
    onPrimaryTabChange(tab);
  };

  const handlePreviewLocalFile = useCallback(
    (relPath: string) => {
      setSelectedLocalFile(relPath);
      onShowSpecialTab(false);
      onPrimaryTabChange("files");
    },
    [onPrimaryTabChange, onShowSpecialTab],
  );

  const handleCycleMode = () => {
    const next: PanelMode =
      mode === "right" ? "bottom" : mode === "bottom" ? "popup" : "right";
    onModeChange(next);
  };

  const useLocalTerminal =
    useLocalProject &&
    Boolean(activeProject) &&
    isDesktopApp &&
    terminalEngine === "local";

  const cloudTerminalVisible =
    surfaceVisible &&
    !activeSpecialTab &&
    primaryTab === "terminal" &&
    !useLocalTerminal;

  const firstDeliverable = deliverables[0] ?? null;

  return (
    <div
      className={cx(
        styles.studioShell,
        mode === "bottom" && styles.studioShellBottom,
        mode === "popup" && styles.studioShellPopup,
      )}
      style={mode === "popup" ? undefined : style}
    >
      {/* Top 4-tab Studio header (View 2 standard) */}
      <div className={styles.topBar}>
        <div className={styles.capabilityTabs} role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={!activeSpecialTab && primaryTab === "files"}
            className={cx(
              styles.capTab,
              !activeSpecialTab && primaryTab === "files" && styles.capTabActive,
            )}
            onClick={() => handleSelectPrimary("files")}
          >
            <FolderOpen size={14} strokeWidth={1.9} />
            <span>{t("studio.tabFiles", "文件")}</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={!activeSpecialTab && primaryTab === "deliverables"}
            className={cx(
              styles.capTab,
              !activeSpecialTab &&
                primaryTab === "deliverables" &&
                styles.capTabActive,
            )}
            onClick={() => handleSelectPrimary("deliverables")}
          >
            <FileCheck2 size={14} strokeWidth={1.9} />
            <span>{t("studio.tabDeliverables", "产物")}</span>
            {deliverables.length > 0 ? (
              <span className={styles.capBadge}>{deliverables.length}</span>
            ) : null}
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={!activeSpecialTab && primaryTab === "terminal"}
            className={cx(
              styles.capTab,
              !activeSpecialTab &&
                primaryTab === "terminal" &&
                styles.capTabActive,
            )}
            onClick={() => handleSelectPrimary("terminal")}
          >
            <TerminalIcon size={14} strokeWidth={1.9} />
            <span>{t("studio.tabTerminal", "终端")}</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={!activeSpecialTab && primaryTab === "browser"}
            className={cx(
              styles.capTab,
              !activeSpecialTab &&
                primaryTab === "browser" &&
                styles.capTabActive,
            )}
            onClick={() => handleSelectPrimary("browser")}
          >
            <Globe size={14} strokeWidth={1.9} />
            <span>{t("studio.tabBrowser", "浏览器")}</span>
          </button>
        </div>

        <div className={styles.topActions}>
          {!activeSpecialTab && primaryTab === "browser" ? (
            <Tooltip title={t("browserWorkspace.reconnect", "重连浏览器")}>
              <button
                type="button"
                className={styles.iconBtn}
                onClick={() => browserRefreshRef.current?.()}
                aria-label={t("browserWorkspace.reconnect", "重连浏览器")}
              >
                <RefreshCw size={14} />
              </button>
            </Tooltip>
          ) : null}

          <Tooltip
            title={
              mode === "right"
                ? "切换到底部停靠"
                : mode === "bottom"
                ? "切换为浮窗模式"
                : "切回右侧工作面板"
            }
          >
            <button
              type="button"
              className={styles.iconBtn}
              onClick={handleCycleMode}
              aria-label="切换工作面板停靠模式"
            >
              {mode === "right" ? (
                <PanelBottom size={14} />
              ) : mode === "bottom" ? (
                <Maximize2 size={14} />
              ) : (
                <PanelRight size={14} />
              )}
            </button>
          </Tooltip>

          <Tooltip title={t("common.close", "关闭")}>
            <button
              type="button"
              className={styles.iconBtn}
              onClick={onClose}
              aria-label={t("common.close", "关闭")}
            >
              <X size={15} />
            </button>
          </Tooltip>
        </div>
      </div>

      {/* Optional compact strip for upstream special tabs (knowledge citation / diff / git / plugin UI / cloud file) */}
      {specialTabs.length > 0 ? (
        <div className={styles.subToolbar}>
          <div className={styles.subToolGroup} style={{ flexWrap: "wrap" }}>
            {specialTabs.map((tab) => {
              const selected = activeSpecialTab?.id === tab.id;
              const label =
                tab.kind === "knowledge"
                  ? tab.citation.filename || t("chat.citationPreview", "引用预览")
                  : tab.kind === "turnDiff"
                  ? dockFileBasename(tab.displayPath)
                  : tab.kind === "git"
                  ? t("git.title", "Git 变更")
                  : tab.kind === "gitHistory"
                  ? t("git.history.title", "提交历史")
                  : tab.kind === "toolUi"
                  ? tab.title ?? tab.toolName ?? "工具视图"
                  : tab.kind === "file"
                  ? dockFileBasename(tab.path)
                  : "";
              const icon =
                tab.kind === "knowledge" ? (
                  <BookOpen size={12} />
                ) : tab.kind === "git" ||
                  tab.kind === "gitHistory" ||
                  tab.kind === "turnDiff" ? (
                  <GitBranch size={12} />
                ) : tab.kind === "toolUi" ? (
                  <Puzzle size={12} />
                ) : (
                  <FilePen size={12} />
                );
              return (
                <span
                  key={tab.id}
                  className={cx(
                    styles.subToolBtn,
                    selected && styles.subToolBtnActive,
                  )}
                  style={{ gap: 4 }}
                >
                  <button
                    type="button"
                    style={{
                      border: "none",
                      background: "transparent",
                      color: "inherit",
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      padding: 0,
                      cursor: "pointer",
                      font: "inherit",
                    }}
                    onClick={() => {
                      onSelectTab(tab.id);
                      onShowSpecialTab(true);
                    }}
                  >
                    {icon}
                    <span>{label}</span>
                  </button>
                  <button
                    type="button"
                    style={{
                      border: "none",
                      background: "transparent",
                      color: "inherit",
                      display: "inline-flex",
                      padding: 0,
                      cursor: "pointer",
                      opacity: 0.7,
                    }}
                    aria-label="关闭标签"
                    onClick={(e) => {
                      e.stopPropagation();
                      onCloseTab(tab.id);
                      if (specialTabs.length <= 1) {
                        onShowSpecialTab(false);
                      }
                    }}
                  >
                    <X size={11} />
                  </button>
                </span>
              );
            })}
          </div>
          {activeSpecialActions ? (
            <div className={styles.subToolGroup}>{activeSpecialActions}</div>
          ) : null}
        </div>
      ) : null}

      {/* Main Studio Body */}
      <div className={styles.body}>
        {/* 1. Files Pane */}
        <div
          style={{
            display:
              !activeSpecialTab && primaryTab === "files" ? "flex" : "none",
            flexDirection: "column",
            flex: 1,
            minHeight: 0,
          }}
        >
          {useLocalProject && activeProject ? (
            <StudioFilesView
              project={activeProject}
              selectedFilePath={selectedLocalFile}
              onSelectFilePath={setSelectedLocalFile}
            />
          ) : cloudWorkspaceMounted && agentId ? (
            <WorkspaceDrawer
              agentId={agentId}
              open
              onClose={onClose}
              embedded
            />
          ) : (
            <div className={styles.emptyPane}>
              <FolderOpen size={28} strokeWidth={1.5} />
              <div>当前未选择本机项目文件夹</div>
              <div style={{ fontSize: 11.5 }}>
                可在左侧「项目」或输入框左下方绑定本机文件夹，在此实时浏览与编辑。
              </div>
            </div>
          )}
        </div>

        {/* 2. Deliverables Pane */}
        <div
          style={{
            display:
              !activeSpecialTab && primaryTab === "deliverables"
                ? "flex"
                : "none",
            flexDirection: "column",
            flex: 1,
            minHeight: 0,
          }}
        >
          <StudioDeliverablesView
            project={activeProject}
            executionMode={executionMode}
            agentId={agentId}
            filePaths={filePaths}
            agentNameById={agentNameById}
            onPreviewLocalFile={handlePreviewLocalFile}
            onOpenUpstreamFile={(p, targetAgent) => {
              onOpenFile(p, targetAgent);
              onShowSpecialTab(true);
            }}
          />
        </div>

        {/* 3. Terminal Pane (Local Project Terminal or Upstream Remote Terminal) */}
        {terminalMounted ? (
          <div
            style={{
              display:
                !activeSpecialTab && primaryTab === "terminal"
                  ? "flex"
                  : "none",
              flexDirection: "column",
              flex: 1,
              minHeight: 0,
            }}
          >
            {useLocalProject && isDesktopApp ? (
              <div
                className={styles.subToolbar}
                style={{ paddingTop: 5, paddingBottom: 5 }}
              >
                <div className={styles.subToolGroup}>
                  <button
                    type="button"
                    className={cx(
                      styles.subToolBtn,
                      terminalEngine === "local" && styles.subToolBtnActive,
                    )}
                    onClick={() => setTerminalEngine("local")}
                  >
                    本机项目终端
                  </button>
                  <button
                    type="button"
                    className={cx(
                      styles.subToolBtn,
                      terminalEngine === "cloud" && styles.subToolBtnActive,
                    )}
                    onClick={() => setTerminalEngine("cloud")}
                  >
                    云端终端
                  </button>
                </div>
              </div>
            ) : null}

            {useLocalTerminal && activeProject ? (
              <StudioLocalTerminal project={activeProject} />
            ) : (
              <div style={{ flex: 1, minHeight: 0, display: "flex" }}>
                <Suspense
                  fallback={
                    <div className={styles.emptyPane}>
                      <Spin size="small" />
                    </div>
                  }
                >
                  <TerminalPage embedded isVisible={cloudTerminalVisible} />
                </Suspense>
              </div>
            )}
          </div>
        ) : null}

        {/* 4. Browser Pane (Upstream BrowserWorkspace with live viewport & takeover) */}
        {browserMounted ? (
          <div
            style={{
              display:
                !activeSpecialTab && primaryTab === "browser" ? "flex" : "none",
              flexDirection: "column",
              flex: 1,
              minHeight: 0,
            }}
          >
            <BrowserWorkspace
              sessionId={sessionId}
              environment={browserEnvironment}
              bridgeConnectionId={bridgeConnectionId}
              hideHeaderRefresh
              style={{ flex: 1, minHeight: 0 }}
              onRefreshReady={handleBrowserRefreshReady}
            />
          </div>
        ) : null}

        {/* 5. Upstream Special Tabs (Knowledge Citation / Turn Diff / Git / Cloud File / Tool UI) */}
        {specialTabs.map((tab) => {
          const isActive = activeSpecialTab?.id === tab.id;
          return (
            <div
              key={tab.id}
              style={{
                display: isActive ? "flex" : "none",
                flexDirection: "column",
                flex: 1,
                minHeight: 0,
              }}
            >
              {tab.kind === "file" ? (
                <FilePanelContent
                  agentId={tab.agentId || agentId}
                  filePath={tab.path}
                  onActionsChange={getFileActionsHandler(tab.id)}
                />
              ) : tab.kind === "turnDiff" ? (
                <TurnDiffPanelContent
                  agentId={tab.agentId}
                  threadId={tab.threadId}
                  messageId={tab.messageId}
                  path={tab.path}
                  displayPath={tab.displayPath}
                />
              ) : tab.kind === "knowledge" ? (
                <KnowledgeCitationPanelContent
                  citation={tab.citation}
                  onActionsChange={getKnowledgeActionsHandler(tab.id)}
                />
              ) : tab.kind === "git" ? (
                <ChatGitPanel
                  agentId={agentId}
                  streaming={!!isStreamingTurn}
                  focusPath={tab.focusPath ?? null}
                  focusSeq={tab.focusSeq ?? 0}
                  onOpenFile={(path) => {
                    onOpenFile(path, agentId);
                    onShowSpecialTab(true);
                  }}
                  onOpenHistory={onOpenGitHistory}
                />
              ) : tab.kind === "gitHistory" ? (
                <GitHistoryPanelContent agentId={agentId} />
              ) : tab.kind === "toolUi" ? (
                <ChatDockToolUiContent
                  threadId={threadId}
                  callId={tab.callId}
                  agentId={agentId}
                  isStreamingTurn={isStreamingTurn}
                />
              ) : null}
            </div>
          );
        })}
      </div>

      {/* View 2 Bottom Deliverable Quick Strip ("本轮产物: ... · 定位文件") */}
      {deliverables.length > 0 ? (
        <div className={styles.bottomStrip}>
          <div className={styles.bottomStripFiles}>
            <span style={{ color: "var(--fn-text-tertiary)", flexShrink: 0 }}>
              {t("studio.bottomDeliverablesPrefix", "本轮产物:")}
            </span>
            {deliverables.slice(0, 3).map((item, idx) => (
              <React.Fragment key={item.path}>
                {idx > 0 ? (
                  <span style={{ color: "var(--fn-text-tertiary)" }}>·</span>
                ) : null}
                <button
                  type="button"
                  className={styles.bottomFileLink}
                  title={item.path}
                  onClick={() => {
                    if (useLocalProject && onlineState.online) {
                      handlePreviewLocalFile(item.path);
                    } else {
                      onOpenFile(item.path, item.agentId || agentId);
                      onShowSpecialTab(true);
                    }
                  }}
                >
                  {dockFileBasename(item.path)}
                </button>
              </React.Fragment>
            ))}
            {deliverables.length > 3 ? (
              <span style={{ color: "var(--fn-text-tertiary)", flexShrink: 0 }}>
                +{deliverables.length - 3}
              </span>
            ) : null}
          </div>

          <button
            type="button"
            className={styles.subToolBtn}
            onClick={() => {
              if (
                useLocalProject &&
                activeProject &&
                isDesktopApp &&
                onlineState.online &&
                firstDeliverable
              ) {
                void openInFileManager(
                  activeProject.project_id,
                  firstDeliverable.path,
                );
              } else {
                handleSelectPrimary("deliverables");
              }
            }}
          >
            <FolderOpen size={12} />
            <span>{t("studio.locateFile", "定位文件")}</span>
          </button>
        </div>
      ) : null}
    </div>
  );
}
