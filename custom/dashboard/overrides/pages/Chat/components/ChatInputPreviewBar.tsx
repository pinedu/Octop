import type { ReactNode } from "react";
import { Bot, Cpu, Sparkles, Users, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import cx from "classnames";
import UpstreamChatInputPreviewBar from "@upstream/pages/Chat/components/ChatInputPreviewBar.tsx";
import type { ChatAttachment } from "@/pages/Chat/hooks/useChat";
import type { KnowledgeBase } from "@/api/modules/knowledgeBases";
import { useSkillDisplayName } from "@/pages/Agent/Skills/skillDisplayNames";
import {
  CONNECTOR_AVATAR_PRESETS,
  ResourceAvatar,
} from "@/components/AvatarPicker";
import { incomingShareProps } from "@/components/SharedResourceBadge";
import { ConnectorLogo } from "@/pages/Agent/Connectors/connectorDefs";
import { knowledgeIconForName } from "@/pages/KnowledgeBases/knowledgeIcons";
import { skillChipIcon } from "@/pages/Chat/utils/skillChipIcon";
import ExpertAgentAvatar from "@upstream/pages/Chat/components/ExpertAgentAvatar.tsx";
import {
  modelNameLabel,
  type ModelPickerOption,
} from "@/utils/modelOptions";
import { useComposerSelection } from "@custom/context/ComposerSelectionContext";
import { composerTokenKey } from "@custom/utils/composerTokens";
import styles from "./WorkBuddyComposer.module.less";

interface ConnectorItem {
  mcp_server_name: string;
  label: string;
  kind: string;
  default_open?: boolean;
  avatar_icon?: string | null;
  avatar_url?: string | null;
}

interface ChatInputPreviewBarProps {
  attachments: ChatAttachment[];
  uploading: boolean;
  selectedConnectors: string[];
  selectedKnowledgeBaseIds: string[];
  selectedModel?: string | null;
  availableModels?: readonly ModelPickerOption[];
  availableConnectors?: ConnectorItem[];
  availableKnowledgeBases?: KnowledgeBase[];
  onRemoveAttachment: (index: number) => void;
  onConnectorsChange?: (names: string[]) => void;
  onKnowledgeBaseIdsChange?: (ids: string[]) => void;
  onModelChange?: (model: string | null) => void;
}

type SelectedChipVariant =
  | "team"
  | "expert"
  | "skill"
  | "connector"
  | "knowledge"
  | "subagent"
  | "model";

const VARIANT_CLASS: Record<SelectedChipVariant, string> = {
  team: styles.selectedChipTeam,
  expert: styles.selectedChipExpert,
  skill: styles.selectedChipSkill,
  connector: styles.selectedChipConnector,
  knowledge: styles.selectedChipKnowledge,
  subagent: styles.selectedChipSubagent,
  model: styles.selectedChipModel,
};

const EMPTY_STRINGS: string[] = [];

function SelectedCapabilityChip({
  variant,
  kindLabel,
  icon,
  label,
  onRemove,
}: {
  variant: SelectedChipVariant;
  kindLabel?: string;
  icon: ReactNode;
  label: string;
  onRemove?: () => void;
}) {
  const title = kindLabel ? `${kindLabel} · ${label}` : label;
  return (
    <div
      className={cx(
        styles.selectedChip,
        VARIANT_CLASS[variant],
        !onRemove && styles.selectedChipStatic,
      )}
      title={title}
      data-chip-variant={variant}
    >
      <span className={styles.selectedChipIcon}>{icon}</span>
      {kindLabel ? (
        <>
          <span className={styles.selectedChipKind}>{kindLabel}</span>
          <span className={styles.selectedChipSep} aria-hidden />
        </>
      ) : null}
      <span className={styles.selectedChipLabel}>{label}</span>
      {onRemove ? (
        <button
          type="button"
          className={styles.selectedChipRemove}
          onClick={onRemove}
          aria-label={label}
        >
          <X size={12} />
        </button>
      ) : null}
    </div>
  );
}

/**
 * Custom composer preview bar:
 *  - Delegates media/file attachment previews cleanly to upstream `ChatInputPreviewBar`.
 *  - Renders all selected capabilities — Expert Team (`专家团`), Experts (`专家`),
 *    Skills (`技能`), MCP Connectors (`MCP`), and Knowledge Bases (`知识库`) — as
 *    unified, removable selected-state pills instead of raw `/slug` or `@Name` text.
 */
export default function ChatInputPreviewBar({
  attachments,
  uploading,
  selectedConnectors,
  selectedKnowledgeBaseIds,
  availableConnectors,
  availableKnowledgeBases,
  onRemoveAttachment,
  onConnectorsChange,
  onKnowledgeBaseIdsChange,
  selectedModel,
  availableModels,
  onModelChange,
}: ChatInputPreviewBarProps) {
  const { t } = useTranslation();
  const skillDisplayName = useSkillDisplayName();
  const selection = useComposerSelection();

  const tokens = selection?.tokens ?? [];
  const activeTeam = selection?.activeTeam ?? null;
  const availableSkills = selection?.availableSkills ?? [];
  const availableExperts = selection?.availableExperts ?? [];
  const availableAgents = selection?.availableAgents ?? [];
  const availableSubagents = selection?.availableSubagents ?? [];

  const visibleConnectors =
    availableConnectors && onConnectorsChange
      ? selectedConnectors.flatMap((name) => {
          const found = availableConnectors.find(
            (item) => item.mcp_server_name === name,
          );
          return found ? [found] : [];
        })
      : [];

  const visibleKnowledgeBases =
    availableKnowledgeBases && onKnowledgeBaseIdsChange
      ? selectedKnowledgeBaseIds.flatMap((id) => {
          const found = availableKnowledgeBases.find((base) => base.id === id);
          return found ? [found] : [];
        })
      : [];

  const selectedModelValue = (selectedModel || "").trim();
  const showModelChip =
    selectedModelValue.length > 0 &&
    Boolean(onModelChange) &&
    !selection?.hideModelChip;

  const hasAttachments = attachments.length > 0 || uploading;
  const hasChips =
    Boolean(activeTeam) ||
    tokens.length > 0 ||
    visibleConnectors.length > 0 ||
    visibleKnowledgeBases.length > 0 ||
    showModelChip;

  if (!hasAttachments && !hasChips) return null;

  const findExpert = (agentId: string) =>
    availableExperts.find((item) => item.agent_id === agentId) ??
    availableAgents.find((item) => item.agent_id === agentId);

  return (
    <>
      {hasAttachments ? (
        <UpstreamChatInputPreviewBar
          attachments={attachments}
          uploading={uploading}
          selectedConnectors={EMPTY_STRINGS}
          selectedKnowledgeBaseIds={EMPTY_STRINGS}
          selectedModel={null}
          onRemoveAttachment={onRemoveAttachment}
        />
      ) : null}

      {hasChips ? (
        <div
          className={styles.selectedChipBar}
          data-testid="composer-chip-bar"
          aria-label={t("chat.composerContextLabel", "已选能力")}
        >
          {activeTeam ? (
            <SelectedCapabilityChip
              variant="team"
              kindLabel="专家团"
              icon={
                activeTeam.iconUrl ? (
                  <img
                    src={activeTeam.iconUrl}
                    alt=""
                    className={styles.selectedChipIconImg}
                  />
                ) : (
                  <Users size={11} aria-hidden />
                )
              }
              label={activeTeam.name}
              onRemove={activeTeam.onExitTeam}
            />
          ) : null}

          {tokens.map((token) => {
            const key = composerTokenKey(token);
            if (token.kind === "skill") {
              const skill = availableSkills.find(
                (item) => item.slug.toLowerCase() === token.slug.toLowerCase(),
              );
              const resolvedLabel = skill
                ? skillDisplayName(skill)
                : token.fallbackLabel ||
                  skillDisplayName({ slug: token.slug, name: token.slug });
              const displayLabel =
                resolvedLabel.toLowerCase() === token.slug.toLowerCase() &&
                token.fallbackLabel
                  ? token.fallbackLabel
                  : resolvedLabel;
              return (
                <SelectedCapabilityChip
                  key={key}
                  variant="skill"
                  kindLabel={t("chat.skillPicker", "技能")}
                  icon={
                    skill ? (
                      skillChipIcon(skill)
                    ) : (
                      <Sparkles size={11} aria-hidden />
                    )
                  }
                  label={displayLabel}
                  onRemove={() => selection?.removeToken(key)}
                />
              );
            }
            if (token.kind === "expert") {
              const agent = findExpert(token.agentId);
              const label = agent?.name || token.name;
              return (
                <SelectedCapabilityChip
                  key={key}
                  variant="expert"
                  kindLabel={t("chat.expertPicker", "专家")}
                  icon={
                    <ExpertAgentAvatar
                      iconName={agent?.icon_name}
                      iconUrl={agent?.icon_url}
                      color={agent?.color}
                      size={18}
                      iconSize={10}
                      managedRunner={agent?.managed_runner}
                      {...incomingShareProps(agent)}
                    />
                  }
                  label={label}
                  onRemove={() => selection?.removeToken(key)}
                />
              );
            }
            const subagent = availableSubagents.find(
              (item) => item.slug === token.slug,
            );
            const label = subagent?.name || token.slug;
            return (
              <SelectedCapabilityChip
                key={key}
                variant="subagent"
                kindLabel={t("chat.subagentPicker", "子智能体")}
                icon={
                  subagent?.emoji ? (
                    <span aria-hidden>{subagent.emoji}</span>
                  ) : (
                    <Bot size={11} aria-hidden />
                  )
                }
                label={label}
                onRemove={() => selection?.removeToken(key)}
              />
            );
          })}

          {visibleConnectors.map((connector) => (
            <SelectedCapabilityChip
              key={`connector:${connector.mcp_server_name}`}
              variant="connector"
              kindLabel="MCP"
              icon={
                connector.kind === "custom-mcp" &&
                (connector.avatar_url || connector.avatar_icon) ? (
                  <ResourceAvatar
                    url={connector.avatar_url}
                    icon={connector.avatar_icon}
                    presets={CONNECTOR_AVATAR_PRESETS}
                    className={styles.selectedChipIconImg}
                  />
                ) : (
                  <ConnectorLogo kind={connector.kind} size={15} />
                )
              }
              label={connector.label}
              onRemove={() =>
                onConnectorsChange?.(
                  selectedConnectors.filter(
                    (name) => name !== connector.mcp_server_name,
                  ),
                )
              }
            />
          ))}

          {visibleKnowledgeBases.map((kb) => (
            <SelectedCapabilityChip
              key={`knowledge:${kb.id}`}
              variant="knowledge"
              kindLabel={t("chat.knowledgePicker", "知识库")}
              icon={knowledgeIconForName(kb.icon_name, 12)}
              label={kb.name}
              onRemove={() =>
                onKnowledgeBaseIdsChange?.(
                  selectedKnowledgeBaseIds.filter((baseId) => baseId !== kb.id),
                )
              }
            />
          ))}

          {showModelChip ? (
            <SelectedCapabilityChip
              variant="model"
              icon={<Cpu size={12} strokeWidth={2.2} aria-hidden />}
              label={modelNameLabel(selectedModelValue, availableModels)}
              onRemove={() => onModelChange?.(null)}
            />
          ) : null}
        </div>
      ) : null}
    </>
  );
}
