import { createContext, useContext } from "react";
import type { SkillSpec } from "@/pages/Agent/Skills/useSkills";
import type { ChatAgentOption } from "@upstream/pages/Chat/components/ExpertAgentAvatar.tsx";
import type { AgentSubagentSummary } from "@/api/modules/subagents";
import type { ComposerToken } from "@custom/utils/composerTokens";

export interface ActiveTeamSelection {
  agentId: string;
  name: string;
  iconUrl?: string | null;
  iconName?: string | null;
  color?: string | null;
  onExitTeam?: () => void;
}

export interface ComposerSelectionContextValue {
  tokens: ComposerToken[];
  activeTeam: ActiveTeamSelection | null;
  availableSkills: SkillSpec[];
  availableExperts: ChatAgentOption[];
  availableAgents: ChatAgentOption[];
  availableSubagents: AgentSubagentSummary[];
  /** Hide duplicate model chip inside the white box when the WorkBuddy tray already renders it. */
  hideModelChip: boolean;
  /** Toggle from `+` picker popovers (click again to deselect). */
  toggleSkill: (slug: string, fallbackLabel?: string) => void;
  toggleExpert: (agent: ChatAgentOption) => void;
  toggleSubagent: (subagent: AgentSubagentSummary) => void;
  /** Idempotent add from `/` or `@` inline menus. */
  selectSkill: (slug: string, fallbackLabel?: string) => void;
  selectExpert: (agent: ChatAgentOption) => void;
  selectSubagent: (subagent: AgentSubagentSummary) => void;
  /** Remove a specific chip (`×` button). */
  removeToken: (key: string) => void;
  /** Remove the last chip on non-repeat Backspace at cursor 0. */
  removeLastToken: () => boolean;
  /**
   * Dispatch a send/queue when the textarea is empty (no typed text or
   * attachments) but at least one capability chip is selected.
   */
  submitTokensOnly: () => void;
  /** Track whether upstream's onSubmit just fired a send/queue on this tick. */
  consumeSubmittedFlag: () => boolean;
  focusComposer: () => void;
}

export const ComposerSelectionContext =
  createContext<ComposerSelectionContextValue | null>(null);

export function useComposerSelection(): ComposerSelectionContextValue | null {
  return useContext(ComposerSelectionContext);
}
