import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
  type ComponentProps,
} from "react";
import { useNavigate } from "react-router-dom";
import { Popover } from "antd";
import { Check, ChevronDown } from "lucide-react";
import cx from "classnames";
import UpstreamChatInput, {
  type ChatInputHandle,
} from "@upstream/pages/Chat/components/ChatInput.tsx";
import type { ChatAttachment } from "@/pages/Chat/hooks/useChat";
import type { EnqueueChatItemInput } from "@/pages/Chat/hooks/useChatMessageQueue";
import { readInputDraft, writeInputDraft } from "@/pages/Chat/hooks/chatStore";
import {
  buildComposerContext,
  resolveTurnModelRef,
} from "@/pages/Chat/utils/chatMessages";
import { ensureExpertMentions } from "@/pages/Chat/utils/expertMention";
import type { SkillTokenRef } from "@/pages/Chat/utils/skillSlash";
import { useSkillDisplayName } from "@/pages/Agent/Skills/skillDisplayNames";
import { useAgent } from "@/context/AgentContext";
import {
  EMPTY_CHAT_SESSION_KEY,
  PENDING_THREAD_ID,
} from "@/pages/Chat/constants";
import { modelOptionLabel, modelOptionValue } from "@/utils/modelOptions";
import { teamMemberChatOption } from "@/utils/teamAgent";
import ProjectWorkspaceBar from "@custom/components/ProjectWorkspaceBar";
import {
  ComposerSelectionContext,
  type ActiveTeamSelection,
  type ComposerSelectionContextValue,
} from "@custom/context/ComposerSelectionContext";
import {
  addComposerTokens,
  composeWireText,
  readDraftTokens,
  removeComposerToken,
  splitComposerTokens,
  toggleComposerToken,
  writeDraftTokens,
  type ComposerToken,
  type ComposerTokenRefs,
} from "@custom/utils/composerTokens";
import {
  findDefaultGeneralAssistant,
  isBuiltinTeamMemberId,
  isDefaultGeneralAssistant,
} from "@custom/utils/teamMemberGuard";
import styles from "./WorkBuddyComposer.module.less";

export type { ChatInputHandle };

type ChatInputProps = ComponentProps<typeof UpstreamChatInput>;

interface QuickCapabilityPill {
  key: string;
  label: string;
  prompt: string;
  skillSlug?: string;
}

const WORKBUDDY_QUICK_PILLS: readonly QuickCapabilityPill[] = [
  {
    key: "data",
    label: "分析数据",
    prompt: "请帮我分析以下数据并提炼核心结论与风险点：",
  },
  {
    key: "daily",
    label: "劳资日报",
    skillSlug: "daily-report-builder",
    prompt: "请帮我生成今日项目劳资日报",
  },
  {
    key: "weekly",
    label: "劳资周报",
    skillSlug: "weekly-report-builder",
    prompt: "请帮我汇总生成本周项目劳资周报",
  },
  {
    key: "monthly",
    label: "劳资月报",
    skillSlug: "month-report-builder",
    prompt: "请帮我汇总生成本月项目劳资月报",
  },
  {
    key: "wage-judge",
    label: "超欠付判定",
    skillSlug: "wage-pay-judge",
    prompt: "请帮我进行农民工工资超欠付核算与判定",
  },
  {
    key: "research",
    label: "深度研究",
    prompt: "请围绕以下业务或政策课题进行深度调研分析：",
  },
];

const QUICK_PILL_SKILL_SLUGS = new Set(
  WORKBUDDY_QUICK_PILLS.flatMap((pill) =>
    pill.skillSlug ? [pill.skillSlug] : [],
  ),
);

const QUICK_PILL_FALLBACK_SKILL_REFS: SkillTokenRef[] =
  WORKBUDDY_QUICK_PILLS.flatMap((pill) =>
    pill.skillSlug ? [{ slug: pill.skillSlug, label: pill.label }] : [],
  );

function isEmptyDraftSession(threadId: string | null | undefined): boolean {
  return (
    !threadId ||
    threadId === EMPTY_CHAT_SESSION_KEY ||
    threadId === PENDING_THREAD_ID
  );
}

/**
 * WorkBuddy-inspired Chat Composer:
 *  - Starts completely unbound by default (no Expert Team, no Skills, no Connectors pre-attached)
 *  - Shows selected Skills, MCP Connectors, Experts, Expert Teams, and Knowledge Bases as
 *    styled removable pills instead of raw `/slug` or `@Name` characters in the textarea
 *  - Shows clean capability quick pills + peeking mascot above the composer on empty default drafts
 *  - Houses the white input card inside a subtle tray with WorkBuddy group selector and tool access mode
 */
const ChatInput = forwardRef<ChatInputHandle, ChatInputProps>(
  function ZeronWorkBuddyChatInput(props, ref) {
    const innerRef = useRef<ChatInputHandle | null>(null);
    const navigate = useNavigate();
    const skillDisplayName = useSkillDisplayName();
    const { agents, setActiveAgent } = useAgent();
    const [modelPopoverOpen, setModelPopoverOpen] = useState(false);

    const isBridgeAgent = Boolean(props.agentId?.startsWith("bridge:"));

    const activeAgent = useMemo(
      () => agents.find((a) => a.agent_id === props.agentId) ?? null,
      [agents, props.agentId],
    );

    const isDefaultAssistant = isDefaultGeneralAssistant(activeAgent);
    const showQuickPills =
      !isBridgeAgent &&
      isEmptyDraftSession(props.threadId) &&
      !props.isStreaming &&
      isDefaultAssistant;

    // Filter out any internal team-only specialists so `@` / `+` only offers
    // real standalone experts.
    const standaloneExperts = useMemo(
      () =>
        (props.availableExperts ?? []).filter(
          (item) => !isBuiltinTeamMemberId(item.agent_id),
        ),
      [props.availableExperts],
    );

    const allExpertOptions = useMemo(() => {
      const seen = new Set<string>();
      const out: NonNullable<ChatInputProps["availableExperts"]> = [];
      const memberOptions = (activeAgent?.members ?? []).map(
        teamMemberChatOption,
      );
      for (const item of [
        ...(props.availableExperts ?? []),
        ...(props.availableAgents ?? []),
        ...memberOptions,
      ]) {
        if (item.agent_id === props.agentId || seen.has(item.agent_id)) {
          continue;
        }
        seen.add(item.agent_id);
        out.push(item);
      }
      return out;
    }, [
      props.availableExperts,
      props.availableAgents,
      props.agentId,
      activeAgent?.members,
    ]);

    const tokenRefs = useMemo<ComposerTokenRefs>(() => {
      const seenSkills = new Set<string>();
      const skillRefs: SkillTokenRef[] = [];
      for (const skill of props.availableSkills ?? []) {
        const slug = skill.slug.trim().toLowerCase();
        if (!slug || seenSkills.has(slug)) continue;
        seenSkills.add(slug);
        skillRefs.push({
          slug: skill.slug,
          label: skillDisplayName(skill),
          emoji: skill.emoji,
        });
      }
      for (const fallback of QUICK_PILL_FALLBACK_SKILL_REFS) {
        if (!seenSkills.has(fallback.slug)) {
          seenSkills.add(fallback.slug);
          skillRefs.push(fallback);
        }
      }
      return {
        skills: skillRefs,
        experts: allExpertOptions,
        subagents: props.availableSubagents ?? [],
      };
    }, [
      props.availableSkills,
      props.availableSubagents,
      allExpertOptions,
      skillDisplayName,
    ]);

    const tokenRefsRef = useRef(tokenRefs);
    tokenRefsRef.current = tokenRefs;

    const initialSplit = useMemo(() => {
      if (props.initialText) {
        return splitComposerTokens(props.initialText, tokenRefs);
      }
      const savedDraft = readInputDraft(props.agentId, props.threadId);
      const savedTokens = readDraftTokens(props.agentId, props.threadId);
      if (savedDraft) {
        const split = splitComposerTokens(savedDraft, tokenRefs);
        if (split.tokens.length > 0) {
          writeInputDraft(props.agentId, props.threadId, split.text);
        }
        return {
          tokens: addComposerTokens(savedTokens, split.tokens),
          text: split.text,
        };
      }
      return { tokens: savedTokens, text: "" };
      // Hydrate initial selection once on mount.
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    const [tokens, setTokens] = useState<ComposerToken[]>(
      () => initialSplit.tokens,
    );
    const tokensRef = useRef(tokens);
    tokensRef.current = tokens;

    const submittedInTickRef = useRef(false);
    const prevComposerKeyRef = useRef(
      `${props.agentId ?? ""}:${props.threadId ?? ""}`,
    );
    const prevInitialTextPropRef = useRef(props.initialText ?? "");

    // Sync cleaned initialText whenever parent passes a fresh prefill string.
    const cleanedInitialText = useMemo(() => {
      if (!props.initialText) return "";
      return splitComposerTokens(props.initialText, tokenRefs).text;
    }, [props.initialText, tokenRefs]);

    useEffect(() => {
      const raw = props.initialText ?? "";
      if (!raw || raw === prevInitialTextPropRef.current) return;
      prevInitialTextPropRef.current = raw;
      const split = splitComposerTokens(raw, tokenRefsRef.current);
      if (split.tokens.length > 0) {
        setTokens(split.tokens);
      }
    }, [props.initialText]);

    // Restore per-thread chip selection when switching agents or threads.
    useEffect(() => {
      const composerKey = `${props.agentId ?? ""}:${props.threadId ?? ""}`;
      if (composerKey === prevComposerKeyRef.current) return;
      prevComposerKeyRef.current = composerKey;
      prevInitialTextPropRef.current = props.initialText ?? "";

      const savedTokens = readDraftTokens(props.agentId, props.threadId);
      const savedDraft = readInputDraft(props.agentId, props.threadId);
      if (savedDraft) {
        const split = splitComposerTokens(savedDraft, tokenRefsRef.current);
        if (split.tokens.length > 0) {
          writeInputDraft(props.agentId, props.threadId, split.text);
          setTokens(addComposerTokens(savedTokens, split.tokens));
          innerRef.current?.setPrefillText(split.text);
          return;
        }
      }
      setTokens(savedTokens);
    }, [props.agentId, props.threadId, props.initialText]);

    // Persist selected chips alongside the draft text.
    useEffect(() => {
      if (!props.agentId) return;
      const timer = window.setTimeout(() => {
        writeDraftTokens(props.agentId, props.threadId, tokens);
      }, 250);
      return () => window.clearTimeout(timer);
    }, [tokens, props.agentId, props.threadId]);

    const focusComposer = useCallback(() => {
      requestAnimationFrame(() => {
        innerRef.current?.focusComposer();
      });
    }, []);

    useImperativeHandle(
      ref,
      () => ({
        setPrefillText: (rawText: string) => {
          const split = splitComposerTokens(rawText, tokenRefsRef.current);
          setTokens(split.tokens);
          innerRef.current?.setPrefillText(split.text);
        },
        setPrefillComposer: (
          rawText: string,
          attachments?: ChatAttachment[],
        ) => {
          const split = splitComposerTokens(rawText, tokenRefsRef.current);
          setTokens(split.tokens);
          innerRef.current?.setPrefillComposer(split.text, attachments);
        },
        focusComposer: () => innerRef.current?.focusComposer(),
      }),
      [],
    );

    const wrappedOnSend = useCallback(
      (text: string, attachments?: ChatAttachment[]) => {
        submittedInTickRef.current = true;
        const wireText = composeWireText(tokensRef.current, text.trim()).trim();
        if (!wireText && !(attachments && attachments.length > 0)) return;
        props.onSend(wireText, attachments);
        setTokens([]);
        writeDraftTokens(props.agentId, props.threadId, []);
      },
      [props.onSend, props.agentId, props.threadId],
    );

    const wrappedOnQueue = useCallback(
      (item: EnqueueChatItemInput) => {
        if (!props.onQueue) return "empty" as const;
        submittedInTickRef.current = true;
        const currentTokens = tokensRef.current;
        const wireText = composeWireText(
          currentTokens,
          item.text.trim(),
        ).trim();
        const extraSkills = currentTokens
          .filter(
            (token): token is Extract<ComposerToken, { kind: "skill" }> =>
              token.kind === "skill",
          )
          .map((token) => token.slug);
        const extraExperts = currentTokens
          .filter(
            (token): token is Extract<ComposerToken, { kind: "expert" }> =>
              token.kind === "expert",
          )
          .map((token) => token.agentId);
        const mergedCtx = buildComposerContext({
          skills: [
            ...new Set([
              ...extraSkills,
              ...(item.composerContext?.skills ?? []),
            ]),
          ],
          connectors:
            item.composerContext?.connectors ?? props.selectedConnectors,
          knowledgeBaseIds:
            item.composerContext?.knowledgeBaseIds ??
            props.selectedKnowledgeBaseIds,
          targetAgents: [
            ...new Set([
              ...extraExperts,
              ...(item.composerContext?.targetAgents ?? []),
            ]),
          ],
          selectedModel: item.composerContext?.model ?? props.selectedModel,
          reasoningMode:
            item.composerContext?.reasoningMode ?? props.reasoningMode,
          reasoningEffort:
            item.composerContext?.reasoningEffort ?? props.reasoningEffort,
        });
        const result = props.onQueue({
          ...item,
          text: wireText,
          composerContext: mergedCtx,
        });
        if (result === "ok") {
          setTokens([]);
          writeDraftTokens(props.agentId, props.threadId, []);
        }
        return result;
      },
      [
        props.onQueue,
        props.agentId,
        props.threadId,
        props.selectedConnectors,
        props.selectedKnowledgeBaseIds,
        props.selectedModel,
        props.reasoningMode,
        props.reasoningEffort,
      ],
    );

    const wrappedOnReclaimQueued = useCallback(
      (id: string) => {
        if (!props.onReclaimQueued) return null;
        const item = props.onReclaimQueued(id);
        if (!item) return null;
        const ctx = item.composerContext;
        const rawText =
          ctx?.targetAgents && ctx.targetAgents.length > 0
            ? ensureExpertMentions(
                item.text,
                ctx.targetAgents,
                allExpertOptions,
              )
            : item.text;
        const split = splitComposerTokens(rawText, tokenRefsRef.current);
        setTokens(split.tokens);
        return {
          ...item,
          text: split.text,
          composerContext: ctx
            ? { ...ctx, targetAgents: undefined }
            : undefined,
        };
      },
      [props.onReclaimQueued, allExpertOptions],
    );

    const wrappedOnComposerCleared = useCallback(() => {
      setTokens([]);
      writeDraftTokens(props.agentId, props.threadId, []);
      props.onComposerCleared?.();
    }, [props.agentId, props.threadId, props.onComposerCleared]);

    const submitTokensOnly = useCallback(() => {
      if (props.disabled || tokensRef.current.length === 0) return;
      if ((props.isStreaming && !props.isTeam) || props.holdSend) {
        if (!props.onQueue) return;
        wrappedOnQueue({
          text: "",
          modelRef: resolveTurnModelRef(
            props.selectedModel,
            props.defaultModel,
          ),
        });
        return;
      }
      wrappedOnSend("");
    }, [
      props.disabled,
      props.isStreaming,
      props.isTeam,
      props.holdSend,
      props.onQueue,
      props.selectedModel,
      props.defaultModel,
      wrappedOnQueue,
      wrappedOnSend,
    ]);

    const consumeSubmittedFlag = useCallback(() => {
      const value = submittedInTickRef.current;
      submittedInTickRef.current = false;
      return value;
    }, []);

    const toggleSkill = useCallback(
      (slug: string, fallbackLabel?: string) => {
        const normalized = slug.trim().toLowerCase();
        if (!normalized) return;
        setTokens((prev) =>
          toggleComposerToken(prev, {
            kind: "skill",
            slug: normalized,
            ...(fallbackLabel ? { fallbackLabel } : {}),
          }),
        );
        focusComposer();
      },
      [focusComposer],
    );

    const selectSkill = useCallback((slug: string, fallbackLabel?: string) => {
      const normalized = slug.trim().toLowerCase();
      if (!normalized) return;
      setTokens((prev) =>
        addComposerTokens(prev, [
          {
            kind: "skill",
            slug: normalized,
            ...(fallbackLabel ? { fallbackLabel } : {}),
          },
        ]),
      );
    }, []);

    const toggleExpert = useCallback(
      (agent: NonNullable<ChatInputProps["availableExperts"]>[number]) => {
        setTokens((prev) =>
          toggleComposerToken(prev, {
            kind: "expert",
            agentId: agent.agent_id,
            name: agent.name,
          }),
        );
        focusComposer();
      },
      [focusComposer],
    );

    const selectExpert = useCallback(
      (agent: NonNullable<ChatInputProps["availableExperts"]>[number]) => {
        setTokens((prev) =>
          addComposerTokens(prev, [
            {
              kind: "expert",
              agentId: agent.agent_id,
              name: agent.name,
            },
          ]),
        );
      },
      [],
    );

    const toggleSubagent = useCallback(
      (subagent: NonNullable<ChatInputProps["availableSubagents"]>[number]) => {
        setTokens((prev) =>
          toggleComposerToken(prev, {
            kind: "subagent",
            slug: subagent.slug,
          }),
        );
        focusComposer();
      },
      [focusComposer],
    );

    const selectSubagent = useCallback(
      (subagent: NonNullable<ChatInputProps["availableSubagents"]>[number]) => {
        setTokens((prev) =>
          addComposerTokens(prev, [
            {
              kind: "subagent",
              slug: subagent.slug,
            },
          ]),
        );
      },
      [],
    );

    const removeToken = useCallback(
      (key: string) => {
        setTokens((prev) => removeComposerToken(prev, key));
        focusComposer();
      },
      [focusComposer],
    );

    const removeLastToken = useCallback(() => {
      if (tokensRef.current.length === 0) return false;
      setTokens((prev) => prev.slice(0, -1));
      return true;
    }, []);

    const activeTeam = useMemo<ActiveTeamSelection | null>(() => {
      if (!activeAgent || activeAgent.kind !== "team") return null;
      const defaultAssistant = findDefaultGeneralAssistant(agents);
      return {
        agentId: activeAgent.agent_id,
        name: activeAgent.name,
        iconUrl: activeAgent.icon_url,
        iconName: activeAgent.icon_name,
        color: activeAgent.color,
        onExitTeam:
          defaultAssistant &&
          defaultAssistant.agent_id !== activeAgent.agent_id
            ? () => {
                setActiveAgent(defaultAssistant.agent_id);
                navigate(`/chat/${defaultAssistant.agent_id}`);
              }
            : undefined,
      };
    }, [activeAgent, agents, setActiveAgent, navigate]);

    const showModelSelector =
      !isBridgeAgent &&
      !props.managed &&
      Boolean(props.onModelChange) &&
      (props.availableModels?.length ?? 0) > 0;

    const selectionValue = useMemo<ComposerSelectionContextValue>(
      () => ({
        tokens,
        activeTeam,
        availableSkills: props.availableSkills ?? [],
        availableExperts: allExpertOptions,
        availableAgents: props.availableAgents ?? [],
        availableSubagents: props.availableSubagents ?? [],
        hideModelChip: showModelSelector,
        toggleSkill,
        toggleExpert,
        toggleSubagent,
        selectSkill,
        selectExpert,
        selectSubagent,
        removeToken,
        removeLastToken,
        submitTokensOnly,
        consumeSubmittedFlag,
        focusComposer,
      }),
      [
        tokens,
        activeTeam,
        props.availableSkills,
        allExpertOptions,
        props.availableAgents,
        props.availableSubagents,
        showModelSelector,
        toggleSkill,
        toggleExpert,
        toggleSubagent,
        selectSkill,
        selectExpert,
        selectSubagent,
        removeToken,
        removeLastToken,
        submitTokensOnly,
        consumeSubmittedFlag,
        focusComposer,
      ],
    );

    const currentModelLabel = useMemo(() => {
      const models = props.availableModels ?? [];
      if (props.selectedModel) {
        const found = models.find(
          (m) => modelOptionValue(m) === props.selectedModel,
        );
        if (found) return modelOptionLabel(found);
        const parts = props.selectedModel.split("/");
        return parts[parts.length - 1] || props.selectedModel;
      }
      if (models.length > 0) {
        return modelOptionLabel(models[0]);
      }
      return "自动选择模型";
    }, [props.availableModels, props.selectedModel]);

    const handlePillClick = (pill: QuickCapabilityPill) => {
      if (pill.skillSlug) {
        setTokens((prev) =>
          addComposerTokens(
            prev.filter(
              (item) =>
                !(
                  item.kind === "skill" &&
                  QUICK_PILL_SKILL_SLUGS.has(item.slug.toLowerCase())
                ),
            ),
            [
              {
                kind: "skill",
                slug: pill.skillSlug!,
                fallbackLabel: pill.label,
              },
            ],
          ),
        );
      } else {
        setTokens((prev) =>
          prev.filter(
            (item) =>
              !(
                item.kind === "skill" &&
                QUICK_PILL_SKILL_SLUGS.has(item.slug.toLowerCase())
              ),
          ),
        );
      }
      innerRef.current?.setPrefillText(pill.prompt);
      innerRef.current?.focusComposer();
    };

    const sharedUpstreamProps: ChatInputProps = {
      ...props,
      initialText: cleanedInitialText,
      onSend: wrappedOnSend,
      onQueue: props.onQueue ? wrappedOnQueue : undefined,
      onReclaimQueued: props.onReclaimQueued
        ? wrappedOnReclaimQueued
        : undefined,
      onComposerCleared: wrappedOnComposerCleared,
    };

    if (isBridgeAgent) {
      return (
        <ComposerSelectionContext.Provider value={selectionValue}>
          <UpstreamChatInput {...sharedUpstreamProps} ref={innerRef} />
        </ComposerSelectionContext.Provider>
      );
    }

    return (
      <ComposerSelectionContext.Provider value={selectionValue}>
        <div className={styles.workbuddyComposerRoot}>
          <div className={styles.workbuddyContainer}>
            {showQuickPills ? (
              <div className={styles.quickHeaderRow}>
                <div className={styles.quickPillsList}>
                  {WORKBUDDY_QUICK_PILLS.map((pill) => {
                    const pillActive = Boolean(
                      pill.skillSlug &&
                        tokens.some(
                          (item) =>
                            item.kind === "skill" &&
                            item.slug.toLowerCase() === pill.skillSlug,
                        ),
                    );
                    return (
                      <button
                        key={pill.key}
                        type="button"
                        className={cx(
                          styles.quickPill,
                          pillActive && styles.quickPillActive,
                        )}
                        aria-pressed={pill.skillSlug ? pillActive : undefined}
                        onClick={() => handlePillClick(pill)}
                      >
                        <span>{pill.label}</span>
                      </button>
                    );
                  })}
                </div>
                <img
                  src="/octop-mascot-peek.webp"
                  alt=""
                  aria-label="ZERON 薪莫愁"
                  draggable={false}
                  className={styles.peekingMascot}
                />
              </div>
            ) : null}

            <div className={styles.trayShell}>
              <div className={styles.whiteCardHost}>
                <UpstreamChatInput
                  {...sharedUpstreamProps}
                  ref={innerRef}
                  leading={null}
                  onHitlPolicyChange={undefined}
                  availableExperts={standaloneExperts}
                  availableSubagents={undefined}
                />
              </div>

              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 8,
                }}
              >
                <ProjectWorkspaceBar
                  agentId={props.agentId}
                  threadId={props.threadId}
                  hitlPolicy={props.hitlPolicy}
                  onHitlPolicyChange={props.onHitlPolicyChange}
                  lockThreadSettings={props.lockThreadSettings}
                />

                {showModelSelector ? (
                  <div className={styles.trayRightSlot}>
                    <Popover
                      trigger="click"
                      placement="topRight"
                      arrow={false}
                      open={props.lockThreadSettings ? false : modelPopoverOpen}
                      onOpenChange={
                        props.lockThreadSettings
                          ? undefined
                          : setModelPopoverOpen
                      }
                      content={
                        <div className={styles.modelMenuWrap}>
                          <button
                            type="button"
                            className={cx(
                              styles.modelMenuItem,
                              !props.selectedModel &&
                                styles.modelMenuItemActive,
                            )}
                            onClick={() => {
                              props.onModelChange?.(null);
                              setModelPopoverOpen(false);
                            }}
                          >
                            <span>自动匹配最优模型</span>
                            {!props.selectedModel ? (
                              <Check size={15} style={{ color: "#10b981" }} />
                            ) : null}
                          </button>
                          {(props.availableModels ?? []).map((model) => {
                            const val = modelOptionValue(model);
                            const label = modelOptionLabel(model);
                            const active = props.selectedModel === val;
                            return (
                              <button
                                key={val}
                                type="button"
                                className={cx(
                                  styles.modelMenuItem,
                                  active && styles.modelMenuItemActive,
                                )}
                                onClick={() => {
                                  props.onModelChange?.(val);
                                  setModelPopoverOpen(false);
                                }}
                              >
                                <span className={styles.modelPillText}>
                                  {label}
                                </span>
                                {active ? (
                                  <Check
                                    size={15}
                                    style={{ color: "#10b981" }}
                                  />
                                ) : null}
                              </button>
                            );
                          })}
                        </div>
                      }
                    >
                      <button
                        type="button"
                        className={styles.modelPillBtn}
                        disabled={props.lockThreadSettings}
                      >
                        <span className={styles.modelPillBadge}>Z</span>
                        <span className={styles.modelPillText}>
                          {currentModelLabel}
                        </span>
                        <ChevronDown
                          size={13}
                          style={{
                            color: "var(--fn-text-tertiary, #9ca3af)",
                            flexShrink: 0,
                          }}
                        />
                      </button>
                    </Popover>
                  </div>
                ) : null}
              </div>
            </div>
          </div>
        </div>
      </ComposerSelectionContext.Provider>
    );
  },
);

export default ChatInput;
