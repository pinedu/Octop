import { useCallback, useEffect, useRef, useState } from "react";
import { useChatComposerResources as useUpstreamChatComposerResources } from "@upstream/pages/Chat/hooks/useChatComposerResources.ts";
import { isPendingThread } from "@/pages/Chat/hooks/useSessions";
import type { ConversationMode } from "@/pages/Chat/utils/conversationMode";
import type { HitlSessionPolicy } from "@/pages/Chat/utils/hitlSessionPolicy";

const EMPTY_IDS: string[] = [];

/**
 * Ensures new draft conversations on the default unbound assistant (`智能助手`)
 * start with ZERO pre-bound connectors or knowledge bases unless the user
 * explicitly picks them in the composer (`+` menu).
 */
export function useChatComposerResources(
  resolvedAgentId: string | null | undefined,
  activeThreadId?: string | null,
  stickyModel?: string | null,
  stickyReasoningMode?: "auto" | "enabled" | "disabled" | null,
  stickyReasoningEffort?: string | null,
  stickyConversationMode?: ConversationMode | null,
  stickyHitlPolicy?: HitlSessionPolicy | null,
  stickySessionMode?: string | null,
  persistThreadSettings = true,
) {
  const upstream = useUpstreamChatComposerResources(
    resolvedAgentId,
    activeThreadId,
    stickyModel,
    stickyReasoningMode,
    stickyReasoningEffort,
    stickyConversationMode,
    stickyHitlPolicy,
    stickySessionMode,
    persistThreadSettings,
  );

  const isDefaultAssistant = Boolean(
    resolvedAgentId && resolvedAgentId.endsWith("-assistant"),
  );
  const isNewDraft = !activeThreadId || isPendingThread(activeThreadId);

  const [connectorsManuallySet, setConnectorsManuallySet] = useState(false);
  const [kbManuallySet, setKbManuallySet] = useState(false);
  const prevKeyRef = useRef<string>("");

  const sessionKey = `${resolvedAgentId ?? ""}::${isNewDraft ? "__draft__" : activeThreadId}`;
  useEffect(() => {
    if (prevKeyRef.current !== sessionKey) {
      prevKeyRef.current = sessionKey;
      setConnectorsManuallySet(false);
      setKbManuallySet(false);
    }
  }, [sessionKey]);

  const {
    handleConnectorsChange: upstreamConnectorsChange,
    handleKnowledgeBaseIdsChange: upstreamKbChange,
  } = upstream;

  const handleConnectorsChange = useCallback(
    (names: string[]) => {
      setConnectorsManuallySet(true);
      upstreamConnectorsChange(names);
    },
    [upstreamConnectorsChange],
  );

  const handleKnowledgeBaseIdsChange = useCallback(
    (ids: string[]) => {
      setKbManuallySet(true);
      upstreamKbChange(ids);
    },
    [upstreamKbChange],
  );

  const suppressAutoConnectors =
    isDefaultAssistant && isNewDraft && !connectorsManuallySet;
  const suppressAutoKb = isDefaultAssistant && isNewDraft && !kbManuallySet;

  return {
    ...upstream,
    selectedConnectors: suppressAutoConnectors
      ? EMPTY_IDS
      : upstream.selectedConnectors,
    selectedKnowledgeBaseIds: suppressAutoKb
      ? EMPTY_IDS
      : upstream.selectedKnowledgeBaseIds,
    handleConnectorsChange,
    handleKnowledgeBaseIdsChange,
  };
}
