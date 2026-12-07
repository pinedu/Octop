/**
 * Selected capability tokens (skill / expert / subagent) shown as styled chips
 * in the ZERON composer instead of raw `/slug` or `@Name` text characters.
 *
 * The textarea holds only the user's own prompt text. On send/queue, selected
 * tokens are materialized back in front of the text as `/slug` and `@Name` so
 * upstream `octop-harness` keeps matching skill invokes and `@` delegation
 * with zero upstream code changes.
 */

import { expertMentionToken } from "@/pages/Chat/utils/expertMention";
import {
  materializeSkillSlashes,
  type SkillTokenRef,
} from "@/pages/Chat/utils/skillSlash";

export type ComposerToken =
  | { kind: "skill"; slug: string; fallbackLabel?: string }
  | { kind: "expert"; agentId: string; name: string }
  | { kind: "subagent"; slug: string };

export interface ComposerTokenRefs {
  skills: readonly SkillTokenRef[];
  experts: readonly { agent_id: string; name: string }[];
  subagents: readonly { slug: string }[];
}

export function composerTokenKey(token: ComposerToken): string {
  if (token.kind === "expert") return `expert:${token.agentId}`;
  return `${token.kind}:${token.slug.trim().toLowerCase()}`;
}

export function composerTokenWire(token: ComposerToken): string {
  if (token.kind === "skill") return `/${token.slug.trim().toLowerCase()}`;
  if (token.kind === "expert") return expertMentionToken(token.name);
  return expertMentionToken(token.slug);
}

/** Skills first so the first skill stays a leading `/slug` invoke. */
function ordered(tokens: ComposerToken[]): ComposerToken[] {
  return [
    ...tokens.filter((token) => token.kind === "skill"),
    ...tokens.filter((token) => token.kind !== "skill"),
  ];
}

export function addComposerTokens(
  tokens: ComposerToken[],
  more: ComposerToken[],
): ComposerToken[] {
  const keys = new Set(tokens.map(composerTokenKey));
  const added = more.filter((token) => {
    const key = composerTokenKey(token);
    if (keys.has(key)) return false;
    keys.add(key);
    return true;
  });
  return added.length > 0 ? ordered([...tokens, ...added]) : tokens;
}

export function toggleComposerToken(
  tokens: ComposerToken[],
  token: ComposerToken,
): ComposerToken[] {
  const key = composerTokenKey(token);
  return tokens.some((item) => composerTokenKey(item) === key)
    ? tokens.filter((item) => composerTokenKey(item) !== key)
    : addComposerTokens(tokens, [token]);
}

export function removeComposerToken(
  tokens: ComposerToken[],
  key: string,
): ComposerToken[] {
  return tokens.filter((item) => composerTokenKey(item) !== key);
}

/** Remove a typed `@query` span after converting the pick into a chip. */
export function stripMentionQuery(
  text: string,
  atIndex: number,
  query: string,
): { text: string; cursor: number } {
  const before = text.slice(0, atIndex);
  const after = text.slice(atIndex + 1 + query.length);
  if (!before) {
    return { text: after.replace(/^[ \t]+/, ""), cursor: 0 };
  }
  if (!after) {
    return { text: before, cursor: before.length };
  }
  const joinedAfter = /\s$/.test(before)
    ? after.replace(/^[ \t]+/, "")
    : after;
  return { text: `${before}${joinedAfter}`, cursor: before.length };
}

/** Wire text: chip tokens ahead of typed text. Unchanged when there are no chips. */
export function composeWireText(tokens: ComposerToken[], text: string): string {
  const head = tokens.map(composerTokenWire).filter(Boolean).join(" ");
  if (!head) return text;
  return text ? `${head} ${text}` : head;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

/**
 * Pull known `/slug` / `emoji label` / `@Name` tokens out of programmatic text
 * (quick pills, welcome cards, drafts, reclaimed queue items). Unknown tokens
 * and file paths stay in the text untouched.
 */
export function splitComposerTokens(
  text: string,
  refs: ComposerTokenRefs,
): { tokens: ComposerToken[]; text: string } {
  let rest = materializeSkillSlashes(text, refs.skills);
  const tokens: ComposerToken[] = [];

  const take = (wire: string, token: ComposerToken, flags = "") => {
    if (!wire) return;
    const pattern = `(^|\\s)${escapeRegExp(wire)}(?=\\s|$)`;
    if (!new RegExp(pattern, flags).test(rest)) return;
    rest = rest.replace(new RegExp(pattern, `g${flags}`), "$1");
    tokens.push(token);
  };

  for (const skill of refs.skills) {
    const slug = skill.slug.trim().toLowerCase();
    if (slug) {
      take(
        `/${slug}`,
        {
          kind: "skill",
          slug,
          ...(skill.label && skill.label.toLowerCase() !== slug
            ? { fallbackLabel: skill.label }
            : {}),
        },
        "i",
      );
    }
  }
  const expertWires = new Set<string>();
  for (const expert of refs.experts) {
    const wire = expertMentionToken(expert.name);
    expertWires.add(wire);
    take(wire, { kind: "expert", agentId: expert.agent_id, name: expert.name });
  }
  for (const subagent of refs.subagents) {
    const wire = expertMentionToken(subagent.slug);
    // An expert wins over a same-named subagent (matches the backend rule).
    if (expertWires.has(wire)) continue;
    take(wire, { kind: "subagent", slug: subagent.slug });
  }

  if (tokens.length === 0) return { tokens, text };
  const cleaned = rest
    .replace(/[ \t]{2,}/g, " ")
    .replace(/^[ \t]*\n+/, (match) => (text.startsWith("\n") ? match : ""))
    .replace(/^[ \t]+/, "");
  return {
    tokens: addComposerTokens([], tokens),
    text: cleaned,
  };
}

const DRAFT_TOKENS_PREFIX = "zeron:composer-tokens:";

function draftTokensKey(
  agentId: string,
  threadId: string | null | undefined,
): string {
  return `${DRAFT_TOKENS_PREFIX}${agentId}:${threadId ?? "__new__"}`;
}

export function readDraftTokens(
  agentId: string | null | undefined,
  threadId: string | null | undefined,
): ComposerToken[] {
  if (!agentId) return [];
  try {
    const raw = sessionStorage.getItem(draftTokensKey(agentId, threadId));
    if (!raw) return [];
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) return [];
    const valid: ComposerToken[] = [];
    for (const item of parsed) {
      if (!item || typeof item !== "object") continue;
      const obj = item as Record<string, unknown>;
      if (obj.kind === "skill" && typeof obj.slug === "string" && obj.slug) {
        valid.push({
          kind: "skill",
          slug: obj.slug,
          ...(typeof obj.fallbackLabel === "string"
            ? { fallbackLabel: obj.fallbackLabel }
            : {}),
        });
      } else if (
        obj.kind === "expert" &&
        typeof obj.agentId === "string" &&
        obj.agentId &&
        typeof obj.name === "string" &&
        obj.name
      ) {
        valid.push({ kind: "expert", agentId: obj.agentId, name: obj.name });
      } else if (
        obj.kind === "subagent" &&
        typeof obj.slug === "string" &&
        obj.slug
      ) {
        valid.push({ kind: "subagent", slug: obj.slug });
      }
    }
    return addComposerTokens([], valid);
  } catch {
    return [];
  }
}

export function writeDraftTokens(
  agentId: string | null | undefined,
  threadId: string | null | undefined,
  tokens: ComposerToken[],
): void {
  if (!agentId) return;
  try {
    const key = draftTokensKey(agentId, threadId);
    if (tokens.length > 0) {
      sessionStorage.setItem(key, JSON.stringify(tokens));
    } else {
      sessionStorage.removeItem(key);
    }
  } catch {
    // sessionStorage unavailable
  }
}
