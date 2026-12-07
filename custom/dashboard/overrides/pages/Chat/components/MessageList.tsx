import { type ComponentProps, useMemo } from "react";
import UpstreamMessageList from "@upstream/pages/Chat/components/MessageList.tsx";
import type { ChatAttachment, ChatMessage } from "@/pages/Chat/hooks/useChat";
import ParallelSubagentsStrip, {
  type SubagentRound,
  type SubagentSpeakerBucket,
} from "@custom/components/ParallelSubagentsCard/ParallelSubagentsStrip";

type MessageListProps = ComponentProps<typeof UpstreamMessageList>;

function mergeUniqueAttachments(
  base: ChatAttachment[] | undefined,
  extra: ChatAttachment[],
): ChatAttachment[] | undefined {
  if (extra.length === 0) return base;
  const out: ChatAttachment[] = [...(base ?? [])];
  const seen = new Set(
    out.map((a) => `${a.url}|${a.workspacePath ?? ""}|${a.filename ?? ""}`),
  );
  for (const item of extra) {
    const key = `${item.url}|${item.workspacePath ?? ""}|${item.filename ?? ""}`;
    if (!seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

function mergeUniqueStrings(
  base: string[] | undefined,
  extra: string[],
): string[] | undefined {
  if (extra.length === 0) return base;
  return Array.from(new Set([...(base ?? []), ...extra]));
}

/**
 * Shadow override of upstream `MessageList`:
 * Keeps parallel sub-agent / specialist internal conversations off the main
 * chat stream (preventing multi-agent wall-of-text flooding), aggregates their
 * live status & step counts into a compact `ParallelSubagentsStrip` with an
 * on-demand inspection Drawer, and preserves any deliverable files/attachments
 * or pending HITL approval cards on the main conversation.
 */
export default function MessageList(props: MessageListProps) {
  const hostId = (props.agentId ?? "").trim();
  const liveSet = useMemo(
    () => new Set((props.liveSpeakers ?? []).map((s) => s.trim()).filter(Boolean)),
    [props.liveSpeakers],
  );

  const { mainMessages, rounds, hostLiveSpeakers } = useMemo(() => {
    if (!hostId) {
      return {
        mainMessages: props.messages,
        rounds: [] as SubagentRound[],
        hostLiveSpeakers: props.liveSpeakers,
      };
    }

    const filteredHostLive = (props.liveSpeakers ?? []).filter((s) => {
      const id = s.trim();
      return !id || id === hostId;
    });

    // Partition messages into user-turn segments so each round groups its own subagents
    interface Segment {
      roundIndex: number;
      userMessage: ChatMessage | null;
      items: ChatMessage[];
    }

    const segments: Segment[] = [];
    let current: Segment = { roundIndex: 0, userMessage: null, items: [] };
    for (const msg of props.messages) {
      if (msg.role === "user") {
        if (current.userMessage || current.items.length > 0) {
          segments.push(current);
        }
        current = {
          roundIndex: segments.length,
          userMessage: msg,
          items: [],
        };
      } else {
        current.items.push(msg);
      }
    }
    if (current.userMessage || current.items.length > 0) {
      segments.push(current);
    }

    const outMain: ChatMessage[] = [];
    const outRounds: SubagentRound[] = [];

    segments.forEach((seg, segIdx) => {
      if (seg.userMessage) {
        outMain.push(seg.userMessage);
      }

      const isLatestSegment = segIdx === segments.length - 1;
      const bucketMap = new Map<string, ChatMessage[]>();
      const hostSegMessages: ChatMessage[] = [];
      const subAttachments: ChatAttachment[] = [];
      const subEditedFiles: string[] = [];

      for (const msg of seg.items) {
        const speaker = (msg.speakerAgentId ?? "").trim();
        const isDelegatedSubagent =
          (msg.role === "assistant" || msg.role === "tool") &&
          Boolean(speaker) &&
          speaker !== hostId;

        if (!isDelegatedSubagent) {
          hostSegMessages.push(msg);
          continue;
        }

        // Always surface pending human-in-the-loop approval cards in main chat
        if (msg.hitlData?.status === "pending") {
          hostSegMessages.push(msg);
        }

        if (msg.attachments && msg.attachments.length > 0) {
          subAttachments.push(...msg.attachments);
        }
        if (msg.editedFiles && msg.editedFiles.length > 0) {
          subEditedFiles.push(...msg.editedFiles);
        }

        const list = bucketMap.get(speaker) ?? [];
        list.push(msg);
        bucketMap.set(speaker, list);
      }

      // Include live subagents that just started streaming before emitting first message
      if (isLatestSegment) {
        for (const liveId of liveSet) {
          if (liveId !== hostId && !bucketMap.has(liveId)) {
            bucketMap.set(liveId, []);
          }
        }
      }

      // Re-attach subagent deliverable attachments/editedFiles onto the host's wrap-up turn
      if (
        (subAttachments.length > 0 || subEditedFiles.length > 0) &&
        hostSegMessages.length > 0
      ) {
        let targetHostIdx = -1;
        for (let i = hostSegMessages.length - 1; i >= 0; i -= 1) {
          const candidate = hostSegMessages[i];
          if (candidate.role === "assistant" && !candidate.toolData) {
            targetHostIdx = i;
            break;
          }
        }
        if (targetHostIdx >= 0) {
          const target = hostSegMessages[targetHostIdx];
          hostSegMessages[targetHostIdx] = {
            ...target,
            attachments: mergeUniqueAttachments(
              target.attachments,
              subAttachments,
            ),
            editedFiles: mergeUniqueStrings(target.editedFiles, subEditedFiles),
          };
        }
      }

      outMain.push(...hostSegMessages);

      if (bucketMap.size > 0) {
        const buckets: SubagentSpeakerBucket[] = [];
        for (const [speakerId, msgs] of bucketMap.entries()) {
          const toolCount = msgs.filter(
            (m) => Boolean(m.toolData) || m.role === "tool",
          ).length;
          const msgStreaming = msgs.some((m) => m.status === "streaming");
          const isLive =
            isLatestSegment && (liveSet.has(speakerId) || msgStreaming);
          const hasError = msgs.some(
            (m) => m.status === "error" || Boolean(m.errorInfo),
          );
          buckets.push({
            speakerId,
            messages: msgs,
            toolCount,
            isLive,
            hasError,
          });
        }
        const rawPrompt = (seg.userMessage?.content ?? "").trim();
        outRounds.push({
          roundIndex: seg.roundIndex,
          userPromptPreview:
            rawPrompt.length > 16 ? `${rawPrompt.slice(0, 16)}…` : rawPrompt,
          buckets,
        });
      }
    });

    return {
      mainMessages: outMain,
      rounds: outRounds,
      hostLiveSpeakers: filteredHostLive,
    };
  }, [hostId, liveSet, props.liveSpeakers, props.messages]);

  return (
    <>
      <UpstreamMessageList
        {...props}
        messages={mainMessages}
        liveSpeakers={hostLiveSpeakers}
      />
      {rounds.length > 0 ? (
        <ParallelSubagentsStrip
          rounds={rounds}
          hostAgentId={hostId}
          liveSpeakers={props.liveSpeakers}
        />
      ) : null}
    </>
  );
}
