"use client";

import { useEffect, useState } from "react";
import { LoaderCircle, MessageCircle, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  ApiError, createV2Conversation, listV2Conversations, sendV2Message, type Conversation,
} from "@/lib/api/client";

type Props = {
  versionId: string;
  onEvidenceClick: (transactionId: string) => Promise<void>;
};

const STARTERS = [
  "What is the total recorded income and expense?",
  "How many bran entries are there?",
  "Which entries look unusually large?",
];

function errorText(cause: unknown): string {
  return cause instanceof Error ? cause.message : "The assistant is unavailable. Please retry.";
}

function AssistantText({ message, onEvidenceClick }: {
  message: Conversation["messages"][number];
  onEvidenceClick: Props["onEvidenceClick"];
}) {
  if (!message.segments.length) return <span>{message.content}</span>;
  return (
    <span>
      {message.segments.map((segment, index) => segment.source_ref
        ? (
          <button
            key={index}
            type="button"
            className="rounded text-amber-800 underline underline-offset-2 hover:text-amber-950 dark:text-amber-300"
            title="Show this transaction in the Ledger tab"
            onClick={() => void onEvidenceClick(segment.source_ref!)}
          >
            {segment.text}
          </button>
        )
        : <span key={index}>{segment.text}</span>)}
    </span>
  );
}

export function AiAssistant({ versionId, onEvidenceClick }: Props) {
  const [chat, setChat] = useState<Conversation | null>(null);
  const [question, setQuestion] = useState("");
  const [aiConfigured, setAiConfigured] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");

  useEffect(() => {
    let alive = true;
    void listV2Conversations(versionId).then((listed) => {
      if (!alive) return;
      setAiConfigured(listed.ai_configured);
      setChat(listed.items.find((item) => item.mode === "chat") ?? null);
    }).catch((cause: unknown) => {
      if (!alive) return;
      if (cause instanceof ApiError && cause.code === "ai_not_configured") {
        setAiConfigured(false);
        return;
      }
      setChatError(errorText(cause));
    }).finally(() => {
      if (alive) setLoading(false);
    });
    return () => { alive = false; };
  }, [versionId]);

  async function submitQuestion(rawQuestion: string) {
    const content = rawQuestion.trim();
    if (!content || chatBusy || aiConfigured === false) return;
    setChatBusy(true);
    setChatError("");
    try {
      const thread = chat ?? await createV2Conversation(versionId, "chat");
      setChat(thread);
      const record = await sendV2Message(thread.id, content);
      setChat(record);
      setQuestion("");
    } catch (cause) {
      if (cause instanceof ApiError && cause.code === "ai_not_configured") {
        setAiConfigured(false);
        return;
      }
      setChatError(errorText(cause));
    } finally {
      setChatBusy(false);
    }
  }

  async function startNewConversation() {
    if (chatBusy || aiConfigured === false) return;
    setChatBusy(true);
    setChatError("");
    try {
      const fresh = await createV2Conversation(versionId, "chat");
      setChat(fresh);
      setQuestion("");
    } catch (cause) {
      setChatError(errorText(cause));
    } finally {
      setChatBusy(false);
    }
  }

  return (
    <section className="space-y-4" aria-label="Ask AI">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="flex items-center gap-2 text-lg font-semibold">
            <MessageCircle className="h-5 w-5 text-amber-700 dark:text-amber-300" />
            Ask about this workbook
          </h3>
          <p className="mt-1 text-sm text-stone-600 dark:text-stone-400">
            Answers run read-only calculations over your committed ledger. Totals include their exact date range.
          </p>
        </div>
        {chat && chat.messages.length > 0 && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={chatBusy || aiConfigured === false}
            onClick={() => void startNewConversation()}
            className="gap-1.5"
          >
            <Plus className="h-3.5 w-3.5" /> New conversation
          </Button>
        )}
      </div>

      {aiConfigured === false && (
        <p role="status" className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-sm text-stone-700 dark:border-stone-800 dark:bg-stone-900 dark:text-stone-300">
          Live AI chat is not configured yet. Add <code className="rounded bg-stone-200 px-1 py-0.5 text-xs dark:bg-stone-800">OPENROUTER_API_KEY</code> on the backend service to enable it. Deterministic checks in the <strong>Insights</strong> tab always work.
        </p>
      )}

      {loading ? (
        <p role="status" className="flex items-center gap-2 text-sm text-stone-600 dark:text-stone-400">
          <LoaderCircle className="h-4 w-4 animate-spin" /> Loading conversation…
        </p>
      ) : (
        <div className="space-y-3 rounded-xl border border-stone-200 bg-white p-4 dark:border-stone-800 dark:bg-gray-900">
          {(!chat || chat.messages.length === 0) && (
            <div className="space-y-2">
              <p className="text-xs font-medium uppercase tracking-wide text-stone-500 dark:text-stone-400">
                Try asking
              </p>
              <div className="flex flex-wrap gap-2">
                {STARTERS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={chatBusy || aiConfigured === false}
                    onClick={() => void submitQuestion(prompt)}
                    className="rounded-full border border-amber-200 bg-amber-50/70 px-3 py-1.5 text-left text-xs font-medium text-amber-900 transition-colors hover:bg-amber-100 disabled:opacity-50 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200 dark:hover:bg-amber-900/40"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {chat && chat.messages.length > 0 && (
            <div className="max-h-[420px] space-y-3 overflow-y-auto pr-1">
              {chat.messages.map((message) => (
                <div
                  key={message.id}
                  className={`rounded-lg p-3 text-sm ${
                    message.author_type === "user"
                      ? "ml-auto max-w-[85%] bg-stone-100 text-stone-900 dark:bg-stone-800 dark:text-stone-100"
                      : "max-w-[92%] border border-amber-200/80 bg-amber-50/60 dark:border-amber-900/70 dark:bg-amber-950/20"
                  }`}
                >
                  <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500 dark:text-stone-400">
                    {message.author_type === "user"
                      ? "You"
                      : message.response_kind === "fallback"
                        ? "Deterministic fallback"
                        : "Assistant"}
                  </p>
                  <p className="whitespace-pre-wrap">
                    {message.author_type === "assistant"
                      ? <AssistantText message={message} onEvidenceClick={onEvidenceClick} />
                      : message.content}
                  </p>
                  {message.response_kind === "fallback" && (chat.fallback_findings?.length ?? 0) > 0 && (
                    <p className="mt-2 text-xs text-stone-600 dark:text-stone-400">
                      Open the <strong>Insights</strong> tab to inspect all {chat.fallback_findings!.length} deterministic findings with inline rows.
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}

          <form
            onSubmit={(event) => {
              event.preventDefault();
              void submitQuestion(question);
            }}
            className="flex flex-col gap-2 pt-1 sm:flex-row"
          >
            <label htmlFor="workbook-question" className="sr-only">Question about this workbook</label>
            <input
              id="workbook-question"
              value={question}
              maxLength={2000}
              disabled={chatBusy || aiConfigured === false}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder={aiConfigured === false ? "Configure OPENROUTER_API_KEY to ask questions…" : "Ask about a keyword, total, or date range…"}
              className="min-w-0 flex-1 rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm disabled:opacity-60 dark:border-stone-700 dark:bg-gray-950"
            />
            <Button type="submit" disabled={chatBusy || aiConfigured === false || !question.trim()}>
              {chatBusy ? "Checking…" : "Ask"}
            </Button>
          </form>
          {chatError && <p role="alert" className="text-sm text-rose-700 dark:text-rose-400">{chatError}</p>}
        </div>
      )}
    </section>
  );
}
