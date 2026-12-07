import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import {
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleDot,
  FileUp,
  FolderUp,
  GraduationCap,
  Link2,
  Loader2,
  Mic,
  Paperclip,
  Play,
  Plus,
  Send,
  Sparkles,
  Square,
  Users,
  Wand2,
  Zap,
} from "lucide-react";
import { Popover, Tooltip } from "antd";
import cx from "classnames";
import {
  acpSessionModeText,
  type AcpSessionMode,
} from "@/api/modules/acp";
import type { ResolvedModel } from "@/api/types";
import type { KnowledgeBase } from "@/api/modules/knowledgeBases";
import type { SkillSpec } from "@/pages/Agent/Skills/useSkills";
import type { ChatAgentOption } from "@upstream/pages/Chat/components/ExpertAgentAvatar.tsx";
import type { AgentSubagentSummary } from "@/api/modules/subagents";
import { useAgent } from "@/context/AgentContext";
import ContextWindowRing from "@upstream/pages/Chat/components/ContextWindowRing.tsx";
import SkillPickerPopover from "@upstream/pages/Chat/components/SkillPickerPopover.tsx";
import ExpertPickerPopover from "@upstream/pages/Chat/components/ExpertPickerPopover.tsx";
import ConnectorPickerPopover from "./ConnectorPickerPopover";
import KnowledgePickerPopover from "@upstream/pages/Chat/components/KnowledgePickerPopover.tsx";
import {
  ConversationModeMenu,
  conversationModeIcon,
} from "@upstream/pages/Chat/components/ConversationModePicker.tsx";
import { SessionModeMenu, sessionModeIcon } from "@upstream/pages/Chat/components/SessionModeMenu.tsx";
import SlashCommandMenu from "@upstream/pages/Chat/components/SlashCommandMenu.tsx";
import type { SlashMenuGroup } from "@/utils/slashCategories";
import type { SlashMenuItem } from "@/pages/Chat/hooks/useSlashMentionInput";
import type { HitlSessionPolicy } from "@/pages/Chat/utils/hitlSessionPolicy";
import { SHORTCUT_ICON_TONE_CLASS } from "@/pages/Chat/utils/slashShortcutStyles";
import { isSttAvailable } from "@/hooks/useVoiceInput";
import { parseSkillSlugsInText } from "@/pages/Chat/utils/skillSlash";
import { useSkillDisplayName } from "@/pages/Agent/Skills/skillDisplayNames";
import { mentionedExpertIds } from "@/pages/Chat/utils/expertMention";
import {
  findDefaultGeneralAssistant,
  isBuiltinTeamMemberId,
} from "@custom/utils/teamMemberGuard";
import { useComposerSelection } from "@custom/context/ComposerSelectionContext";
import type { ComposerToken } from "@custom/utils/composerTokens";
import styles from "@upstream/pages/Chat/index.module.less";

type PlusPickerKey =
  | "upload"
  | "team"
  | "expert"
  | "skill"
  | "connector"
  | "knowledge"
  | "mode"
  | "shortcut";

const _sttAvailable = isSttAvailable();
const PICKER_PANEL_TARGET_HEIGHT = 400;
const PICKER_PANEL_VIEWPORT_GUTTER = 16;

function capPickerPanelHeight(menuHeight: number): number {
  const available = window.innerHeight - PICKER_PANEL_VIEWPORT_GUTTER;
  return Math.max(menuHeight, Math.min(PICKER_PANEL_TARGET_HEIGHT, available));
}

function PlusMenuCount({
  count,
  className,
}: {
  count: number;
  className?: string;
}) {
  if (count <= 0) return null;
  return (
    <span className={cx(styles.mobileOverflowItemCount, className)}>
      <span className={styles.mobileOverflowItemCountText}>{count}</span>
    </span>
  );
}

interface ChatInputActionsRowProps {
  isMobile: boolean;
  isStreaming: boolean;
  isTeam?: boolean;
  disabled?: boolean;
  canSend: boolean;
  text: string;
  polishing: boolean;
  uploading: boolean;
  recording: boolean;
  transcribing: boolean;
  voiceHoldToTalk?: boolean;
  onVoiceStart?: () => void;
  onVoiceStop?: () => void;
  browserRecording?: boolean;
  browserReplayBusy?: boolean;
  browserLastRecordingId?: string | null;
  onStartBrowserRecording?: () => void;
  onStopBrowserRecording?: () => void;
  onReplayBrowserRecording?: () => void;
  agentId?: string | null;
  threadId?: string | null;
  contextUsedTokens?: number | null;
  contextMaxTokens?: number;
  decisionSaved?: number;
  availableModels?: ResolvedModel[];
  selectedModel?: string | null;
  defaultModel?: string | null;
  onModelChange?: (model: string | null) => void;
  reasoningMode?: "auto" | "enabled" | "disabled";
  reasoningEffort?: string | null;
  onReasoningChange?: (
    mode: "auto" | "enabled" | "disabled",
    effort: string | null,
  ) => void;
  conversationMode?: "ask" | "plan" | "craft";
  onConversationModeChange?: (mode: "ask" | "plan" | "craft") => void;
  sessionModes?: AcpSessionMode[];
  sessionMode?: string;
  onSessionModeChange?: (modeId: string) => void;
  hitlPolicy?: HitlSessionPolicy;
  onHitlPolicyChange?: (policy: HitlSessionPolicy) => void;
  lockThreadSettings?: boolean;
  availableConnectors?: {
    mcp_server_name: string;
    label: string;
    kind: string;
  }[];
  selectedConnectors?: string[];
  onConnectorsChange?: (names: string[]) => void;
  availableKnowledgeBases?: KnowledgeBase[];
  selectedKnowledgeBaseIds?: string[];
  onKnowledgeBaseIdsChange?: (ids: string[]) => void;
  availableSkills?: SkillSpec[];
  onInsertSkillCommand?: (slug: string) => void;
  availableExperts?: ChatAgentOption[];
  onInsertExpertMention?: (agent: ChatAgentOption) => void;
  availableSubagents?: AgentSubagentSummary[];
  onInsertSubagentMention?: (subagent: AgentSubagentSummary) => void;
  slashPickerGroups: SlashMenuGroup<SlashMenuItem>[] | null;
  slashMenuItems: SlashMenuItem[];
  onSlashShortcutSelect: (command: string) => void;
  managed?: boolean;
  onFileSelect: () => void;
  onFolderSelect: () => void;
  onNewChat: () => void;
  onPolish: () => void;
  onToggleVoice: () => void;
  onCancel: () => void;
  onSubmit: () => void;
}

/**
 * Clean WorkBuddy-style Composer Actions Row:
 *  - Left: Single `+` (`更多工具`) button housing Upload File/Folder, Expert Teams (`专家团`),
 *    Standalone Experts (`专家`), Skills (`技能`), Connectors (`连接器`), Knowledge Bases (`知识库`),
 *    Conversation Mode, and Shortcuts — with `子智能体` (`subagent`) completely removed.
 *  - Right: Context window ring + Polish + Voice + Send/Stop.
 */
export default function ChatInputActionsRow({
  isMobile,
  isStreaming,
  isTeam = false,
  disabled,
  canSend,
  text,
  polishing,
  uploading,
  recording,
  transcribing,
  voiceHoldToTalk = false,
  onVoiceStart,
  onVoiceStop,
  browserRecording = false,
  browserReplayBusy = false,
  browserLastRecordingId = null,
  onStartBrowserRecording,
  onStopBrowserRecording,
  onReplayBrowserRecording,
  agentId,
  threadId,
  contextUsedTokens = null,
  decisionSaved = 0,
  contextMaxTokens = 128_000,
  conversationMode = "craft",
  onConversationModeChange,
  sessionModes,
  sessionMode = "",
  onSessionModeChange,
  lockThreadSettings = false,
  availableConnectors,
  selectedConnectors = [],
  onConnectorsChange,
  availableKnowledgeBases,
  selectedKnowledgeBaseIds = [],
  onKnowledgeBaseIdsChange,
  availableSkills,
  onInsertSkillCommand,
  availableExperts,
  onInsertExpertMention,
  slashPickerGroups,
  slashMenuItems,
  onSlashShortcutSelect,
  managed = false,
  onFileSelect,
  onFolderSelect,
  onPolish,
  onToggleVoice,
  onCancel,
  onSubmit,
}: ChatInputActionsRowProps) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { agents, setActiveAgent } = useAgent();
  const selection = useComposerSelection();
  const remoteManaged = Boolean(agentId?.startsWith("bridge:"));
  const skillDisplayName = useSkillDisplayName();
  const voiceHeldRef = useRef(false);

  const [plusMenuEl, setPlusMenuEl] = useState<HTMLDivElement | null>(null);
  const [plusPanelEl, setPlusPanelEl] = useState<HTMLDivElement | null>(null);
  const [plusPanelMaxHeight, setPlusPanelMaxHeight] = useState<number | null>(
    null,
  );
  const [plusPanelAlignBottom, setPlusPanelAlignBottom] = useState(false);
  const [overflowPopoverOpen, setOverflowPopoverOpen] = useState(false);
  const [compactPicker, setCompactPicker] = useState<PlusPickerKey | null>(
    null,
  );

  const settingsLockedHint = lockThreadSettings
    ? t("chat.threadSettingsOwnerOnly", "只有会话创建人可以改模型和审批设置")
    : undefined;
  const modeChange = lockThreadSettings ? undefined : onConversationModeChange;

  const handleVoicePressStart = () => {
    if (voiceHeldRef.current) return;
    voiceHeldRef.current = true;
    onVoiceStart?.();
  };

  const handleVoicePressEnd = () => {
    if (!voiceHeldRef.current) return;
    voiceHeldRef.current = false;
    onVoiceStop?.();
  };

  useLayoutEffect(() => {
    if (!plusMenuEl || isMobile) {
      setPlusPanelMaxHeight(null);
      setPlusPanelAlignBottom(false);
      return;
    }
    const sync = () => {
      const menuH = Math.round(plusMenuEl.getBoundingClientRect().height);
      if (menuH > 0) {
        const capped = capPickerPanelHeight(menuH);
        setPlusPanelMaxHeight((prev) => (prev === capped ? prev : capped));
      }
      if (!plusPanelEl) {
        setPlusPanelAlignBottom(false);
        return;
      }
      const panelH = plusPanelEl.getBoundingClientRect().height;
      if (menuH > 0 && panelH > 0) {
        setPlusPanelAlignBottom(panelH > menuH);
      }
    };
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(plusMenuEl);
    if (plusPanelEl) observer.observe(plusPanelEl);
    window.addEventListener("resize", sync);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", sync);
    };
  }, [plusMenuEl, plusPanelEl, isMobile]);

  const allowWriteTools = conversationMode === "craft";

  const runningTeams = useMemo(
    () =>
      agents.filter(
        (a) => a.kind === "team" && a.state === "running" && !a.bridge,
      ),
    [agents],
  );
  const cleanStandaloneExperts = useMemo(
    () =>
      (availableExperts ?? []).filter(
        (a) =>
          !isBuiltinTeamMemberId(a.agent_id) &&
          !a.agent_id.endsWith("-assistant"),
      ),
    [availableExperts],
  );

  const showTeamPicker = runningTeams.length > 0 && !remoteManaged;
  const showExpertPicker = Boolean(
    allowWriteTools &&
      cleanStandaloneExperts.length > 0 &&
      onInsertExpertMention,
  );
  const showSkillPicker = Boolean(
    allowWriteTools && availableSkills && onInsertSkillCommand,
  );
  const showConnectorPicker = Boolean(
    allowWriteTools && availableConnectors && onConnectorsChange,
  );
  const showKnowledgePicker = Boolean(
    availableKnowledgeBases && onKnowledgeBaseIdsChange,
  );
  const showManagedModes =
    managed && (sessionModes?.length ?? 0) > 0 && Boolean(onSessionModeChange);
  const showModePicker =
    showManagedModes || (!managed && Boolean(onConversationModeChange));
  const activeSessionMode = sessionModes?.find(
    (mode) => mode.id === sessionMode,
  );

  const selectedTokenExpertIds = useMemo(
    () =>
      (selection?.tokens ?? [])
        .filter(
          (item): item is Extract<ComposerToken, { kind: "expert" }> =>
            item.kind === "expert",
        )
        .map((item) => item.agentId),
    [selection?.tokens],
  );
  const selectedTokenSkillSlugs = useMemo(
    () =>
      (selection?.tokens ?? [])
        .filter(
          (item): item is Extract<ComposerToken, { kind: "skill" }> =>
            item.kind === "skill",
        )
        .map((item) => item.slug),
    [selection?.tokens],
  );

  const mentionedExperts = useMemo(
    () => [
      ...new Set([
        ...selectedTokenExpertIds,
        ...mentionedExpertIds(text, cleanStandaloneExperts),
      ]),
    ],
    [selectedTokenExpertIds, text, cleanStandaloneExperts],
  );
  const skillTokenRefs = useMemo(
    () =>
      (availableSkills ?? []).map((skill) => ({
        slug: skill.slug,
        label: skillDisplayName(skill),
        emoji: skill.emoji,
      })),
    [availableSkills, skillDisplayName],
  );
  const activeSkillSlugs = useMemo(
    () => [
      ...new Set([
        ...selectedTokenSkillSlugs,
        ...parseSkillSlugsInText(text, skillTokenRefs),
      ]),
    ],
    [selectedTokenSkillSlugs, text, skillTokenRefs],
  );

  const polishDisabled =
    !text.trim() || polishing || isStreaming || disabled || !agentId;

  const activeTeamCount = runningTeams.some((team) => team.agent_id === agentId)
    ? 1
    : 0;
  const overflowBadgeCount =
    selectedConnectors.length +
    selectedKnowledgeBaseIds.length +
    activeSkillSlugs.length +
    mentionedExperts.length +
    activeTeamCount;

  const effectiveCanSend =
    canSend || Boolean(selection && selection.tokens.length > 0 && !disabled);

  const handleSubmitAction = () => {
    if (!canSend && selection && selection.tokens.length > 0) {
      selection.submitTokensOnly();
      return;
    }
    onSubmit();
  };

  const closeCompactPicker = () => setCompactPicker(null);
  const closePlusMenu = () => {
    setOverflowPopoverOpen(false);
    closeCompactPicker();
  };
  const openCompactPicker = (key: PlusPickerKey) => {
    setCompactPicker((prev) => (prev === key ? null : key));
  };

  const handleExpertSelect = (agent: ChatAgentOption) => {
    if (selection) {
      selection.toggleExpert(agent);
    } else {
      onInsertExpertMention?.(agent);
    }
    closePlusMenu();
  };

  const compactPickerTitle: Record<PlusPickerKey, string> = {
    upload: "上传文件或文件夹",
    team: "专家团",
    expert: t("chat.expertPicker", "专家"),
    skill: t("chat.skillPicker", "技能"),
    connector: t("connectors.chatPicker", "连接器"),
    knowledge: t("chat.knowledgePicker", "知识库"),
    mode: t("chat.conversationMode.picker", "对话模式"),
    shortcut: t("shortcut.title", "快捷指令"),
  };

  const ModeIcon = showManagedModes
    ? sessionModeIcon(sessionMode)
    : conversationModeIcon(conversationMode);

  const shortcutMenu = (
    <div className={styles.shortcutPickerPanel}>
      <div className={styles.skillPickerList}>
        <SlashCommandMenu
          groups={slashPickerGroups}
          flatItems={slashMenuItems}
          activeIndex={-1}
          disabled={isStreaming || disabled}
          variant="popover"
          itemsGridClassName={styles.slashMenuGrid}
          itemClassName={styles.slashPickerItem}
          activeClassName=""
          categoryClassName={styles.slashMenuCategory}
          labelClassName={styles.skillPickerText}
          nameClassName={styles.skillPickerName}
          cmdClassName={styles.skillPickerDesc}
          iconWrapClassName={(tone) =>
            cx(
              styles.shortcutPickerIcon,
              SHORTCUT_ICON_TONE_CLASS[tone] ?? styles.shortcutPickerIconBlue,
            )
          }
          onSelect={(command) => {
            closePlusMenu();
            onSlashShortcutSelect(command);
          }}
          onHover={() => undefined}
        />
      </div>
    </div>
  );

  const renderUploadPanel = () => (
    <div className={styles.mobileOverflowMenu} role="menu" style={{ minWidth: 210 }}>
      <button
        type="button"
        role="menuitem"
        className={styles.mobileOverflowItem}
        disabled={uploading}
        onClick={() => {
          closePlusMenu();
          onFileSelect();
        }}
      >
        <span className={styles.mobileOverflowItemMain}>
          <FileUp size={16} />
          <span>{t("upload.files", "上传文件")}</span>
        </span>
      </button>
      <button
        type="button"
        role="menuitem"
        className={styles.mobileOverflowItem}
        disabled={uploading}
        onClick={() => {
          closePlusMenu();
          onFolderSelect();
        }}
      >
        <span className={styles.mobileOverflowItemMain}>
          <FolderUp size={16} />
          <span>{t("upload.folder", "上传文件夹")}</span>
        </span>
      </button>
    </div>
  );

  const renderTeamPanel = () => (
    <div
      className={styles.mobileOverflowMenu}
      role="menu"
      style={{ minWidth: 260, padding: 6 }}
    >
      <div
        style={{
          padding: "4px 10px 6px",
          fontSize: 12,
          color: "var(--fn-text-tertiary)",
        }}
      >
        选择专家团协同处理复杂业务
      </div>
      {runningTeams.map((team) => {
        const active = team.agent_id === agentId;
        return (
          <button
            key={team.agent_id}
            type="button"
            role="menuitem"
            className={cx(
              styles.mobileOverflowItem,
              active && styles.mobileOverflowItemActive,
            )}
            style={{ height: "auto", padding: "8px 10px", alignItems: "flex-start" }}
            onClick={() => {
              closePlusMenu();
              if (active) {
                const defaultAssistant = findDefaultGeneralAssistant(agents);
                if (
                  defaultAssistant &&
                  defaultAssistant.agent_id !== team.agent_id
                ) {
                  setActiveAgent(defaultAssistant.agent_id);
                  navigate(`/chat/${defaultAssistant.agent_id}`);
                  return;
                }
              }
              setActiveAgent(team.agent_id);
              navigate(`/chat/${team.agent_id}`);
            }}
          >
            <span
              className={styles.mobileOverflowItemMain}
              style={{ alignItems: "flex-start", gap: 9 }}
            >
              {team.icon_url ? (
                <img
                  src={team.icon_url}
                  alt=""
                  style={{
                    width: 24,
                    height: 24,
                    borderRadius: 6,
                    objectFit: "cover",
                    flexShrink: 0,
                    marginTop: 1,
                  }}
                />
              ) : (
                <Users size={18} style={{ color: "#1677ff", flexShrink: 0, marginTop: 2 }} />
              )}
              <span style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
                <span style={{ fontWeight: 600, fontSize: 13.5, lineHeight: 1.35 }}>
                  {team.name}
                </span>
                {team.description ? (
                  <span
                    style={{
                      fontSize: 11.5,
                      lineHeight: 1.35,
                      color: "var(--fn-text-tertiary)",
                      display: "-webkit-box",
                      WebkitLineClamp: 2,
                      WebkitBoxOrient: "vertical",
                      overflow: "hidden",
                      whiteSpace: "normal",
                    }}
                  >
                    {team.description}
                  </span>
                ) : null}
              </span>
            </span>
            {active ? (
              <Check size={16} style={{ color: "#10b981", flexShrink: 0, marginTop: 3 }} />
            ) : null}
          </button>
        );
      })}
    </div>
  );

  const renderPickerBody = (key: PlusPickerKey) => {
    switch (key) {
      case "upload":
        return renderUploadPanel();
      case "team":
        return renderTeamPanel();
      case "expert":
        return (
          <ExpertPickerPopover
            agents={cleanStandaloneExperts}
            selectedAgentIds={mentionedExperts}
            onSelect={handleExpertSelect}
            onNavigateAway={closePlusMenu}
            remoteManaged={remoteManaged}
          />
        );
      case "skill":
        return (
          <SkillPickerPopover
            skills={availableSkills ?? []}
            activeSlugs={activeSkillSlugs}
            onSelectSkill={(slug) => {
              if (selection) {
                selection.toggleSkill(slug);
              } else {
                onInsertSkillCommand?.(slug);
              }
              closePlusMenu();
            }}
            onNavigateAway={closePlusMenu}
            remoteManaged={remoteManaged}
          />
        );
      case "connector":
        return (
          <ConnectorPickerPopover
            connectors={availableConnectors ?? []}
            selectedConnectors={selectedConnectors}
            onConnectorsChange={onConnectorsChange!}
            onNavigateAway={closePlusMenu}
          />
        );
      case "knowledge":
        return (
          <KnowledgePickerPopover
            knowledgeBases={availableKnowledgeBases ?? []}
            selectedKnowledgeBaseIds={selectedKnowledgeBaseIds}
            onKnowledgeBaseIdsChange={onKnowledgeBaseIdsChange!}
            onNavigateAway={closePlusMenu}
            remoteManaged={remoteManaged}
          />
        );
      case "mode":
        return showManagedModes ? (
          <SessionModeMenu
            modes={sessionModes ?? []}
            modeId={sessionMode}
            language={i18n.language}
            onChange={(modeId) => {
              onSessionModeChange?.(modeId);
              closePlusMenu();
            }}
          />
        ) : (
          <ConversationModeMenu
            conversationMode={conversationMode}
            onChange={(mode) => {
              modeChange?.(mode);
              closePlusMenu();
            }}
          />
        );
      case "shortcut":
        return shortcutMenu;
      default:
        return null;
    }
  };

  const renderPlusMenu = () => (
    <div className={styles.mobileOverflowMenu}>
      <button
        type="button"
        className={cx(
          styles.mobileOverflowItem,
          compactPicker === "upload" && styles.mobileOverflowItemActive,
        )}
        onClick={() => openCompactPicker("upload")}
      >
        <span className={styles.mobileOverflowItemMain}>
          <Paperclip size={16} />
          <span>上传文件 / 文件夹</span>
        </span>
        <span className={styles.mobileOverflowItemMeta}>
          <ChevronRight size={16} />
        </span>
      </button>

      {showTeamPicker && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "team" && styles.mobileOverflowItemActive,
          )}
          onClick={() => openCompactPicker("team")}
        >
          <span className={styles.mobileOverflowItemMain}>
            <Users size={16} />
            <span>专家团</span>
            <PlusMenuCount count={activeTeamCount} />
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <ChevronRight size={16} />
          </span>
        </button>
      )}

      {showExpertPicker && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "expert" && styles.mobileOverflowItemActive,
          )}
          onClick={() => openCompactPicker("expert")}
        >
          <span className={styles.mobileOverflowItemMain}>
            <GraduationCap size={16} />
            <span>{t("chat.expertPicker", "专家")}</span>
            <PlusMenuCount
              count={mentionedExperts.length}
              className={styles.mobileOverflowItemCountExpert}
            />
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <ChevronRight size={16} />
          </span>
        </button>
      )}

      {showSkillPicker && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "skill" && styles.mobileOverflowItemActive,
          )}
          onClick={() => openCompactPicker("skill")}
        >
          <span className={styles.mobileOverflowItemMain}>
            <Sparkles size={16} />
            <span>{t("chat.skillPicker", "技能")}</span>
            <PlusMenuCount count={activeSkillSlugs.length} />
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <ChevronRight size={16} />
          </span>
        </button>
      )}

      {showConnectorPicker && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "connector" && styles.mobileOverflowItemActive,
          )}
          onClick={() => openCompactPicker("connector")}
        >
          <span className={styles.mobileOverflowItemMain}>
            <Link2 size={16} />
            <span>{t("connectors.chatPicker", "连接器")}</span>
            <PlusMenuCount count={selectedConnectors.length} />
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <ChevronRight size={16} />
          </span>
        </button>
      )}

      {showKnowledgePicker && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "knowledge" && styles.mobileOverflowItemActive,
          )}
          onClick={() => openCompactPicker("knowledge")}
        >
          <span className={styles.mobileOverflowItemMain}>
            <BookOpen size={16} />
            <span>{t("chat.knowledgePicker", "知识库")}</span>
            <PlusMenuCount count={selectedKnowledgeBaseIds.length} />
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <ChevronRight size={16} />
          </span>
        </button>
      )}

      {showModePicker && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "mode" && styles.mobileOverflowItemActive,
          )}
          title={settingsLockedHint}
          onClick={() => {
            if (lockThreadSettings) return;
            openCompactPicker("mode");
          }}
        >
          <span className={styles.mobileOverflowItemMain}>
            <ModeIcon size={16} />
            <span>{t("chat.conversationMode.picker", "对话模式")}</span>
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <span className={styles.mobileOverflowItemMetaLabel}>
              {showManagedModes
                ? activeSessionMode
                  ? acpSessionModeText(activeSessionMode, i18n.language, "name")
                  : sessionMode
                : t(`chat.conversationMode.${conversationMode}`)}
            </span>
            <ChevronRight size={16} />
          </span>
        </button>
      )}

      {!managed && (
        <button
          type="button"
          className={cx(
            styles.mobileOverflowItem,
            compactPicker === "shortcut" && styles.mobileOverflowItemActive,
          )}
          onClick={() => openCompactPicker("shortcut")}
        >
          <span className={styles.mobileOverflowItemMain}>
            <Zap size={16} />
            <span>{t("shortcut.title", "快捷指令")}</span>
          </span>
          <span className={styles.mobileOverflowItemMeta}>
            <ChevronRight size={16} />
          </span>
        </button>
      )}
    </div>
  );

  return (
    <div className={styles.actionsRow}>
      <div className={styles.secondaryActions}>
        <Popover
          trigger="click"
          placement="topLeft"
          arrow={false}
          open={overflowPopoverOpen}
          overlayClassName={styles.plusMenuPopover}
          content={
            <div className={styles.plusFlyout}>
              {!isMobile || !compactPicker ? (
                <div ref={setPlusMenuEl} className={styles.plusFlyoutMenu}>
                  {renderPlusMenu()}
                </div>
              ) : null}
              {compactPicker ? (
                <div
                  ref={isMobile ? undefined : setPlusPanelEl}
                  className={cx(
                    isMobile && styles.plusFlyoutPanelInPlace,
                    !isMobile && styles.plusFlyoutPanel,
                    !isMobile &&
                      plusPanelAlignBottom &&
                      styles.plusFlyoutPanelAlignBottom,
                  )}
                  style={
                    !isMobile && plusPanelMaxHeight
                      ? { maxHeight: plusPanelMaxHeight }
                      : undefined
                  }
                  data-testid="composer-plus-panel"
                  data-align={plusPanelAlignBottom ? "bottom" : "top"}
                >
                  {isMobile ? (
                    <button
                      type="button"
                      className={styles.compactPickerBack}
                      onClick={closeCompactPicker}
                    >
                      <ChevronLeft size={16} />
                      <span>{compactPickerTitle[compactPicker]}</span>
                    </button>
                  ) : null}
                  <div className={styles.plusFlyoutPanelBody}>
                    {renderPickerBody(compactPicker)}
                  </div>
                </div>
              ) : null}
            </div>
          }
          onOpenChange={(open) => {
            setOverflowPopoverOpen(open);
            if (!open) closeCompactPicker();
          }}
        >
          <Tooltip title={t("chat.composerMore", "更多工具")} mouseEnterDelay={0.4}>
            <button
              className={cx(
                styles.secondaryBtn,
                overflowBadgeCount > 0 && styles.secondaryBtnActive,
              )}
              type="button"
              aria-label={t("chat.composerMore", "更多工具")}
              data-testid="composer-plus"
            >
              <Plus size={17} />
              {overflowBadgeCount > 0 && (
                <span className={styles.toolbarBadge}>{overflowBadgeCount}</span>
              )}
            </button>
          </Tooltip>
        </Popover>
      </div>

      {conversationMode !== "craft" ? (
        <p className={styles.modeHint} data-testid="conversation-mode-hint">
          <ModeIcon size={14} aria-hidden />
          <span>{t(`chat.conversationMode.${conversationMode}Reminder`)}</span>
        </p>
      ) : null}

      <div className={styles.inputActions}>
        {!managed && contextUsedTokens != null && (
          <ContextWindowRing
            usedTokens={contextUsedTokens}
            usageEstimated={false}
            maxTokens={contextMaxTokens}
            agentId={agentId}
            threadId={threadId}
            selectedConnectors={selectedConnectors}
            isMobile={isMobile}
            decisionSaved={decisionSaved}
          />
        )}

        {text.trim().length > 0 && !isMobile && (
          <Tooltip title={t("chat.polish.tooltip", "润色输入")} mouseEnterDelay={0.4}>
            <button
              className={styles.secondaryBtn}
              onClick={onPolish}
              type="button"
              disabled={polishDisabled}
            >
              <Wand2
                size={16}
                className={polishing ? styles.spinIcon : undefined}
              />
            </button>
          </Tooltip>
        )}

        <Tooltip
          title={
            !_sttAvailable
              ? t("voice.sttNotAvailable", "此设备不支持语音输入（需要 HTTPS）")
              : voiceHoldToTalk
              ? recording
                ? t("voice.releaseToStop", "松开结束")
                : t("voice.holdToTalk", "按住说话")
              : recording
              ? t("voice.stopRecording", "停止录音")
              : transcribing
              ? t("voice.transcribing", "识别中…")
              : t("voice.startRecording", "语音输入")
          }
          mouseEnterDelay={0.4}
        >
          <button
            className={cx(
              styles.secondaryBtn,
              (recording || transcribing) && styles.secondaryBtnActive,
            )}
            type="button"
            disabled={disabled || transcribing || !_sttAvailable}
            onClick={voiceHoldToTalk ? undefined : onToggleVoice}
            onPointerDown={
              voiceHoldToTalk
                ? (event) => {
                    event.preventDefault();
                    handleVoicePressStart();
                  }
                : undefined
            }
            onPointerUp={voiceHoldToTalk ? handleVoicePressEnd : undefined}
            onPointerLeave={voiceHoldToTalk ? handleVoicePressEnd : undefined}
            onPointerCancel={voiceHoldToTalk ? handleVoicePressEnd : undefined}
            onContextMenu={
              voiceHoldToTalk ? (event) => event.preventDefault() : undefined
            }
            style={
              voiceHoldToTalk
                ? { touchAction: "none", userSelect: "none" }
                : undefined
            }
          >
            <Mic size={16} />
          </button>
        </Tooltip>

        {(onStartBrowserRecording || onStopBrowserRecording) &&
          browserRecording && (
            <Tooltip
              title={t("browser.recordReplay.stop", "停止浏览器录制")}
              mouseEnterDelay={0.4}
            >
              <button
                className={cx(
                  styles.secondaryBtn,
                  styles.secondaryBtnRecording,
                )}
                type="button"
                disabled={disabled || browserReplayBusy}
                onClick={onStopBrowserRecording}
              >
                <Square size={15} />
              </button>
            </Tooltip>
          )}

        {onReplayBrowserRecording && browserReplayBusy && (
          <Tooltip
            title={
              browserLastRecordingId
                ? t("browser.recordReplay.replay", "回放最近一次浏览器录制")
                : t("browser.recordReplay.noRecording", "请先完成一次浏览器录制")
            }
            mouseEnterDelay={0.4}
          >
            <button
              className={cx(styles.secondaryBtn, styles.secondaryBtnActive)}
              type="button"
              disabled
            >
              {browserReplayBusy ? (
                <Loader2 size={16} className={styles.spinIcon} />
              ) : browserRecording ? (
                <CircleDot size={16} />
              ) : (
                <Play size={16} />
              )}
            </button>
          </Tooltip>
        )}

        {isStreaming ? (
          effectiveCanSend ? (
            <Tooltip title={t("chat.queue.action")} mouseEnterDelay={0.4}>
              <button
                className={styles.sendBtn}
                onClick={handleSubmitAction}
                title={t("chat.queue.action")}
                type="button"
                aria-label={t("chat.queue.action")}
              >
                <Send size={18} />
              </button>
            </Tooltip>
          ) : (
            <Tooltip
              title={
                isTeam
                  ? t("chat.stopTeamHint", {
                      defaultValue:
                        "停止本轮生成；已开始的成员回复可能仍会继续推送",
                    })
                  : t("chat.stop", "Stop")
              }
              mouseEnterDelay={0.4}
            >
              <button
                className={styles.sendBtn}
                onClick={onCancel}
                type="button"
                aria-label={t("chat.stop", "Stop")}
              >
                <Square size={18} />
              </button>
            </Tooltip>
          )
        ) : (
          <button
            className={styles.sendBtn}
            onClick={handleSubmitAction}
            disabled={!effectiveCanSend}
            title={t("chat.send", "Send")}
            type="button"
          >
            <Send size={18} />
          </button>
        )}
      </div>
    </div>
  );
}
