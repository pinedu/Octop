import type { ComponentProps } from "react";
import { FolderKanban } from "lucide-react";
import cx from "classnames";
import UpstreamChatSidebarPanel from "@upstream/pages/Chat/components/ChatSidebarPanel.tsx";
import styles from "@/pages/Chat/index.module.less";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import ProjectChatSidebar from "@custom/components/ProjectChatSidebar/ProjectChatSidebar";

type ChatSidebarPanelProps = ComponentProps<typeof UpstreamChatSidebarPanel>;

/**
 * Replaces the chat history rail with the clean View-1 Project + Chats tree by
 * default (completely removing the legacy red-boxed expert tabs & create block),
 * while allowing power users to switch back to Expert grouping when desired.
 */
export default function ChatSidebarPanel(props: ChatSidebarPanelProps) {
  const { sidebarViewMode, setSidebarViewMode } = useProjectWorkspace();

  if (sidebarViewMode === "experts") {
    return (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          height: "100%",
          minHeight: 0,
        }}
      >
        <div
          style={{
            padding: "6px 10px 2px",
            display: "flex",
            justifyContent: "flex-end",
            flexShrink: 0,
          }}
        >
          <button
            type="button"
            onClick={() => setSidebarViewMode("projects")}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 5,
              padding: "3px 9px",
              borderRadius: 6,
              border: "1px solid var(--fn-border-primary)",
              background: "var(--fn-bg-hover)",
              color: "var(--fn-text-secondary)",
              fontSize: 12,
              cursor: "pointer",
            }}
          >
            <FolderKanban size={13} />
            <span>返回项目视图</span>
          </button>
        </div>
        <div style={{ flex: 1, minHeight: 0, display: "flex" }}>
          <UpstreamChatSidebarPanel {...props} />
        </div>
      </div>
    );
  }

  const projectNav = (
    <ProjectChatSidebar
      agents={props.agents}
      activeId={props.activeThreadId}
      activeAgentId={props.resolvedAgentId ?? null}
      activeSessions={props.sessions}
      onSelect={props.onSelectSession}
      onNewChat={props.onNewChatWithAgent}
      onDeleteActive={props.onDeleteSession}
      onRenameActive={props.onRenameSession}
      onPinActive={props.onPinSession}
      onFork={props.onForkSession}
      onShare={props.onShareSession}
      activeForkDisabled={props.forkDisabled}
      onSwitchToExpertsView={() => setSidebarViewMode("experts")}
    />
  );

  if (props.navEmbedded) {
    return (
      <div className={styles.sidebarNavEmbedded} data-testid="chat-nav-records">
        {projectNav}
      </div>
    );
  }

  return (
    <div
      className={cx(
        styles.sidebarWrapper,
        props.layoutRail && styles.sidebarWrapperLayoutRail,
        !props.isMobile && !props.sidebarOpen && styles.sidebarWrapperCollapsed,
      )}
    >
      {props.isMobile && props.sidebarOpen ? (
        <div
          className={styles.overlay}
          onClick={() => props.onSidebarOpenChange(false)}
        />
      ) : null}
      <div
        ref={props.sidebarElRef}
        className={cx(
          styles.sidebar,
          props.sidebarOpen && styles.sidebarOpen,
          props.isSidebarResizing && styles.sidebarResizing,
        )}
        style={
          !props.isMobile && props.sidebarOpen
            ? { width: props.sidebarWidth, minWidth: props.sidebarWidth }
            : undefined
        }
      >
        {projectNav}
      </div>
    </div>
  );
}
