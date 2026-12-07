import { beforeEach, describe, expect, it } from "vitest";
import {
  addComposerTokens,
  composeWireText,
  composerTokenKey,
  readDraftTokens,
  removeComposerToken,
  splitComposerTokens,
  stripMentionQuery,
  toggleComposerToken,
  writeDraftTokens,
  type ComposerToken,
} from "./composerTokens";

describe("composerTokens", () => {
  beforeEach(() => {
    sessionStorage.clear();
  });

  it("deduplicates tokens and orders skills ahead of experts and subagents", () => {
    const expert: ComposerToken = {
      kind: "expert",
      agentId: "exp-1",
      name: "劳资合规顾问",
    };
    const skill: ComposerToken = {
      kind: "skill",
      slug: "weekly-report-builder",
      fallbackLabel: "劳资周报",
    };
    const subagent: ComposerToken = { kind: "subagent", slug: "researcher" };

    let tokens = addComposerTokens([], [expert, subagent]);
    tokens = addComposerTokens(tokens, [skill, expert]);

    expect(tokens).toEqual([skill, expert, subagent]);
  });

  it("toggles and removes tokens cleanly", () => {
    const skill: ComposerToken = { kind: "skill", slug: "wage-pay-judge" };
    const added = toggleComposerToken([], skill);
    expect(added).toEqual([skill]);
    expect(toggleComposerToken(added, skill)).toEqual([]);
    expect(removeComposerToken(added, composerTokenKey(skill))).toEqual([]);
  });

  it("composes wire text with leading /slug and @Name tokens", () => {
    const tokens: ComposerToken[] = [
      { kind: "skill", slug: "weekly-report-builder" },
      { kind: "expert", agentId: "exp-1", name: "Data Analyst" },
      { kind: "subagent", slug: "researcher" },
    ];
    expect(composeWireText(tokens, "请帮我汇总生成本周项目劳资周报")).toBe(
      "/weekly-report-builder @Data-Analyst @researcher 请帮我汇总生成本周项目劳资周报",
    );
    expect(composeWireText(tokens, "")).toBe(
      "/weekly-report-builder @Data-Analyst @researcher",
    );
    expect(composeWireText([], "普通提问")).toBe("普通提问");
  });

  it("splits known skill, expert, and subagent tokens out of prefill text", () => {
    const refs = {
      skills: [
        { slug: "weekly-report-builder", label: "劳资周报生成", emoji: "📊" },
      ],
      experts: [
        { agent_id: "exp-1", name: "通必达" },
        { agent_id: "exp-2", name: "Data Analyst" },
      ],
      subagents: [
        { slug: "researcher" },
        { slug: "Data-Analyst" },
      ],
    };

    expect(
      splitComposerTokens(
        "/weekly-report-builder 请帮我汇总生成本周项目劳资周报",
        refs,
      ),
    ).toEqual({
      tokens: [
        {
          kind: "skill",
          slug: "weekly-report-builder",
          fallbackLabel: "劳资周报生成",
        },
      ],
      text: "请帮我汇总生成本周项目劳资周报",
    });

    expect(
      splitComposerTokens(
        "📊 劳资周报生成 @通必达 @Data-Analyst @researcher 核算一下",
        refs,
      ),
    ).toEqual({
      tokens: [
        {
          kind: "skill",
          slug: "weekly-report-builder",
          fallbackLabel: "劳资周报生成",
        },
        { kind: "expert", agentId: "exp-1", name: "通必达" },
        { kind: "expert", agentId: "exp-2", name: "Data Analyst" },
        { kind: "subagent", slug: "researcher" },
      ],
      text: "核算一下",
    });

    expect(splitComposerTokens("/root/report.docx @unknown 看看", refs)).toEqual(
      {
        tokens: [],
        text: "/root/report.docx @unknown 看看",
      },
    );
  });

  it("strips typed @query cleanly without leaving extra spaces", () => {
    expect(stripMentionQuery("@劳", 0, "劳")).toEqual({ text: "", cursor: 0 });
    expect(stripMentionQuery("@劳 看看", 0, "劳")).toEqual({
      text: "看看",
      cursor: 0,
    });
    expect(stripMentionQuery("帮我看看 @劳", 5, "劳")).toEqual({
      text: "帮我看看 ",
      cursor: 5,
    });
    expect(stripMentionQuery("请 @laoz 看", 2, "laoz")).toEqual({
      text: "请 看",
      cursor: 2,
    });
  });

  it("persists and restores draft tokens in sessionStorage", () => {
    const tokens: ComposerToken[] = [
      { kind: "skill", slug: "weekly-report-builder", fallbackLabel: "劳资周报" },
      { kind: "expert", agentId: "exp-1", name: "劳资合规顾问" },
    ];
    writeDraftTokens("agent-1", "thread-1", tokens);
    expect(readDraftTokens("agent-1", "thread-1")).toEqual(tokens);

    writeDraftTokens("agent-1", "thread-1", []);
    expect(readDraftTokens("agent-1", "thread-1")).toEqual([]);
  });
});
