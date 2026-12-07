import { useCallback, useEffect } from "react";
import type { TFunction } from "i18next";
import { useNavigate } from "react-router-dom";
import type {
  ChatAttachment,
  UserComposerContext,
} from "@/pages/Chat/hooks/useChat";
import {
  isPendingThread,
  syncSessionHitlPolicy,
  type Session,
} from "@/pages/Chat/hooks/useSessions";
import type { HitlSessionPolicy } from "@/pages/Chat/utils/hitlSessionPolicy";
import * as chatStore from "@/pages/Chat/hooks/chatStore";
import {
  EMPTY_CHAT_SESSION_KEY,
  PENDING_THREAD_ID,
} from "@/pages/Chat/constants";
import {
  localDirectoryMissing,
  pinLocalExecution,
} from "@/pages/Chat/localExecution";
import { message } from "@/utils/antdMessage";
import {
  buildComposerContext,
  buildUserMessage,
  resolveTurnModelRef,
} from "@/pages/Chat/utils/chatMessages";
import { parseSkillSlugsInText } from "@/pages/Chat/utils/skillSlash";
import { useProjectWorkspace } from "@custom/context/ProjectWorkspaceContext";

export type { ChatSendOverrides } from "@upstream/pages/Chat/hooks/useChatSend.ts";

interface UseChatSendParams {
  resolvedAgentId: string | null | undefined;
  activeThreadId: string | null;
  selectedModel: string | null;
  selectedConnectors: string[];
  selectedKnowledgeBaseIds: string[];
  selectedTargetAgents?: string[];
  reasoningMode: "auto" | "enabled" | "disabled";
  reasoningEffort: string | null;
  conversationMode?: "ask" | "plan" | "craft";
  sessionMode?: string;
  hitlPolicy?: HitlSessionPolicy;
  defaultModel?: string | null;
  sendMessage: (
    text: string,
    sessionKey: string,
    agentId: string,
    attachments?: ChatAttachment[],
    storeKey?: string,
    modelRef?: string | null,
    mcpServers?: string[] | null,
    knowledgeBaseIds?: string[] | null,
    targetAgentIds?: string[] | null,
    composerContext?: UserComposerContext,
    reasoningMode?: "auto" | "enabled" | "disabled",
    reasoningEffort?: string | null,
    conversationMode?: "ask" | "plan" | "craft" | null,
    hitlPolicy?: HitlSessionPolicy | null,
    sessionMode?: string | null,
  ) => void;
  createSession: () => { session: Session; resolvedId: Promise<string> };
  onAutoRecordingStarted?: (recordingId: string) => void;
  t: TFunction;
}

/**
 * Extends upstream `useChatSend` so a new conversation started inside a Project
 * Workspace awaits `assignThreadToProject(tid, draftProjectId, agent)` BEFORE
 * firing the very first WebSocket `user_turn` (eliminating first-turn race
 * conditions) and pre-checks offline local desktop tunnels with clear UX.
 */
export function useChatSend({
  resolvedAgentId,
  activeThreadId,
  selectedModel,
  selectedConnectors,
  selectedKnowledgeBaseIds,
  selectedTargetAgents = [],
  reasoningMode,
  reasoningEffort,
  conversationMode = "craft",
  sessionMode,
  hitlPolicy,
  defaultModel,
  sendMessage,
  createSession,
  onAutoRecordingStarted,
  t,
}: UseChatSendParams) {
  const navigate = useNavigate();
  const {
    draftProjectId,
    setDraftProjectId,
    draftExecutionMode,
    getProjectById,
    getAssignmentForThread,
    getProjectOnlineState,
    assignThreadToProject,
  } = useProjectWorkspace();

  const handleSend = useCallback(
    (
      text: string,
      attachments?: ChatAttachment[],
      overrides?: import("@upstream/pages/Chat/hooks/useChatSend.ts").ChatSendOverrides,
    ): boolean => {
      const agent = overrides?.agentId ?? resolvedAgentId;
      if (!agent) {
        message.warning(t("chat.pickAgent", "请先选择一个专家"));
        return false;
      }

      const trimmed = text.trim();
      if (!trimmed && !(attachments && attachments.length > 0)) return false;

      const targetThreadId =
        overrides?.threadId !== undefined ? overrides.threadId : activeThreadId;

      if (!targetThreadId && localDirectoryMissing(agent, null)) {
        message.warning(t("chat.remoteExpert.localDirectoryRequired"));
        return false;
      }

      // Pre-flight local workspace tunnel check so users get immediate feedback.
      // Only projects that actually have a bound local folder AND execute in
      // "local" mode require an online desktop tunnel.
      const boundProject = targetThreadId
        ? (() => {
            const assign = getAssignmentForThread(targetThreadId);
            if (!assign || assign.execution_mode === "cloud") return null;
            return getProjectById(assign.project_id);
          })()
        : draftExecutionMode === "cloud"
        ? null
        : getProjectById(draftProjectId);

      if (boundProject && boundProject.bindings.length > 0) {
        const st = getProjectOnlineState(boundProject);
        if (!st.online) {
          message.warning(
            `项目「${boundProject.name}」的本机目录未连接，请打开桌面端并授权该目录，或切换为云端模式后重试。`,
          );
          return false;
        }
      }

      const mode = overrides?.conversationMode ?? conversationMode;
      const policy = overrides?.hitlPolicy ?? hitlPolicy;
      const restricted = mode === "ask" || mode === "plan";
      const connectors = restricted
        ? []
        : overrides?.selectedConnectors ?? selectedConnectors;
      const knowledgeBaseIds =
        overrides?.selectedKnowledgeBaseIds ?? selectedKnowledgeBaseIds;
      const targetAgents = restricted
        ? []
        : overrides?.selectedTargetAgents ?? selectedTargetAgents;
      const modelSelection =
        overrides?.selectedModel !== undefined
          ? overrides.selectedModel
          : selectedModel;

      const composerContext =
        overrides?.composerContext ??
        buildComposerContext({
          skills: restricted ? [] : parseSkillSlugsInText(trimmed),
          connectors,
          knowledgeBaseIds,
          targetAgents,
          selectedModel: modelSelection,
          reasoningMode:
            overrides?.composerContext?.reasoningMode ?? reasoningMode,
          reasoningEffort:
            overrides?.composerContext?.reasoningEffort ?? reasoningEffort,
        });

      const modelOverride =
        overrides?.modelRef !== undefined
          ? overrides.modelRef
          : resolveTurnModelRef(modelSelection, defaultModel);

      const runSend = (tid: string) => {
        sendMessage(
          trimmed,
          "",
          agent,
          attachments,
          tid,
          modelOverride,
          connectors,
          knowledgeBaseIds,
          targetAgents,
          composerContext,
          composerContext?.reasoningMode ?? reasoningMode,
          composerContext?.reasoningEffort ?? reasoningEffort,
          mode,
          policy,
          sessionMode,
        );
      };

      if (targetThreadId) {
        if (isPendingThread(targetThreadId)) {
          message.info(t("chat.creatingSession", "正在创建会话，请稍候"));
          return false;
        }
        runSend(targetThreadId);
        return true;
      }

      const pendingProjectId = draftProjectId;
      const pendingProject = getProjectById(pendingProjectId);
      const pendingExecutionMode: "local" | "cloud" =
        draftExecutionMode === "cloud" || !pendingProject?.bindings?.length
          ? "cloud"
          : "local";
      const userMsg = buildUserMessage(trimmed, attachments, composerContext);
      chatStore.appendUserMessage(EMPTY_CHAT_SESSION_KEY, userMsg);

      const { resolvedId } = createSession();
      const snap = chatStore.getSnapshot(EMPTY_CHAT_SESSION_KEY);
      chatStore.detachSessionKey(PENDING_THREAD_ID);
      chatStore.setMessages(PENDING_THREAD_ID, snap.messages);
      chatStore.clearMessages(EMPTY_CHAT_SESSION_KEY);
      navigate(`/chat/${agent}/${PENDING_THREAD_ID}`);

      void resolvedId.then(async (tid) => {
        if (!tid) {
          chatStore.clearMessages(PENDING_THREAD_ID);
          navigate(`/chat/${agent}`, { replace: true });
          message.error(t("chat.createSessionFailed", "创建会话失败，请重试"));
          return;
        }
        chatStore.renameSessionKey(PENDING_THREAD_ID, tid);
        pinLocalExecution(agent, tid);

        // Bind thread -> project BEFORE dispatching the first WS turn so
        // GlobalProcessor's 0-diff hook sees the assignment immediately!
        if (pendingProjectId) {
          await assignThreadToProject(
            tid,
            pendingProjectId,
            agent,
            pendingExecutionMode,
          );
          setDraftProjectId(null);
        }

        if (policy) syncSessionHitlPolicy(tid, policy);
        chatStore.sendTurn(
          tid,
          trimmed,
          agent,
          "",
          attachments,
          undefined,
          modelOverride,
          tid,
          connectors,
          knowledgeBaseIds,
          targetAgents,
          composerContext?.reasoningMode ?? reasoningMode,
          composerContext?.reasoningEffort ?? reasoningEffort,
          mode,
          policy,
          userMsg.id,
          sessionMode,
        );
        navigate(`/chat/${agent}/${tid}`, { replace: true });
      });
      return true;
    },
    [
      activeThreadId,
      assignThreadToProject,
      conversationMode,
      createSession,
      defaultModel,
      draftExecutionMode,
      draftProjectId,
      getAssignmentForThread,
      getProjectById,
      getProjectOnlineState,
      hitlPolicy,
      navigate,
      reasoningEffort,
      reasoningMode,
      resolvedAgentId,
      selectedConnectors,
      selectedKnowledgeBaseIds,
      selectedModel,
      selectedTargetAgents,
      sendMessage,
      sessionMode,
      setDraftProjectId,
      t,
    ],
  );

  useEffect(() => {
    const consumePending = () => {
      const raw = localStorage.getItem("octop.pendingChatMessage");
      if (!raw) return;
      localStorage.removeItem("octop.pendingChatMessage");

      let textToSend = raw;
      let autoRecord = false;

      try {
        const parsed = JSON.parse(raw) as {
          text?: unknown;
          autoRecord?: unknown;
        };
        if (typeof parsed === "object" && parsed && typeof parsed.text === "string") {
          textToSend = parsed.text;
          autoRecord = Boolean(parsed.autoRecord);
        }
      } catch {
        // Plain text legacy format
      }

      window.setTimeout(() => handleSend(textToSend), 500);

      if (autoRecord) {
        window.setTimeout(async () => {
          try {
            const { browserApi } = await import("@/api/modules/browser");
            const data = await browserApi.startRecording({
              name: activeThreadId
                ? `chat-${activeThreadId}`
                : "skill-recording",
            });
            if (data.ok) {
              if (data.recordingId && onAutoRecordingStarted) {
                onAutoRecordingStarted(data.recordingId);
              }
              const { appendPushMessage } = await import(
                "@/pages/Chat/hooks/chatStore"
              );
              appendPushMessage(t("skillRecord.recordingStartedMessage"));
            }
          } catch {
            // Silently ignore recording start failure
          }
        }, 1500);
      }
    };

    consumePending();
    const handler = () => consumePending();
    window.addEventListener("octop:pending-chat-message", handler);
    return () =>
      window.removeEventListener("octop:pending-chat-message", handler);
  }, [handleSend, activeThreadId, onAutoRecordingStarted, t]);

  return { handleSend };
}
