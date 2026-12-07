import { useMemo, useState } from "react";
import { Drawer, Segmented, Select } from "antd";
import { ChevronRight, Loader2, Network } from "lucide-react";
import cx from "classnames";
import type { ChatMessage } from "@/pages/Chat/hooks/useChat";
import AssistantTurnView from "@/pages/Chat/components/AssistantTurnView";
import { useAgent } from "@/context/AgentContext";
import { resolveSpeakerFace } from "@/utils/teamAgent";
import { rewritePeerSpeakerId } from "@/utils/remoteExpert";
import { publicUrl } from "@/utils/publicUrl";
import styles from "./index.module.less";

export interface SubagentSpeakerBucket {
  speakerId: string;
  messages: ChatMessage[];
  toolCount: number;
  isLive: boolean;
  hasError: boolean;
}

export interface SubagentRound {
  roundIndex: number;
  userPromptPreview: string;
  buckets: SubagentSpeakerBucket[];
}

interface ParallelSubagentsStripProps {
  rounds: SubagentRound[];
  hostAgentId?: string | null;
  liveSpeakers?: ReadonlyArray<string>;
}

function shortMemberName(raw: string): string {
  const idx = raw.indexOf("·");
  return (idx > 0 ? raw.slice(0, idx) : raw).trim();
}

export default function ParallelSubagentsStrip({
  rounds,
  hostAgentId,
  liveSpeakers = [],
}: ParallelSubagentsStripProps) {
  const { agents, activeAgent } = useAgent();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedRoundIdx, setSelectedRoundIdx] = useState<number | null>(null);
  const [selectedSpeaker, setSelectedSpeaker] = useState<string | null>(null);

  const effectiveRound = useMemo(() => {
    if (rounds.length === 0) return null;
    if (selectedRoundIdx !== null) {
      const found = rounds.find((r) => r.roundIndex === selectedRoundIdx);
      if (found) return found;
    }
    return rounds[rounds.length - 1];
  }, [rounds, selectedRoundIdx]);

  const latestRound = rounds[rounds.length - 1] ?? null;

  const resolveFace = (speakerId: string) => {
    const normalized =
      rewritePeerSpeakerId(hostAgentId ?? activeAgent?.agent_id, speakerId) ||
      speakerId;
    const face = resolveSpeakerFace(agents, activeAgent?.members, normalized);
    const firstMsgFace = effectiveRound?.buckets
      .find((b) => b.speakerId === speakerId)
      ?.messages.find((m) => m.speakerFace)?.speakerFace;
    const fullName = face?.name || firstMsgFace?.name || speakerId;
    const rawIconUrl = face?.icon_url || firstMsgFace?.iconUrl || null;
    const iconUrl =
      rawIconUrl && rawIconUrl.startsWith("/") && !rawIconUrl.startsWith("/api/")
        ? publicUrl(rawIconUrl.slice(1))
        : rawIconUrl;
    return {
      fullName,
      shortName: shortMemberName(fullName),
      iconUrl,
    };
  };

  if (!latestRound || latestRound.buckets.length === 0) {
    return null;
  }

  const activeBucket =
    effectiveRound?.buckets.find((b) => b.speakerId === selectedSpeaker) ??
    effectiveRound?.buckets[0] ??
    null;

  const anyLive = latestRound.buckets.some((b) => b.isLive);

  return (
    <>
      <div className={styles.stripWrap}>
        <div className={styles.stripLeft}>
          <span className={styles.stripLabel}>
            <Network size={14} style={{ color: "var(--zeron-sapphire, #1677ff)" }} />
            <span>
              {anyLive
                ? `子智能体并行协同中（${latestRound.buckets.length}）`
                : `已完成 ${latestRound.buckets.length} 位子智能体协同分析`}
            </span>
          </span>

          <div className={styles.pillsRow}>
            {latestRound.buckets.map((bucket) => {
              const face = resolveFace(bucket.speakerId);
              return (
                <button
                  key={bucket.speakerId}
                  type="button"
                  className={cx(
                    styles.agentPill,
                    bucket.isLive && styles.agentPillLive,
                  )}
                  onClick={() => {
                    setSelectedRoundIdx(latestRound.roundIndex);
                    setSelectedSpeaker(bucket.speakerId);
                    setDrawerOpen(true);
                  }}
                  title={`点击查看「${face.fullName}」的详细执行记录`}
                >
                  {face.iconUrl ? (
                    <img
                      src={face.iconUrl}
                      alt={face.shortName}
                      className={styles.pillAvatar}
                    />
                  ) : null}
                  <span>{face.shortName}</span>
                  {bucket.toolCount > 0 ? (
                    <span className={styles.pillMeta}>
                      {bucket.toolCount} 步
                    </span>
                  ) : null}
                  {bucket.isLive ? (
                    <Loader2 size={12} className={styles.pillSpinner} />
                  ) : (
                    <span
                      className={cx(
                        styles.pillDot,
                        bucket.hasError
                          ? styles.pillDotError
                          : styles.pillDotDone,
                      )}
                    />
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <button
          type="button"
          className={styles.inspectBtn}
          onClick={() => {
            setSelectedRoundIdx(latestRound.roundIndex);
            if (
              !selectedSpeaker ||
              !latestRound.buckets.some((b) => b.speakerId === selectedSpeaker)
            ) {
              setSelectedSpeaker(latestRound.buckets[0]?.speakerId ?? null);
            }
            setDrawerOpen(true);
          }}
        >
          <span>查看子智能体详情</span>
          <ChevronRight size={13} />
        </button>
      </div>

      <Drawer
        title="子智能体并行协同详情"
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        width={680}
        destroyOnClose={false}
      >
        {effectiveRound ? (
          <>
            <div className={styles.drawerToolbar}>
              <Segmented
                value={activeBucket?.speakerId ?? ""}
                onChange={(val) => setSelectedSpeaker(String(val))}
                options={effectiveRound.buckets.map((b) => {
                  const face = resolveFace(b.speakerId);
                  return {
                    value: b.speakerId,
                    label: `${face.shortName}${b.isLive ? " (执行中)" : ""}`,
                  };
                })}
              />
              {rounds.length > 1 ? (
                <Select
                  size="small"
                  style={{ width: 190 }}
                  value={effectiveRound.roundIndex}
                  onChange={(val) => {
                    setSelectedRoundIdx(val);
                    const nextRound = rounds.find((r) => r.roundIndex === val);
                    setSelectedSpeaker(nextRound?.buckets[0]?.speakerId ?? null);
                  }}
                  options={rounds.map((r, idx) => ({
                    value: r.roundIndex,
                    label: `第 ${idx + 1} 轮：${r.userPromptPreview || "协同任务"}`,
                  }))}
                />
              ) : null}
            </div>

            {activeBucket ? (
              <div className={styles.drawerBody}>
                <AssistantTurnView
                  messages={activeBucket.messages}
                  agentId={hostAgentId}
                  isTurnInProgress={activeBucket.isLive}
                  afterLatestUser={activeBucket.isLive}
                  liveSpeakers={liveSpeakers}
                  readAloud={false}
                />
              </div>
            ) : null}
          </>
        ) : null}
      </Drawer>
    </>
  );
}
