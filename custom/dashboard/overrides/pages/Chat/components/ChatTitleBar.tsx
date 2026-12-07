import { type ComponentProps } from "react";
import { Folder, GraduationCap } from "lucide-react";
import UpstreamChatTitleBar, {
  ChatSidePanelToggle,
} from "@upstream/pages/Chat/components/ChatTitleBar.tsx";
import { useAgent } from "@/context/AgentContext";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";
import { emitOpenStudioDock } from "@custom/components/ProjectWorkspaceBar";

export { ChatSidePanelToggle };

type ChatTitleBarProps = ComponentProps<typeof UpstreamChatTitleBar>;

/**
 * Clean Chat title bar: displays optional local project path badge, current
 * specialist/team badge (hidden on default general assistant), and delegates
 * right-panel expand/collapse strictly to the single `props.sideSlot` icon toggle.
 */
export default function ChatTitleBar(props: ChatTitleBarProps) {
  const { agents, activeAgentId } = useAgent();
  const {
    getProjectForThread,
    getAssignmentForThread,
    getProjectOnlineState,
    openInFileManager,
    isDesktopApp,
  } = useProjectWorkspace();

  const threadId = props.session?.id ?? null;
  const project = getProjectForThread(threadId);
  const assignment = getAssignmentForThread(threadId);
  const onlineState = getProjectOnlineState(project);
  const isCloudProject =
    assignment?.execution_mode === "cloud" || !project?.bindings?.length;
  const expert = agents.find((a) => a.agent_id === activeAgentId) ?? null;
  const showExpertBadge = Boolean(
    expert && !expert.agent_id.endsWith("-assistant"),
  );

  const enhancedSideSlot = (
    <div style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      {project ? (
        <button
          type="button"
          onClick={() => {
            if (isDesktopApp && onlineState.isLocalThisDevice) {
              void openInFileManager(project.project_id);
            } else {
              emitOpenStudioDock("files");
            }
          }}
          title={onlineState.localPath || project.name}
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 6,
            height: 28,
            padding: "0 10px",
            borderRadius: 8,
            border:
              isCloudProject
                ? "1px solid var(--fn-border-primary)"
                : onlineState.online
                ? "1px solid rgba(34, 197, 94, 0.35)"
                : "1px solid rgba(245, 158, 11, 0.35)",
            background:
              isCloudProject
                ? "var(--fn-bg-hover)"
                : onlineState.online
                ? "rgba(34, 197, 94, 0.1)"
                : "rgba(245, 158, 11, 0.1)",
            color:
              isCloudProject
                ? "var(--fn-text-secondary)"
                : onlineState.online
                ? "#22c55e"
                : "#f59e0b",
            fontSize: 12,
            fontWeight: 500,
            maxWidth: 240,
            cursor: "pointer",
          }}
        >
          <Folder size={13} style={{ flexShrink: 0 }} />
          <span
            style={{
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {onlineState.localPath || project.name}
          </span>
        </button>
      ) : null}

      {showExpertBadge && expert ? (
        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 5,
            height: 28,
            padding: "0 10px",
            borderRadius: 8,
            border: "1px solid var(--fn-border-primary)",
            background: "var(--fn-bg-hover)",
            color: "var(--fn-text-secondary)",
            fontSize: 12,
            maxWidth: 160,
          }}
          title={expert.name}
        >
          <GraduationCap
            size={13}
            style={{ color: "var(--zeron-sapphire, #4096ff)", flexShrink: 0 }}
          />
          <span
            style={{
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {expert.name}
          </span>
        </span>
      ) : null}

      {props.sideSlot}
    </div>
  );

  return <UpstreamChatTitleBar {...props} sideSlot={enhancedSideSlot} />;
}
