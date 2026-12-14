"use client";

import React, { useEffect, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  FileSearch,
  FileText,
  Loader2,
} from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getDocumentPage } from "@/lib/api";
import { cn } from "@/lib/utils";
import type { CitationResponse, DocumentPageResponse } from "@/types/api";

interface EvidenceViewerPanelProps {
  citations: CitationResponse[];
  selectedCitationIndex: number | null;
  onSelectCitation: (citationIndex: number) => void;
  title?: string;
}

export function EvidenceViewerPanel({
  citations,
  selectedCitationIndex,
  onSelectCitation,
  title = "Where This Answer Came From",
}: EvidenceViewerPanelProps) {
  const activeCitation =
    citations.find((c) => c.citation_index === selectedCitationIndex) ??
    citations[0] ??
    null;

  const [pageOverride, setPageOverride] = useState<{
    chunkId: string;
    page: number;
  } | null>(null);
  const [showFullPage, setShowFullPage] = useState(false);
  const [pageData, setPageData] = useState<DocumentPageResponse | null>(null);
  const [pageLoading, setPageLoading] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);

  const activeChunkId = activeCitation?.chunk_id ?? null;
  const targetPage =
    pageOverride && pageOverride.chunkId === activeChunkId
      ? pageOverride.page
      : (activeCitation?.page_number ?? null);
  const activeDocId = activeCitation?.document_id ?? null;

  useEffect(() => {
    if (!showFullPage || !activeDocId || !targetPage) {
      return;
    }
    let active = true;
    getDocumentPage(activeDocId, targetPage)
      .then((res) => {
        if (!active) return;
        setPageData(res);
        setPageError(null);
      })
      .catch((err) => {
        if (!active) return;
        setPageError(err instanceof Error ? err.message : "Could not load this page.");
      })
      .finally(() => {
        if (active) setPageLoading(false);
      });

    return () => {
      active = false;
    };
  }, [showFullPage, activeDocId, targetPage]);

  const navigatePage = (nextPage: number) => {
    if (!activeChunkId) return;
    setPageLoading(true);
    setPageOverride({ chunkId: activeChunkId, page: nextPage });
  };

  if (!activeCitation) {
    return (
      <Card className="h-full">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-sm">
            <FileSearch className="h-4 w-4 text-teal-600" />
            {title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-8 text-center">
            <BookOpen className="mx-auto h-7 w-7 text-slate-400" />
            <p className="mt-2 text-sm font-medium text-slate-700">
              Source quotes will appear here
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Ask a question or click any citation button to check the exact quote and page number in the original PDF.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <Card className="flex h-full flex-col">
      <CardHeader className="border-b border-slate-100 pb-3">
        <CardTitle className="flex items-center justify-between text-sm">
          <span className="flex items-center gap-2">
            <FileSearch className="h-4 w-4 text-teal-600" />
            {title}
          </span>
          {activeCitation.cited_in_answer && (
            <Badge tone="emerald">Used in Answer</Badge>
          )}
        </CardTitle>

        {citations.length > 1 && (
          <div className="mt-2 flex flex-wrap gap-1.5 pt-1">
            {citations.map((c) => {
              const isSelected = c.citation_index === activeCitation.citation_index;
              return (
                <button
                  key={c.chunk_id}
                  type="button"
                  onClick={() => {
                    if (showFullPage) setPageLoading(true);
                    onSelectCitation(c.citation_index);
                  }}
                  className={cn(
                    "rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer",
                    isSelected
                      ? "border-teal-500 bg-teal-50 text-teal-800"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  )}
                >
                  Source {c.citation_index} · p.{c.page_number}
                </button>
              );
            })}
          </div>
        )}
      </CardHeader>

      <CardContent className="flex-1 space-y-4 overflow-y-auto pt-4">
        {/* Clean Source Summary */}
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <FileText className="h-4 w-4 shrink-0 text-teal-600" />
            <span className="truncate">
              {activeCitation.drug_name || activeCitation.document_name}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone="blue">Page {activeCitation.page_number}</Badge>
            <Badge tone="neutral">{activeCitation.section}</Badge>
          </div>
        </div>

        {/* Highlighted Quote */}
        <div>
          <h4 className="mb-1.5 text-xs font-semibold text-slate-600">
            Exact text from the PDF
          </h4>
          <div className="rounded-xl border border-teal-200 bg-teal-50/50 p-4 text-xs leading-relaxed text-slate-800 whitespace-pre-wrap">
            {activeCitation.passage}
          </div>
        </div>

        {/* Optional Expandable Full Page */}
        <div className="border-t border-slate-100 pt-3">
          <button
            type="button"
            onClick={() => {
              const next = !showFullPage;
              if (next) setPageLoading(true);
              setShowFullPage(next);
            }}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-teal-700 hover:text-teal-800 cursor-pointer"
          >
            {showFullPage ? (
              <>
                <ChevronUp className="h-3.5 w-3.5" />
                Hide full PDF page
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5" />
                Read full page {activeCitation.page_number}
              </>
            )}
          </button>

          {showFullPage && (
            <div className="mt-3 space-y-2">
              {pageData && (
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-slate-600">
                    Page {pageData.page_number} of {pageData.total_pages}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={pageLoading || pageData.page_number <= 1}
                      onClick={() => navigatePage(pageData.page_number - 1)}
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                      Prev
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={pageLoading || pageData.page_number >= pageData.total_pages}
                      onClick={() => navigatePage(pageData.page_number + 1)}
                    >
                      Next
                      <ChevronRight className="h-3.5 w-3.5" />
                    </Button>
                  </div>
                </div>
              )}

              <div className="max-h-64 overflow-y-auto rounded-xl border border-slate-200 bg-white p-3.5 text-xs leading-relaxed text-slate-700 whitespace-pre-wrap">
                {pageLoading ? (
                  <div className="flex items-center justify-center py-6 text-slate-400">
                    <Loader2 className="mr-2 h-4 w-4 animate-spin text-teal-600" />
                    Loading page...
                  </div>
                ) : pageError ? (
                  <p className="text-red-600">{pageError}</p>
                ) : pageData ? (
                  pageData.text || "(No text on this page)"
                ) : (
                  "Loading page..."
                )}
              </div>
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
