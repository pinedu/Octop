import { useEffect, useRef, useState } from "react";
import cx from "classnames";
import type { PanelMode } from "@/components/BrowserWorkspace";
import type { DisplayEnvironment } from "@/api/types/browser";
import type { DockTab, DockTabId } from "@/pages/Chat/hooks/useChatDockPanel";
import type { ChatDockAddTabHandlers } from "@/pages/Chat/components/ChatDockPanel";
import styles from "@/pages/Chat/index.module.less";
import { OPEN_STUDIO_DOCK_EVENT } from "@custom/components/ProjectWorkspaceBar";
import StudioDock, {
  type StudioPrimaryTab,
} from "@custom/components/StudioDock/StudioDock";

interface ChatDockPanelsProps {
  isMobile: boolean;
  dockOpen: boolean;
  dockMode: PanelMode;
  isResizing: boolean;
  panelSizes: { rightWidth: number; bottomHeight: number };
  agentId: string;
  filePaths: Array<string | { path: string; agentId?: string }>;
  agentNameById?: Record<string, string>;
  openTabs: DockTab[];
  activeTabId: DockTabId | null;
  onSelectTab: (id: DockTabId) => void;
  onCloseTab: (id: DockTabId) => void;
  onOpenFile: (path: string, agentId?: string | null) => void;
  onOpenGitHistory?: () => void;
  browserEnvironment: DisplayEnvironment;
  bridgeConnectionId?: string | null;
  threadId?: string | null;
  isStreamingTurn?: boolean;
  onModeChange: (mode: PanelMode) => void;
  onClose: () => void;
  onResizeStart: (
    e: React.PointerEvent,
    direction: "horizontal" | "vertical",
  ) => void;
  addTab?: ChatDockAddTabHandlers;
}

const SPECIAL_KINDS = new Set<DockTab["kind"]>([
  "file",
  "knowledge",
  "turnDiff",
  "git",
  "gitHistory",
  "toolUi",
]);

/**
 * Shadow override of upstream `ChatDockPanels`:
 * Strictly synchronized with upstream `dockOpen` so the single top-right icon
 * (`ChatSidePanelToggle`) expands on first click and collapses on second click
 * without any duplicate button or state drift.
 */
export default function ChatDockPanels({
  isMobile,
  dockOpen,
  dockMode,
  isResizing,
  panelSizes,
  agentId,
  filePaths,
  agentNameById,
  openTabs,
  activeTabId,
  onSelectTab,
  onCloseTab,
  onOpenFile,
  onOpenGitHistory,
  browserEnvironment,
  bridgeConnectionId = null,
  threadId = null,
  isStreamingTurn = false,
  onModeChange,
  onClose,
  onResizeStart,
  addTab,
}: ChatDockPanelsProps) {
  const [everOpened, setEverOpened] = useState(false);
  const [primaryTab, setPrimaryTab] = useState<StudioPrimaryTab>("files");
  const [showingSpecialTab, setShowingSpecialTab] = useState(false);
  const prevActiveTabIdRef = useRef<DockTabId | null>(activeTabId);
  const pendingEventTabRef = useRef<StudioPrimaryTab | null>(null);

  useEffect(() => {
    if (dockOpen) {
      setEverOpened(true);
    }
  }, [dockOpen]);

  // Listen for programmatic open/toggle events from ProjectWorkspaceBar / project badge
  useEffect(() => {
    const onOpenEvent = (event: Event) => {
      const detail = (event as CustomEvent<{ tab?: StudioPrimaryTab }>).detail;
      setEverOpened(true);
      if (detail?.tab) {
        pendingEventTabRef.current = detail.tab;
        setPrimaryTab(detail.tab);
        setShowingSpecialTab(false);
        if (!dockOpen) {
          addTab?.onOpenWorkspace?.();
        }
      } else if (dockOpen) {
        onClose();
      } else {
        addTab?.onOpenWorkspace?.();
      }
    };
    window.addEventListener(OPEN_STUDIO_DOCK_EVENT, onOpenEvent);
    return () => {
      window.removeEventListener(OPEN_STUDIO_DOCK_EVENT, onOpenEvent);
    };
  }, [addTab, dockOpen, onClose]);

  // Mirror upstream dock openings (clicking a file, knowledge citation, browser, terminal, diff, etc.)
  useEffect(() => {
    if (!dockOpen) return;
    if (pendingEventTabRef.current) {
      const explicitTab = pendingEventTabRef.current;
      pendingEventTabRef.current = null;
      setShowingSpecialTab(false);
      setPrimaryTab(explicitTab);
      prevActiveTabIdRef.current = activeTabId;
      return;
    }

    const active = openTabs.find((t) => t.id === activeTabId) ?? openTabs[0];
    if (!active) return;

    const changed = prevActiveTabIdRef.current !== activeTabId;
    prevActiveTabIdRef.current = activeTabId;

    if (changed) {
      if (active.kind === "workspace") {
        setShowingSpecialTab(false);
        setPrimaryTab("files");
      } else if (active.kind === "files") {
        setShowingSpecialTab(false);
        setPrimaryTab("deliverables");
      } else if (active.kind === "terminal") {
        setShowingSpecialTab(false);
        setPrimaryTab("terminal");
      } else if (active.kind === "browser") {
        setShowingSpecialTab(false);
        setPrimaryTab("browser");
      } else if (SPECIAL_KINDS.has(active.kind)) {
        setShowingSpecialTab(true);
      }
    }
  }, [activeTabId, dockOpen, openTabs]);

  const keepAlive = everOpened || dockOpen || openTabs.length > 0;
  const visible = dockOpen && keepAlive;

  if (!keepAlive) {
    return null;
  }

  const effectiveMode: PanelMode =
    dockMode === "right" && isMobile ? "popup" : dockMode;

  const showBottomResizer = visible && effectiveMode === "bottom";
  const showSideResizer = visible && effectiveMode === "right" && !isMobile;

  return (
    <>
      {showBottomResizer && (
        <div
          className={cx(
            styles.panelResizer,
            styles.vertical,
            isResizing && styles.resizerActive,
          )}
          onPointerDown={(e) => onResizeStart(e, "vertical")}
        >
          <div className={styles.resizerHandle} />
        </div>
      )}

      {showSideResizer && (
        <div
          className={cx(
            styles.panelResizer,
            styles.horizontal,
            isResizing && styles.resizerActive,
          )}
          onPointerDown={(e) => onResizeStart(e, "horizontal")}
        >
          <div className={styles.resizerHandle} />
        </div>
      )}

      <div
        style={{ display: visible ? "contents" : "none" }}
        aria-hidden={!visible}
      >
        <StudioDock
          mode={effectiveMode}
          onModeChange={onModeChange}
          onClose={onClose}
          style={
            effectiveMode === "bottom"
              ? { height: panelSizes.bottomHeight }
              : effectiveMode === "right"
              ? { width: panelSizes.rightWidth }
              : undefined
          }
          agentId={agentId}
          filePaths={filePaths}
          agentNameById={agentNameById}
          openTabs={openTabs}
          activeTabId={activeTabId}
          onSelectTab={onSelectTab}
          onCloseTab={onCloseTab}
          onOpenFile={onOpenFile}
          onOpenGitHistory={onOpenGitHistory}
          browserEnvironment={browserEnvironment}
          bridgeConnectionId={bridgeConnectionId}
          threadId={threadId}
          isStreamingTurn={isStreamingTurn}
          surfaceVisible={visible}
          primaryTab={primaryTab}
          onPrimaryTabChange={setPrimaryTab}
          showingSpecialTab={showingSpecialTab}
          onShowSpecialTab={setShowingSpecialTab}
        />
      </div>
    </>
  );
}
