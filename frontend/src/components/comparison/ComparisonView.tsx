"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  BookOpen,
  GitCompare,
  History,
  Loader2,
  X,
} from "lucide-react";

import { EvidenceViewerPanel } from "@/components/chat/EvidenceViewerPanel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  compareDocuments,
  getRecentComparisons,
  listDocuments,
} from "@/lib/api";
import { cn, formatDateTime } from "@/lib/utils";
import type {
  CitationResponse,
  ComparabilityStatus,
  CompareResponse,
  DocumentResponse,
  SideStatus,
} from "@/types/api";

const SECTION_OPTIONS = [
  { key: "indications", label: "What it's used for" },
  { key: "contraindications", label: "Who shouldn't take it" },
  { key: "warnings_and_precautions", label: "Warnings & precautions" },
  { key: "adverse_reactions", label: "Side effects" },
  { key: "drug_interactions", label: "Drug interactions" },
  { key: "dosage_and_administration", label: "Dosage" },
];

function SideStatusBadge({ status }: { status: SideStatus }) {
  switch (status) {
    case "present":
      return <Badge tone="teal">Found in label</Badge>;
    case "confirmed_absent":
      return <Badge tone="blue">Says &ldquo;None&rdquo;</Badge>;
    case "not_found_in_retrieved":
      return <Badge tone="amber">Not mentioned</Badge>;
  }
}

function ComparabilityBadge({ status }: { status: ComparabilityStatus }) {
  switch (status) {
    case "comparable":
      return <Badge tone="emerald">Both have info</Badge>;
    case "partial_evidence":
      return <Badge tone="amber">Only one has info</Badge>;
    case "not_comparable":
      return <Badge tone="neutral">Not enough info</Badge>;
  }
}

export function ComparisonView() {
  const [documents, setDocuments] = useState<DocumentResponse[]>([]);
  const [recentComparisons, setRecentComparisons] = useState<CompareResponse[]>([]);
  const [loading, setLoading] = useState(true);

  const [docAId, setDocAId] = useState("");
  const [docBId, setDocBId] = useState("");
  const [selectedSections, setSelectedSections] = useState<string[]>([
    "indications",
    "contraindications",
    "warnings_and_precautions",
    "adverse_reactions",
  ]);

  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CompareResponse | null>(null);

  const [drawerCitations, setDrawerCitations] = useState<CitationResponse[] | null>(null);
  const [drawerCitIndex, setDrawerCitIndex] = useState<number | null>(null);
  const [drawerTitle, setDrawerTitle] = useState("Source Quote");

  useEffect(() => {
    let active = true;
    Promise.all([listDocuments(), getRecentComparisons(5)])
      .then(([docs, history]) => {
        if (!active) return;
        const indexed = docs.filter((d) => d.status === "indexed");
        setDocuments(indexed);
        setRecentComparisons(history);
        if (indexed.length >= 2) {
          setDocAId(indexed[0].id);
          setDocBId(indexed[1].id);
        } else if (indexed.length === 1) {
          setDocAId(indexed[0].id);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Failed to load documents.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const toggleSection = (key: string) => {
    setSelectedSections((prev) =>
      prev.includes(key) ? prev.filter((s) => s !== key) : [...prev, key]
    );
  };

  const handleCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!docAId || !docBId) {
      setError("Please select two medicines.");
      return;
    }
    if (docAId === docBId) {
      setError("Please choose two different medicines to compare.");
      return;
    }
    if (selectedSections.length === 0) {
      setError("Select at least one topic to compare.");
      return;
    }

    setError(null);
    setComparing(true);
    try {
      const comparison = await compareDocuments({
        doc_a_id: docAId,
        doc_b_id: docBId,
        sections: selectedSections,
      });
      setResult(comparison);
      setRecentComparisons((prev) => [comparison, ...prev.slice(0, 4)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison could not be completed.");
    } finally {
      setComparing(false);
    }
  };

  const openEvidence = (
    citations: CitationResponse[],
    citationIndex: number | null,
    label: string
  ) => {
    if (citations.length === 0) return;
    setDrawerCitations(citations);
    setDrawerCitIndex(citationIndex ?? citations[0].citation_index);
    setDrawerTitle(label);
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          Compare Two Medicines
        </h1>
        <p className="text-sm text-slate-500">
          Pick two uploaded PDFs to see how their uses, warnings, and side effects compare side by side.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {/* Selector Card */}
      <Card>
        <CardHeader>
          <CardTitle>Choose Medicines &amp; Topics</CardTitle>
          <CardDescription>
            Needs at least 2 uploaded PDFs in My Documents.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="py-4 text-sm text-slate-400">Loading your medicines...</p>
          ) : documents.length < 2 ? (
            <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50 p-6 text-center">
              <p className="text-sm font-medium text-slate-700">
                Upload at least 2 medicine PDFs first
              </p>
              <Link href="/knowledge-base" className="mt-3 inline-block">
                <Button size="sm" variant="outline">
                  Go to My Documents
                </Button>
              </Link>
            </div>
          ) : (
            <form onSubmit={handleCompare} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-slate-700">
                    First Medicine
                  </label>
                  <select
                    value={docAId}
                    onChange={(e) => setDocAId(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-500 focus:outline-none"
                  >
                    {documents.map((doc) => (
                      <option key={doc.id} value={doc.id}>
                        {doc.drug_name || doc.title} ({doc.filename})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-slate-700">
                    Second Medicine
                  </label>
                  <select
                    value={docBId}
                    onChange={(e) => setDocBId(e.target.value)}
                    className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-teal-500 focus:outline-none"
                  >
                    {documents.map((doc) => (
                      <option key={doc.id} value={doc.id}>
                        {doc.drug_name || doc.title} ({doc.filename})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <span className="mb-2 block text-xs font-semibold text-slate-700">
                  Topics to compare
                </span>
                <div className="flex flex-wrap gap-2">
                  {SECTION_OPTIONS.map((sec) => {
                    const active = selectedSections.includes(sec.key);
                    return (
                      <button
                        key={sec.key}
                        type="button"
                        onClick={() => toggleSection(sec.key)}
                        className={cn(
                          "rounded-full border px-3 py-1 text-xs font-medium transition-colors cursor-pointer",
                          active
                            ? "border-teal-500 bg-teal-50 text-teal-800"
                            : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                        )}
                      >
                        {sec.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="flex justify-end">
                <Button type="submit" disabled={comparing || docAId === docBId}>
                  {comparing ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Comparing labels...
                    </>
                  ) : (
                    <>
                      <GitCompare className="h-4 w-4" />
                      Compare Medicines
                    </>
                  )}
                </Button>
              </div>
            </form>
          )}
        </CardContent>
      </Card>

      {/* Comparison Results */}
      {result && (
        <Card>
          <CardHeader className="border-b border-slate-100">
            <CardTitle>
              {result.doc_a_drug || result.doc_a_name} vs.{" "}
              {result.doc_b_drug || result.doc_b_name}
            </CardTitle>
            <CardDescription>
              Click any page button below to read the exact quote in the original PDF.
            </CardDescription>
          </CardHeader>
          <CardContent className="divide-y divide-slate-200 p-0">
            {result.rows.map((row) => (
              <div key={row.section_key} className="p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-base font-semibold text-slate-900">
                    {row.section_label}
                  </h3>
                  <ComparabilityBadge status={row.comparability} />
                </div>

                <p className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs leading-relaxed text-slate-700">
                  <strong>Key difference:</strong> {row.key_differences}
                </p>

                <div className="grid gap-4 md:grid-cols-2">
                  {/* Medicine A */}
                  <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {result.doc_a_drug || result.doc_a_name}
                      </span>
                      <SideStatusBadge status={row.doc_a.status} />
                    </div>
                    <p className="text-xs leading-relaxed text-slate-700 whitespace-pre-wrap">
                      {row.doc_a.summary}
                    </p>
                    {row.doc_a.citations.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {row.doc_a.citations.map((c) => (
                          <button
                            key={c.chunk_id}
                            type="button"
                            onClick={() =>
                              openEvidence(
                                row.doc_a.citations,
                                c.citation_index,
                                `${result.doc_a_drug || result.doc_a_name} — ${row.section_label}`
                              )
                            }
                            className="inline-flex items-center gap-1 rounded-lg border border-teal-200 bg-teal-50/70 px-2.5 py-1 text-xs font-medium text-teal-800 hover:bg-teal-100 cursor-pointer"
                          >
                            <BookOpen className="h-3 w-3" />
                            Read Page {c.page_number}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Medicine B */}
                  <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900">
                        {result.doc_b_drug || result.doc_b_name}
                      </span>
                      <SideStatusBadge status={row.doc_b.status} />
                    </div>
                    <p className="text-xs leading-relaxed text-slate-700 whitespace-pre-wrap">
                      {row.doc_b.summary}
                    </p>
                    {row.doc_b.citations.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {row.doc_b.citations.map((c) => (
                          <button
                            key={c.chunk_id}
                            type="button"
                            onClick={() =>
                              openEvidence(
                                row.doc_b.citations,
                                c.citation_index,
                                `${result.doc_b_drug || result.doc_b_name} — ${row.section_label}`
                              )
                            }
                            className="inline-flex items-center gap-1 rounded-lg border border-teal-200 bg-teal-50/70 px-2.5 py-1 text-xs font-medium text-teal-800 hover:bg-teal-100 cursor-pointer"
                          >
                            <BookOpen className="h-3 w-3" />
                            Read Page {c.page_number}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Saved Comparisons */}
      {recentComparisons.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-sm">
              <History className="h-4 w-4 text-slate-500" />
              Past Comparisons
            </CardTitle>
          </CardHeader>
          <CardContent className="divide-y divide-slate-100">
            {recentComparisons.map((item) => (
              <div
                key={item.comparison_id}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5"
              >
                <div className="text-xs">
                  <span className="font-semibold text-slate-800">
                    {item.doc_a_drug || item.doc_a_name}
                  </span>{" "}
                  vs.{" "}
                  <span className="font-semibold text-slate-800">
                    {item.doc_b_drug || item.doc_b_name}
                  </span>
                  <span className="ml-2 text-slate-400">
                    {formatDateTime(item.created_at)}
                  </span>
                </div>
                <Button size="sm" variant="outline" onClick={() => setResult(item)}>
                  Open
                </Button>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Source Drawer */}
      {drawerCitations && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]">
          <div className="flex h-full w-full max-w-xl flex-col bg-white p-4 shadow-xl">
            <div className="mb-2 flex justify-end">
              <button
                type="button"
                onClick={() => setDrawerCitations(null)}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 overflow-hidden">
              <EvidenceViewerPanel
                citations={drawerCitations}
                selectedCitationIndex={drawerCitIndex}
                onSelectCitation={setDrawerCitIndex}
                title={drawerTitle}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
