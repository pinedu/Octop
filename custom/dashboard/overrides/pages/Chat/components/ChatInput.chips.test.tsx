import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { createRef } from "react";
import type { SkillSpec } from "@/pages/Agent/Skills/useSkills";
import type { ChatAgentOption } from "@upstream/pages/Chat/components/ExpertAgentAvatar.tsx";

const { mockNavigate, mockSetActiveAgent, mockAgentsState } = vi.hoisted(() => ({
  mockNavigate: vi.fn(),
  mockSetActiveAgent: vi.fn(),
  mockAgentsState: {
    agents: [
      {
        agent_id: "xmc-u1-assistant",
        name: "智能助手",
        kind: "expert",
        state: "running",
        template_name: "general-assistant",
      },
      {
        agent_id: "xmc-u1-xinmouchou-team",
        name: "薪莫愁专家团",
        kind: "team",
        state: "running",
        icon_url: "/experts/avatars/xinmouchou/team.png",
        members: [
          {
            agent_id: "xmc-u1-tong-bida",
            name: "通必达",
          },
        ],
      },
      {
        agent_id: "exp-compliance",
        name: "劳资合规顾问",
        kind: "expert",
        state: "running",
      },
    ],
  },
}));

vi.hoisted(() => {
  vi.stubGlobal("MediaRecorder", class {});
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Object.defineProperty(navigator, "mediaDevices", {
    value: { getUserMedia: () => Promise.resolve() },
    configurable: true,
  });
  return true;
});

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, fallback?: string) =>
      typeof fallback === "string" ? fallback : key,
    i18n: { language: "zh" },
  }),
}));

vi.mock("@/context/AgentContext", () => ({
  useAgent: () => ({
    agents: mockAgentsState.agents,
    activeAgentId: "xmc-u1-assistant",
    setActiveAgent: mockSetActiveAgent,
  }),
}));

vi.mock("@/hooks/useIsMobile", () => ({
  useIsMobile: () => false,
}));

vi.mock("@/hooks/useSlashCommands", () => ({
  useSlashCommands: () => ({
    commands: [],
    labelFor: (spec: { label_zh?: string; name?: string }) =>
      spec.label_zh || spec.name || "",
  }),
}));

vi.mock("@/hooks/useVoiceInput", () => ({
  isSttAvailable: () => false,
  useVoiceInput: () => ({
    recording: false,
    transcribing: false,
    realtime: false,
    start: vi.fn(),
    stop: vi.fn(),
    toggle: vi.fn(),
  }),
}));

vi.mock("@/hooks/useKeepInVisualViewport", () => ({
  useKeepInVisualViewport: () => undefined,
}));

vi.mock("@/hooks/viewport", () => ({
  isPwaDisplay: () => false,
  needsComposerVisualViewportFix: () => false,
}));

vi.mock("@/pages/Chat/hooks/useChatAttachments", () => ({
  useChatAttachments: () => ({
    attachments: [],
    uploading: false,
    dragOver: false,
    fileInputRef: { current: null },
    folderInputRef: { current: null },
    handleFileSelect: vi.fn(),
    handleFolderSelect: vi.fn(),
    handleFileChange: vi.fn(),
    removeAttachment: vi.fn(),
    clearAttachments: vi.fn(),
    restoreAttachments: vi.fn(),
    handlePaste: vi.fn(),
    handleDragEnter: vi.fn(),
    handleDragLeave: vi.fn(),
    handleDragOver: vi.fn(),
    handleDrop: vi.fn(),
  }),
}));

vi.mock("@/pages/Chat/hooks/useWorkspaceFileMention", () => ({
  useWorkspaceFileMention: () => ({
    files: [],
    loading: false,
    error: null,
    truncated: false,
  }),
}));

vi.mock("@custom/components/ProjectWorkspaceBar", () => ({
  default: () => <div data-testid="project-workspace-bar" />,
}));

vi.mock("@custom/api/qxbConnector", () => ({
  qxbConnectorApi: {
    getStatus: vi.fn().mockResolvedValue(null),
  },
}));

vi.mock("@upstream/pages/Chat/components/ContextWindowRing.tsx", () => ({
  default: () => null,
}));

import ChatInput, { type ChatInputHandle } from "./ChatInput";

const skills: SkillSpec[] = [
  {
    slug: "weekly-report-builder",
    name: "劳资周报生成",
    description: "生成本周项目劳资周报",
    enabled: true,
    kind: "workspace",
    emoji: "📊",
  },
];

const experts: ChatAgentOption[] = [
  {
    agent_id: "exp-compliance",
    name: "劳资合规顾问",
  },
];

const connectors = [
  {
    mcp_server_name: "qxb",
    label: "黔薪保",
    kind: "qxb",
  },
];

beforeEach(() => {
  vi.clearAllMocks();
  sessionStorage.clear();
});

afterEach(() => {
  cleanup();
});

describe("ZERON ChatInput selected-state chips", () => {
  it("turns clicking 劳资周报 quick pill into a Skill chip with clean textarea text and sends wire /slug", () => {
    const onSend = vi.fn();
    render(
      <MemoryRouter>
        <ChatInput
          onSend={onSend}
          onCancel={vi.fn()}
          onNewChat={vi.fn()}
          isStreaming={false}
          agentId="xmc-u1-assistant"
          threadId={null}
          availableSkills={skills}
          availableConnectors={connectors}
          selectedConnectors={[]}
          onConnectorsChange={vi.fn()}
          availableExperts={experts}
          availableAgents={experts}
        />
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "劳资周报" }));

    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    // Textarea must NOT contain raw `/weekly-report-builder` characters.
    expect(textarea.value).toBe("请帮我汇总生成本周项目劳资周报");
    expect(screen.queryByTestId("slash-badge")).toBeNull();

    // Skill appears as a styled selected-state pill chip.
    const chipBar = screen.getByTestId("composer-chip-bar");
    expect(chipBar.querySelector('[data-chip-variant="skill"]')).not.toBeNull();
    expect(chipBar.textContent).toContain("劳资周报生成");

    // Sending materializes `/weekly-report-builder` ahead of the prompt and clears chips.
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith(
      "/weekly-report-builder 请帮我汇总生成本周项目劳资周报",
      undefined,
    );
    expect(textarea.value).toBe("");
    expect(screen.queryByTestId("composer-chip-bar")).toBeNull();
  });

  it("renders selected MCP connector, /skill, and @expert as styled chips without raw characters in textarea", () => {
    const onSend = vi.fn();
    render(
      <MemoryRouter>
        <ChatInput
          onSend={onSend}
          onCancel={vi.fn()}
          onNewChat={vi.fn()}
          isStreaming={false}
          agentId="xmc-u1-assistant"
          threadId="thr-1"
          availableSkills={skills}
          availableConnectors={connectors}
          selectedConnectors={["qxb"]}
          onConnectorsChange={vi.fn()}
          availableExperts={experts}
          availableAgents={experts}
        />
      </MemoryRouter>,
    );

    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;

    // MCP connector renders as a styled chip with MCP tag.
    let chipBar = screen.getByTestId("composer-chip-bar");
    expect(
      chipBar.querySelector('[data-chip-variant="connector"]'),
    ).not.toBeNull();
    expect(chipBar.textContent).toContain("MCP");
    expect(chipBar.textContent).toContain("黔薪保");

    // Inline `/` skill pick turns into a chip and clears textarea.
    fireEvent.change(textarea, { target: { value: "/week" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(textarea.value).toBe("");
    chipBar = screen.getByTestId("composer-chip-bar");
    expect(chipBar.querySelector('[data-chip-variant="skill"]')).not.toBeNull();

    // Inline `@` expert pick turns into a chip and clears textarea.
    fireEvent.change(textarea, { target: { value: "@劳资" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(textarea.value).toBe("");
    expect(
      chipBar.querySelector('[data-chip-variant="expert"]'),
    ).not.toBeNull();
    expect(chipBar.textContent).toContain("劳资合规顾问");

    // Sending combines chips cleanly into wire format.
    fireEvent.change(textarea, { target: { value: "请核查本周用工情况" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith(
      "/weekly-report-builder @劳资合规顾问 请核查本周用工情况",
      undefined,
    );
  });

  it("displays an active 专家团 chip inside the input box and allows exiting back to default assistant", () => {
    const inputRef = createRef<ChatInputHandle>();
    const onSend = vi.fn();
    render(
      <MemoryRouter>
        <ChatInput
          ref={inputRef}
          onSend={onSend}
          onCancel={vi.fn()}
          onNewChat={vi.fn()}
          isStreaming={false}
          isTeam
          agentId="xmc-u1-xinmouchou-team"
          threadId={null}
          availableExperts={[]}
          availableAgents={[]}
        />
      </MemoryRouter>,
    );

    const chipBar = screen.getByTestId("composer-chip-bar");
    expect(chipBar.querySelector('[data-chip-variant="team"]')).not.toBeNull();
    expect(chipBar.textContent).toContain("专家团");
    expect(chipBar.textContent).toContain("薪莫愁专家团");

    // Prefilling a team-member mention extracts it into a styled expert chip too.
    act(() => {
      inputRef.current?.setPrefillText("@通必达 请汇总今日进退场情况");
    });
    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    expect(textarea.value).toBe("请汇总今日进退场情况");
    expect(
      chipBar.querySelector('[data-chip-variant="expert"]'),
    ).not.toBeNull();
    expect(chipBar.textContent).toContain("通必达");

    // Clicking remove on the 专家团 chip switches back to the default general assistant.
    fireEvent.click(screen.getByRole("button", { name: "薪莫愁专家团" }));
    expect(mockSetActiveAgent).toHaveBeenCalledWith("xmc-u1-assistant");
    expect(mockNavigate).toHaveBeenCalledWith("/chat/xmc-u1-assistant");
  });

  it("supports sending with only a skill chip selected and removing chips with Backspace at start", async () => {
    const onSend = vi.fn();
    render(
      <MemoryRouter>
        <ChatInput
          onSend={onSend}
          onCancel={vi.fn()}
          onNewChat={vi.fn()}
          isStreaming={false}
          agentId="xmc-u1-assistant"
          threadId="thr-2"
          availableSkills={skills}
          availableConnectors={connectors}
          selectedConnectors={[]}
          onConnectorsChange={vi.fn()}
          availableExperts={experts}
          availableAgents={experts}
        />
      </MemoryRouter>,
    );

    // Select skill from `+` menu.
    fireEvent.click(screen.getByTestId("composer-plus"));
    fireEvent.click(await screen.findByText("技能"));
    fireEvent.click(await screen.findByText("劳资周报生成"));

    const textarea = screen.getByRole("textbox") as HTMLTextAreaElement;
    expect(textarea.value).toBe("");
    expect(screen.getByTestId("composer-chip-bar").textContent).toContain(
      "劳资周报生成",
    );

    // Enter with empty textarea still submits the selected skill wire token.
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(onSend).toHaveBeenCalledWith("/weekly-report-builder", undefined);
    expect(screen.queryByTestId("composer-chip-bar")).toBeNull();

    // Re-select via `/` menu, then press Backspace at cursor 0 to remove the chip.
    fireEvent.change(textarea, { target: { value: "/week" } });
    fireEvent.keyDown(textarea, { key: "Enter" });
    expect(screen.getByTestId("composer-chip-bar")).toBeTruthy();

    textarea.setSelectionRange(0, 0);
    fireEvent.keyDown(textarea, { key: "Backspace" });
    expect(screen.queryByTestId("composer-chip-bar")).toBeNull();
  });
});
