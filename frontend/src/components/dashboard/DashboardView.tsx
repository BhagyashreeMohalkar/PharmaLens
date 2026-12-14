"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  GitCompare,
  MessageCircleQuestion,
  Search,
  Upload,
} from "lucide-react";

import { StatusBadge } from "@/components/documents/StatusBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { getDashboardStats, listDocuments } from "@/lib/api";
import { formatDateTime } from "@/lib/utils";
import type { DashboardStatsResponse, DocumentResponse } from "@/types/api";

export function DashboardView() {
  const [stats, setStats] = useState<DashboardStatsResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statsRes, docsRes] = await Promise.all([
        getDashboardStats(),
        listDocuments(),
      ]);
      setStats(statsRes);
      setDocuments(docsRes);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to connect to the PharmaLens server."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([getDashboardStats(), listDocuments()])
      .then(([statsRes, docsRes]) => {
        if (!active) return;
        setStats(statsRes);
        setDocuments(docsRes);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof Error
            ? err.message
            : "Unable to connect to the PharmaLens server."
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="space-y-6">
      {/* Friendly Hero */}
      <div className="flex flex-col gap-4 rounded-2xl border border-teal-200/70 bg-white p-6 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Understand medicine leaflets in seconds
          </h1>
          <p className="max-w-2xl text-sm text-slate-600">
            Upload drug PDFs, ask everyday questions with page references, and compare two medicines side by side.
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <Link href="/knowledge-base">
            <Button>
              <Upload className="h-4 w-4" />
              Upload PDF
            </Button>
          </Link>
          <Link href="/assistant">
            <Button variant="outline">
              <MessageCircleQuestion className="h-4 w-4" />
              Ask a Question
            </Button>
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <p className="font-medium">Could not reach the PharmaLens server</p>
          <p className="mt-1 text-red-700">{error}</p>
          <Button size="sm" variant="outline" className="mt-3" onClick={loadData}>
            Try Again
          </Button>
        </div>
      )}

      {/* Simple 3-Step Workflow Cards */}
      <div className="grid gap-4 md:grid-cols-3">
        <Link href="/knowledge-base" className="group">
          <Card className="h-full transition-all group-hover:border-teal-300 group-hover:shadow-sm">
            <CardHeader>
              <div className="mb-1 flex items-center justify-between">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-teal-50 text-xs font-bold text-teal-700">
                  1
                </span>
                <ArrowRight className="h-4 w-4 text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:text-teal-600" />
              </div>
              <CardTitle className="flex items-center gap-2 text-base">
                <BookOpen className="h-4 w-4 text-teal-600" />
                Add Your Documents
              </CardTitle>
              <CardDescription>
                Upload medicine labels or leaflets (PDF). Currently{" "}
                <strong className="text-slate-700">
                  {loading ? "..." : (stats?.indexed_documents ?? 0)}
                </strong>{" "}
                ready to search.
              </CardDescription>
            </CardHeader>
          </Card>
        </Link>

        <Link href="/assistant" className="group">
          <Card className="h-full transition-all group-hover:border-teal-300 group-hover:shadow-sm">
            <CardHeader>
              <div className="mb-1 flex items-center justify-between">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-teal-50 text-xs font-bold text-teal-700">
                  2
                </span>
                <ArrowRight className="h-4 w-4 text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:text-teal-600" />
              </div>
              <CardTitle className="flex items-center gap-2 text-base">
                <MessageCircleQuestion className="h-4 w-4 text-teal-600" />
                Ask Questions
              </CardTitle>
              <CardDescription>
                Ask about side effects, warnings, or uses and jump straight to the exact PDF page.
              </CardDescription>
            </CardHeader>
          </Card>
        </Link>

        <Link href="/comparison" className="group">
          <Card className="h-full transition-all group-hover:border-teal-300 group-hover:shadow-sm">
            <CardHeader>
              <div className="mb-1 flex items-center justify-between">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-teal-50 text-xs font-bold text-teal-700">
                  3
                </span>
                <ArrowRight className="h-4 w-4 text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:text-teal-600" />
              </div>
              <CardTitle className="flex items-center gap-2 text-base">
                <GitCompare className="h-4 w-4 text-teal-600" />
                Compare Two Medicines
              </CardTitle>
              <CardDescription>
                See side-by-side differences in uses, warnings, and side effects between two labels.
              </CardDescription>
            </CardHeader>
          </Card>
        </Link>
      </div>

      {/* Your Medicines & Recent Questions */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Your Uploaded Documents</CardTitle>
              <CardDescription>
                {loading
                  ? "Checking library..."
                  : `${stats?.total_documents ?? 0} total PDFs`}
              </CardDescription>
            </div>
            <Link href="/knowledge-base" className="text-xs font-medium text-teal-700 hover:underline">
              Manage
            </Link>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="py-6 text-center text-sm text-slate-400">Loading documents...</p>
            ) : documents.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center">
                <p className="text-sm font-medium text-slate-700">No medicine PDFs yet</p>
                <p className="mt-1 text-xs text-slate-500">
                  Add a medicine PDF to start asking questions or comparing labels.
                </p>
                <Link href="/knowledge-base" className="mt-3 inline-block">
                  <Button size="sm" variant="outline">
                    Upload your first PDF
                  </Button>
                </Link>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {documents.slice(0, 5).map((doc) => (
                  <div key={doc.id} className="flex items-center justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-900">
                        {doc.drug_name || doc.title}
                      </p>
                      <p className="truncate text-xs text-slate-500">
                        {doc.page_count} pages · Added {formatDateTime(doc.created_at)}
                      </p>
                    </div>
                    <StatusBadge status={doc.status} />
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="flex-row items-center justify-between space-y-0">
            <div>
              <CardTitle>Recent Questions</CardTitle>
              <CardDescription>Your latest medicine searches</CardDescription>
            </div>
            <Link href="/assistant" className="text-xs font-medium text-teal-700 hover:underline">
              Ask new
            </Link>
          </CardHeader>
          <CardContent>
            {loading ? (
              <p className="py-6 text-center text-sm text-slate-400">Loading history...</p>
            ) : !stats || stats.recent_queries.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center">
                <Search className="mx-auto h-5 w-5 text-slate-400" />
                <p className="mt-2 text-sm font-medium text-slate-700">No questions asked yet</p>
                <p className="mt-1 text-xs text-slate-500">
                  Questions you ask will show up here for easy review.
                </p>
              </div>
            ) : (
              <div className="divide-y divide-slate-100">
                {stats.recent_queries.map((q) => (
                  <div key={q.id} className="flex items-start justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="line-clamp-2 text-sm text-slate-800">{q.question}</p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        {formatDateTime(q.created_at)}
                      </p>
                    </div>
                    <Badge tone={q.evidence_sufficient ? "teal" : "amber"}>
                      {q.evidence_sufficient ? "Answered" : "Not in PDF"}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
