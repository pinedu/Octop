import { useLayoutEffect, type ReactNode } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DockTab } from "@/pages/Chat/hooks/useChatDockPanel";
import StudioDock from "./StudioDock";

afterEach(() => {
  cleanup();
});

const stableT = (key: string, fallback?: string) => fallback ?? key;

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: stableT }),
}));

vi.mock("@/hooks/useCurrentUser", () => ({
  useCurrentUser: () => ({ id: 1 }),
}));

vi.mock("@/utils/browserProfile", () => ({
  resolveBrowserProfile: () => "profile-1",
}));

vi.mock("@/components/BrowserWorkspace", () => ({
  default: () => <div data-testid="browser-workspace" />,
}));

vi.mock("@/pages/Agent/Workspace/components/WorkspaceDrawer", () => ({
  default: () => <div data-testid="workspace-drawer" />,
}));

vi.mock("@/pages/Chat/components/ChatGitPanel", () => ({
  default: () => <div data-testid="chat-git-panel" />,
}));

vi.mock("@/pages/Chat/components/GitHistoryPanelContent", () => ({
  default: () => <div data-testid="git-history-panel" />,
}));

vi.mock("@/pages/Chat/components/TurnDiffPanelContent", () => ({
  default: () => <div data-testid="turn-diff-panel" />,
}));

vi.mock("@/pages/Chat/components/ChatDockToolUiContent", () => ({
  default: () => <div data-testid="tool-ui-panel" />,
}));

vi.mock("@/pages/Control/Terminal", () => ({
  default: () => <div data-testid="terminal-page" />,
}));

vi.mock("@custom/context/ProjectWorkspaceContext", () => ({
  useProjectWorkspace: () => ({
    isDesktopApp: false,
    draftProjectId: null,
    draftExecutionMode: "cloud" as const,
    getProjectById: () => null,
    getAssignmentForThread: () => null,
    getProjectOnlineState: () => ({
      online: false,
      isLocalThisDevice: false,
      localPath: "",
      source: "offline" as const,
    }),
    openInFileManager: vi.fn(),
  }),
}));

vi.mock("./StudioFilesView", () => ({
  default: () => <div data-testid="studio-files-view" />,
}));

vi.mock("./StudioDeliverablesView", () => ({
  default: () => <div data-testid="studio-deliverables-view" />,
  normalizeDeliverablePaths: () => [],
}));

vi.mock("./StudioLocalTerminal", () => ({
  default: () => <div data-testid="studio-local-terminal" />,
}));

const fileActionsEffectRuns = vi.fn();
const knowledgeActionsEffectRuns = vi.fn();

// Mirror upstream FilePanelContent's useLayoutEffect contract:
// lift a fresh JSX element whenever `onActionsChange` identity changes.
vi.mock("@/pages/Chat/components/FilePanelContent", () => ({
  default: ({
    filePath,
    onActionsChange,
  }: {
    filePath: string;
    onActionsChange?: (actions: ReactNode | null) => void;
  }) => {
    useLayoutEffect(() => {
      if (!onActionsChange) return;
      fileActionsEffectRuns(filePath);
      onActionsChange(
        <button type="button" data-testid={`file-action:${filePath}`}>
          Download {filePath}
        </button>,
      );
    }, [filePath, onActionsChange]);
    return <div data-testid={`file-body:${filePath}`}>{filePath}</div>;
  },
}));

// Mirror upstream KnowledgeCitationPanelContent's useLayoutEffect contract
// (including cleanup calling `onActionsChange(null)`).
vi.mock("@/pages/Chat/components/KnowledgeCitationPanelContent", () => ({
  default: ({
    citation,
    onActionsChange,
  }: {
    citation: { docId: string; filename: string };
    onActionsChange?: (actions: ReactNode | null) => void;
  }) => {
    useLayoutEffect(() => {
      if (!onActionsChange) return;
      knowledgeActionsEffectRuns(citation.docId);
      onActionsChange(
        <button type="button" data-testid={`kb-action:${citation.docId}`}>
          View {citation.filename}
        </button>,
      );
      return () => onActionsChange(null);
    }, [citation.docId, citation.filename, onActionsChange]);
    return <div data-testid={`kb-body:${citation.docId}`}>{citation.filename}</div>;
  },
}));

const baseProps = {
  mode: "right" as const,
  onModeChange: vi.fn(),
  onClose: vi.fn(),
  agentId: "xmc-u2-assistant",
  filePaths: [] as string[],
  onSelectTab: vi.fn(),
  onCloseTab: vi.fn(),
  onOpenFile: vi.fn(),
  primaryTab: "files" as const,
  onPrimaryTabChange: vi.fn(),
  showingSpecialTab: true,
  onShowSpecialTab: vi.fn(),
};

describe("StudioDock special tab action callbacks", () => {
  it("keeps FilePanelContent onActionsChange stable without React #185 update loop", () => {
    fileActionsEffectRuns.mockClear();
    const fileTab: DockTab = {
      id: "file:xmc-u2-assistant:report.md",
      kind: "file",
      path: "report.md",
      agentId: "xmc-u2-assistant",
    };

    const { rerender } = render(
      <StudioDock
        {...baseProps}
        openTabs={[fileTab]}
        activeTabId={fileTab.id}
      />,
    );

    expect(fileActionsEffectRuns).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("file-body:report.md")).toBeTruthy();
    expect(screen.getByTestId("file-action:report.md")).toBeTruthy();

    // Closing the file tab removes its lifted toolbar actions cleanly.
    rerender(
      <StudioDock
        {...baseProps}
        openTabs={[]}
        activeTabId={null}
      />,
    );
    expect(screen.queryByTestId("file-action:report.md")).toBeNull();
  });

  it("keeps KnowledgeCitationPanelContent onActionsChange stable without update loop", () => {
    knowledgeActionsEffectRuns.mockClear();
    const kbTab: DockTab = {
      id: "knowledge:kb1:doc1",
      kind: "knowledge",
      citation: {
        kbId: "kb1",
        kbName: "Policy KB",
        docId: "doc1",
        filename: "policy.pdf",
      },
    };

    render(
      <StudioDock
        {...baseProps}
        openTabs={[kbTab]}
        activeTabId={kbTab.id}
      />,
    );

    expect(knowledgeActionsEffectRuns).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("kb-body:doc1")).toBeTruthy();
    expect(screen.getByTestId("kb-action:doc1")).toBeTruthy();
  });
});
