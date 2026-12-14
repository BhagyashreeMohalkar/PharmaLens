"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  BookOpen,
  ChevronDown,
  ChevronUp,
  Loader2,
  MessageSquarePlus,
  Send,
  Sparkles,
} from "lucide-react";

import { EvidenceViewerPanel } from "@/components/chat/EvidenceViewerPanel";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { askAssistant, listDocuments } from "@/lib/api";
import { cn } from "@/lib/utils";
import type {
  AssistantAskResponse,
  CitationResponse,
  ConversationTurnSchema,
  DocumentResponse,
} from "@/types/api";

interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  response?: AssistantAskResponse;
}

const STARTER_QUESTIONS = [
  "What is this medicine used for?",
  "Who should NOT take this medicine?",
  "What are the main warnings and precautions?",
  "What common side effects are listed?",
];

function renderAnswerWithCitations(
  answer: string,
  citations: CitationResponse[],
  onSelectCitation: (idx: number) => void
) {
  const validIndices = new Set(citations.map((c) => c.citation_index));
  const parts = answer.split(/(\[\d+\])/g);

  return parts.map((part, idx) => {
    const match = part.match(/^\[(\d+)\]$/);
    if (match) {
      const citNum = Number(match[1]);
      if (validIndices.has(citNum)) {
        return (
          <button
            key={`${part}-${idx}`}
            type="button"
            onClick={() => onSelectCitation(citNum)}
            className="mx-0.5 inline-flex items-center rounded border border-teal-300 bg-teal-50 px-1.5 py-0.2 text-xs font-semibold text-teal-800 hover:bg-teal-100 cursor-pointer"
            title={`Click to view source ${citNum}`}
          >
            [{citNum}]
          </button>
        );
      }
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function AssistantView() {
  const [documents, setDocuments] = useState<DocumentResponse[]>([]);
  const [docsLoading, setDocsLoading] = useState(true);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [activeCitations, setActiveCitations] = useState<CitationResponse[]>([]);
  const [selectedCitationIndex, setSelectedCitationIndex] = useState<number | null>(null);
  const [showDebugId, setShowDebugId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((docs) => {
        if (!active) return;
        setDocuments(docs.filter((d) => d.status === "indexed"));
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load your documents.");
      })
      .finally(() => {
        if (active) setDocsLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const toggleDocFilter = (docId: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId]
    );
  };

  const resetConversation = () => {
    setSessionId(null);
    setMessages([]);
    setActiveCitations([]);
    setSelectedCitationIndex(null);
    setError(null);
  };

  const submitQuestion = async (promptText: string) => {
    const trimmed = promptText.trim();
    if (!trimmed || asking) return;

    setError(null);
    setAsking(true);

    const userTurn: ChatTurn = {
      id: `user-${messages.length + 1}`,
      role: "user",
      content: trimmed,
    };

    const historyPayload: ConversationTurnSchema[] = messages.map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, userTurn]);
    setQuestion("");

    try {
      const res = await askAssistant({
        question: trimmed,
        document_ids: selectedDocIds.length > 0 ? selectedDocIds : null,
        session_id: sessionId,
        conversation_history: historyPayload,
        top_k: 5,
      });

      setSessionId(res.session_id);
      const assistantTurn: ChatTurn = {
        id: res.history_id,
        role: "assistant",
        content: res.answer,
        response: res,
      };
      setMessages((prev) => [...prev, assistantTurn]);
      setActiveCitations(res.citations);
      const firstCited =
        res.citations.find((c) => c.cited_in_answer)?.citation_index ??
        res.citations[0]?.citation_index ??
        null;
      setSelectedCitationIndex(firstCited);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to get an answer.");
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Ask About Your Medicines
          </h1>
          <p className="text-sm text-slate-500">
            Answers come directly from your uploaded PDFs, with clickable links to the exact page.
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={resetConversation}>
          <MessageSquarePlus className="h-3.5 w-3.5" />
          New Chat
        </Button>
      </div>

      {/* Simple Medicine Picker */}
      <Card>
        <CardContent className="py-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-slate-600">
              Search inside:
            </span>
            {docsLoading ? (
              <span className="text-xs text-slate-400">Loading medicines...</span>
            ) : documents.length === 0 ? (
              <span className="text-xs text-amber-700">
                No documents uploaded yet.{" "}
                <Link href="/knowledge-base" className="font-semibold underline">
                  Add a medicine PDF first
                </Link>
                .
              </span>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => setSelectedDocIds([])}
                  className={cn(
                    "rounded-full border px-3 py-1 text-xs font-medium transition-colors cursor-pointer",
                    selectedDocIds.length === 0
                      ? "border-teal-500 bg-teal-50 text-teal-800"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  )}
                >
                  All Medicines ({documents.length})
                </button>
                {documents.map((doc) => {
                  const selected = selectedDocIds.includes(doc.id);
                  return (
                    <button
                      key={doc.id}
                      type="button"
                      onClick={() => toggleDocFilter(doc.id)}
                      className={cn(
                        "rounded-full border px-3 py-1 text-xs font-medium transition-colors cursor-pointer",
                        selected
                          ? "border-teal-500 bg-teal-50 text-teal-800"
                          : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                      )}
                    >
                      {doc.drug_name || doc.title}
                    </button>
                  );
                })}
              </>
            )}
          </div>
        </CardContent>
      </Card>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Split View */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7 flex flex-col">
          <Card className="flex h-[600px] flex-col">
            <CardHeader className="border-b border-slate-100 py-3.5">
              <CardTitle className="flex items-center gap-2 text-sm">
                <Sparkles className="h-4 w-4 text-teal-600" />
                Conversation
              </CardTitle>
            </CardHeader>

            <CardContent className="flex-1 overflow-y-auto space-y-4 p-4">
              {messages.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center text-center px-4">
                  <p className="text-sm font-semibold text-slate-800">
                    What would you like to check?
                  </p>
                  <p className="mt-1 max-w-md text-xs text-slate-500">
                    Try one of these common questions, or type your own below.
                  </p>
                  <div className="mt-5 grid w-full max-w-lg gap-2.5 sm:grid-cols-2">
                    {STARTER_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={documents.length === 0 || asking}
                        onClick={() => submitQuestion(q)}
                        className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-left text-xs font-medium text-slate-700 hover:border-teal-300 hover:bg-teal-50/40 disabled:opacity-50 cursor-pointer"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={cn(
                      "flex flex-col gap-1.5",
                      msg.role === "user" ? "items-end" : "items-start"
                    )}
                  >
                    <div
                      className={cn(
                        "max-w-[92%] rounded-2xl px-4 py-3 text-sm leading-relaxed",
                        msg.role === "user"
                          ? "bg-slate-900 text-white"
                          : "border border-slate-200 bg-slate-50 text-slate-800"
                      )}
                    >
                      {msg.role === "assistant" && msg.response ? (
                        <div className="space-y-3">
                          {!msg.response.evidence_sufficient && (
                            <div className="flex items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs font-medium text-amber-900">
                              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-700" />
                              Not enough information found in these PDFs
                            </div>
                          )}

                          <div className="whitespace-pre-wrap">
                            {renderAnswerWithCitations(
                              msg.response.answer,
                              msg.response.citations,
                              (citIdx) => {
                                setActiveCitations(msg.response!.citations);
                                setSelectedCitationIndex(citIdx);
                              }
                            )}
                          </div>

                          {msg.response.missing_information_note && (
                            <p className="rounded-lg bg-white px-3 py-2 text-xs text-slate-600 border border-slate-200">
                              {msg.response.missing_information_note}
                            </p>
                          )}

                          {/* Friendly Citation Chips */}
                          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/80 pt-2.5">
                            <div className="flex flex-wrap gap-1.5">
                              {msg.response.citations
                                .filter((c) => c.cited_in_answer)
                                .map((c) => (
                                  <button
                                    key={c.chunk_id}
                                    type="button"
                                    onClick={() => {
                                      setActiveCitations(msg.response!.citations);
                                      setSelectedCitationIndex(c.citation_index);
                                    }}
                                    className="inline-flex items-center gap-1 rounded-lg border border-teal-200 bg-white px-2.5 py-1 text-xs font-medium text-teal-800 hover:bg-teal-50 cursor-pointer"
                                  >
                                    <BookOpen className="h-3 w-3" />
                                    [{c.citation_index}] {c.drug_name || c.document_name} · Page{" "}
                                    {c.page_number}
                                  </button>
                                ))}
                            </div>

                            <button
                              type="button"
                              onClick={() =>
                                setShowDebugId((prev) => (prev === msg.id ? null : msg.id))
                              }
                              className="inline-flex items-center gap-1 text-[11px] text-slate-400 hover:text-slate-700 cursor-pointer"
                            >
                              Technical details
                              {showDebugId === msg.id ? (
                                <ChevronUp className="h-3 w-3" />
                              ) : (
                                <ChevronDown className="h-3 w-3" />
                              )}
                            </button>
                          </div>

                          {showDebugId === msg.id && (
                            <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-[11px] text-slate-500 space-y-1">
                              <div>
                                <strong>Search query:</strong>{" "}
                                <span className="font-mono">
                                  {msg.response.retrieval_debug.effective_query}
                                </span>
                              </div>
                              <div className="flex flex-wrap gap-3">
                                <span>
                                  <strong>Passages used:</strong>{" "}
                                  {msg.response.retrieval_debug.chunks_retrieved}
                                </span>
                                <span>
                                  <strong>Skipped:</strong>{" "}
                                  {msg.response.retrieval_debug.chunks_filtered_out}
                                </span>
                                <span>
                                  <strong>Model:</strong>{" "}
                                  {msg.response.retrieval_debug.llm_model}
                                </span>
                              </div>
                            </div>
                          )}
                        </div>
                      ) : (
                        <p className="whitespace-pre-wrap">{msg.content}</p>
                      )}
                    </div>
                  </div>
                ))
              )}

              {asking && (
                <div className="flex items-center gap-2 text-xs text-slate-500">
                  <Loader2 className="h-4 w-4 animate-spin text-teal-600" />
                  Checking your PDFs for the answer...
                </div>
              )}
            </CardContent>

            {/* Input Form */}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void submitQuestion(question);
              }}
              className="flex items-center gap-2 border-t border-slate-200 p-3"
            >
              <input
                type="text"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                disabled={documents.length === 0 || asking}
                placeholder={
                  documents.length === 0
                    ? "Add a PDF in My Documents first..."
                    : "Ask a question about this medicine..."
                }
                className="flex-1 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-500 focus:outline-none disabled:bg-slate-50"
              />
              <Button type="submit" disabled={!question.trim() || documents.length === 0 || asking}>
                <Send className="h-4 w-4" />
                Send
              </Button>
            </form>
          </Card>
        </div>

        <div className="lg:col-span-5 h-[600px]">
          <EvidenceViewerPanel
            citations={activeCitations}
            selectedCitationIndex={selectedCitationIndex}
            onSelectCitation={setSelectedCitationIndex}
          />
        </div>
      </div>
    </div>
  );
}
