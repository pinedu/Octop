import { useCallback, useRef, type KeyboardEvent } from "react";
import {
  useSlashMentionInput as useUpstreamSlashMentionInput,
  type SlashMenuItem,
} from "@upstream/pages/Chat/hooks/useSlashMentionInput.ts";
import type { MentionPick } from "@/pages/Chat/components/MentionPickerMenu";
import { getMentionAtCursor } from "@/pages/Chat/utils/mentionAtCursor";
import { useComposerSelection } from "@custom/context/ComposerSelectionContext";
import { stripMentionQuery } from "@custom/utils/composerTokens";

export type { SlashMenuItem };

type UseSlashMentionInputParams = Parameters<
  typeof useUpstreamSlashMentionInput
>[0];

/**
 * Wraps upstream `useSlashMentionInput` so selecting a skill via `/` or an
 * expert / subagent / connector via `@` creates a styled composer chip instead
 * of leaving raw `/slug` or `@Name` characters in the textarea.
 */
export function useSlashMentionInput(params: UseSlashMentionInputParams) {
  const upstream = useUpstreamSlashMentionInput(params);
  const selection = useComposerSelection();
  const mentionSpanRef = useRef<{ atIndex: number; query: string } | null>(
    null,
  );

  const focusAt = useCallback(
    (cursor: number) => {
      requestAnimationFrame(() => {
        const el = params.textareaRef.current;
        if (!el) return;
        el.focus();
        el.setSelectionRange(cursor, cursor);
      });
    },
    [params.textareaRef],
  );

  const handleTextChange = useCallback(
    (val: string) => {
      const mention = getMentionAtCursor(val);
      mentionSpanRef.current = mention
        ? { atIndex: mention.atIndex, query: mention.query }
        : null;
      upstream.handleTextChange(val);
    },
    [upstream],
  );

  const runSlashCommand = useCallback(
    (item: SlashMenuItem) => {
      if (selection && item.spec.category === "skills") {
        selection.selectSkill(item.spec.name);
        upstream.handleTextChange("");
        focusAt(0);
        return;
      }
      upstream.runSlashCommand(item);
    },
    [selection, upstream, focusAt],
  );

  const handleSlashSelect = useCallback(
    (command: string) => {
      const item = upstream.slashMenuItems.find((c) => c.command === command);
      if (item) {
        runSlashCommand(item);
        return;
      }
      upstream.handleSlashSelect(command);
    },
    [upstream, runSlashCommand],
  );

  const handleMentionSelect = useCallback(
    (pick: MentionPick) => {
      if (!selection || pick.kind === "file") {
        upstream.handleMentionSelect(pick);
        return;
      }

      const span = mentionSpanRef.current ?? getMentionAtCursor(params.text);
      const next = span
        ? stripMentionQuery(params.text, span.atIndex, span.query)
        : { text: params.text, cursor: params.text.length };
      mentionSpanRef.current = null;
      upstream.handleTextChange(next.text);

      if (pick.kind === "agent") {
        const agent = upstream.mentionAgents.find(
          (item) => item.agent_id === pick.agent_id,
        ) ?? {
          agent_id: pick.agent_id,
          name: pick.label,
        };
        selection.selectExpert(agent);
        focusAt(next.cursor);
        return;
      }

      if (pick.kind === "subagent") {
        const subagent = (params.availableSubagents ?? []).find(
          (item) => item.slug === pick.slug,
        ) ?? {
          slug: pick.slug,
          name: pick.label,
          description: "",
          path: "",
        };
        selection.selectSubagent(subagent);
        focusAt(next.cursor);
        return;
      }

      if (pick.kind === "connector" && params.onConnectorsChange) {
        const already = params.selectedConnectors.includes(pick.name);
        params.onConnectorsChange(
          already
            ? params.selectedConnectors.filter((n) => n !== pick.name)
            : [...params.selectedConnectors, pick.name],
        );
      }
      focusAt(next.cursor);
    },
    [
      selection,
      upstream,
      params.text,
      params.availableSubagents,
      params.onConnectorsChange,
      params.selectedConnectors,
      focusAt,
    ],
  );

  const handleKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if (e.nativeEvent.isComposing || e.keyCode === 229) return;

      if (
        selection &&
        upstream.mentionMenuOpen &&
        upstream.mentionItems.length > 0 &&
        (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey))
      ) {
        const selected = upstream.mentionItems[upstream.mentionMenuIndex];
        if (selected && selected.kind !== "file") {
          e.preventDefault();
          handleMentionSelect(selected);
          return;
        }
      }

      if (
        selection &&
        upstream.slashMenuOpen &&
        upstream.slashMenuFlat.length > 0 &&
        (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey))
      ) {
        const selected = upstream.slashMenuFlat[upstream.slashMenuIndex];
        if (selected && selected.spec.category === "skills") {
          e.preventDefault();
          handleSlashSelect(selected.command);
          return;
        }
      }

      if (
        selection &&
        e.key === "Backspace" &&
        !e.metaKey &&
        !e.ctrlKey &&
        !e.altKey &&
        !e.repeat &&
        !upstream.mentionMenuOpen &&
        !upstream.slashMenuOpen
      ) {
        const el = params.textareaRef.current;
        if (
          el &&
          el.selectionStart === 0 &&
          el.selectionEnd === 0 &&
          selection.removeLastToken()
        ) {
          e.preventDefault();
          return;
        }
      }

      const enterToSend = params.enterToSend ?? true;
      if (
        selection &&
        enterToSend &&
        e.key === "Enter" &&
        !e.shiftKey &&
        !upstream.mentionMenuOpen &&
        !upstream.slashMenuOpen &&
        !params.text.trim() &&
        selection.tokens.length > 0
      ) {
        e.preventDefault();
        // Reset flag, let upstream submit if attachments exist, else send tokens directly.
        selection.consumeSubmittedFlag();
        params.onSubmitRef.current();
        if (!selection.consumeSubmittedFlag()) {
          selection.submitTokensOnly();
        }
        return;
      }

      upstream.handleKeyDown(e);
    },
    [
      selection,
      upstream,
      handleMentionSelect,
      handleSlashSelect,
      params.textareaRef,
      params.enterToSend,
      params.text,
      params.onSubmitRef,
    ],
  );

  return {
    ...upstream,
    runSlashCommand,
    handleSlashSelect,
    handleMentionSelect,
    handleTextChange,
    handleKeyDown,
  };
}
