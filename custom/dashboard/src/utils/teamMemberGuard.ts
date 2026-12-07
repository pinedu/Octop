/**
 * Helpers for identifying the default unbound assistant (`智能助手`) vs
 * internal team-only specialists (`通必达`, `程明标`, `时打卡`, `钱发全`)
 * that belong exclusively to `薪莫愁专家团` and must never be used standalone.
 */

export const BUILTIN_TEAM_MEMBER_SLUGS = [
  "tong-bida",
  "cheng-mingbiao",
  "shi-daka",
  "qian-faquan",
] as const;

export function isBuiltinTeamMemberId(
  agentId: string | null | undefined,
  templateName?: string | null,
): boolean {
  const tpl = (templateName ?? "").trim();
  if (
    (BUILTIN_TEAM_MEMBER_SLUGS as readonly string[]).includes(tpl) ||
    tpl === "xinmouchou-team-lead"
  ) {
    return true;
  }
  const aid = (agentId ?? "").trim();
  if (!aid.startsWith("xmc-u")) {
    return false;
  }
  return BUILTIN_TEAM_MEMBER_SLUGS.some((slug) => aid.endsWith(`-${slug}`));
}

export function isDefaultGeneralAssistant(
  agent:
    | {
        agent_id?: string | null;
        name?: string | null;
        template_name?: string | null;
        kind?: string | null;
      }
    | null
    | undefined,
): boolean {
  if (!agent || agent.kind === "team") return false;
  const aid = (agent.agent_id ?? "").trim();
  if (aid.endsWith("-assistant")) return true;
  if (agent.template_name === "general-assistant") return true;
  return (agent.name ?? "").trim() === "智能助手";
}

export function findDefaultGeneralAssistant<
  T extends {
    agent_id: string;
    name?: string | null;
    template_name?: string | null;
    kind?: string | null;
    state?: string | null;
  },
>(agents: readonly T[]): T | null {
  return (
    agents.find((a) => a.agent_id.endsWith("-assistant") && a.state === "running") ??
    agents.find((a) => a.agent_id.endsWith("-assistant")) ??
    agents.find((a) => isDefaultGeneralAssistant(a) && a.state === "running") ??
    agents.find((a) => isDefaultGeneralAssistant(a)) ??
    null
  );
}

export function extractOwningTeamIdFromMemberId(
  agentId: string | null | undefined,
): string | null {
  const aid = (agentId ?? "").trim();
  const match = /^xmc-u(\d+)-(tong-bida|cheng-mingbiao|shi-daka|qian-faquan)$/.exec(
    aid,
  );
  if (!match) return null;
  return `xmc-u${match[1]}-xinmouchou-team`;
}
