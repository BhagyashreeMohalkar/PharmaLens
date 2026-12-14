"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  FileText,
  Layers,
  Loader2,
  Trash2,
  UploadCloud,
  X,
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
import {
  deleteDocument,
  getDocumentChunks,
  getDocumentDetail,
  listDocuments,
  uploadDocument,
} from "@/lib/api";
import { cn, formatBytes, formatDateTime } from "@/lib/utils";
import type {
  DocumentChunksResponse,
  DocumentDetailResponse,
  DocumentResponse,
} from "@/types/api";

export function KnowledgeBaseView() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [documents, setDocuments] = useState<DocumentResponse[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Upload state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [drugName, setDrugName] = useState("");
  const [title, setTitle] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);

  // Delete state
  const [deletingId, setDeletingId] = useState<string | null>(null);

  // Preview drawer state
  const [inspectDoc, setInspectDoc] = useState<DocumentDetailResponse | null>(null);
  const [inspectChunks, setInspectChunks] = useState<DocumentChunksResponse | null>(null);
  const [inspectTab, setInspectTab] = useState<"pages" | "chunks">("pages");
  const [inspectLoading, setInspectLoading] = useState(false);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const docs = await listDocuments();
      setDocuments(docs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    listDocuments()
      .then((docs) => {
        if (!active) return;
        setDocuments(docs);
        setError(null);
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

  const handleFilePick = (file: File | null) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Please choose a PDF (.pdf) file.");
      return;
    }
    setError(null);
    setUploadNotice(null);
    setSelectedFile(file);
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) {
      setError("Choose a PDF file first.");
      return;
    }

    setUploading(true);
    setError(null);
    setUploadNotice(null);
    try {
      const created = await uploadDocument(selectedFile, {
        title: title.trim() || undefined,
        drugName: drugName.trim() || undefined,
      });
      setSelectedFile(null);
      setTitle("");
      setDrugName("");
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      if (created.status === "failed") {
        setError(created.error_message || "Could not read text from this PDF.");
      } else {
        setUploadNotice(
          `Added "${created.drug_name || created.title}" (${created.page_count} pages) — ready for questions and comparisons.`
        );
      }
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not upload this PDF.");
    } finally {
      setUploading(false);
    }
  };

  const handleDelete = async (doc: DocumentResponse) => {
    const label = doc.drug_name || doc.title;
    if (!window.confirm(`Remove "${label}" from your documents?`)) {
      return;
    }
    setDeletingId(doc.id);
    setError(null);
    try {
      await deleteDocument(doc.id);
      if (inspectDoc?.id === doc.id) {
        setInspectDoc(null);
        setInspectChunks(null);
      }
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete this document.");
    } finally {
      setDeletingId(null);
    }
  };

  const openInspector = async (docId: string) => {
    setInspectLoading(true);
    setInspectTab("pages");
    try {
      const [detail, chunks] = await Promise.all([
        getDocumentDetail(docId),
        getDocumentChunks(docId, 50, 0),
      ]);
      setInspectDoc(detail);
      setInspectChunks(chunks);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open document preview.");
    } finally {
      setInspectLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">
          My Medicine Documents
        </h1>
        <p className="text-sm text-slate-500">
          Upload medicine labels or leaflets (PDF). Tip: typing the medicine name makes it much easier to recognize later.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {uploadNotice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
          {uploadNotice}
        </div>
      )}

      {/* Upload Form Card */}
      <Card>
        <CardHeader>
          <CardTitle>Add a Medicine PDF</CardTitle>
          <CardDescription>
            Supports text-based PDFs up to 20 MB (for example, official FDA labels from DailyMed).
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleUpload} className="space-y-4">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                handleFilePick(e.dataTransfer.files?.[0] || null);
              }}
              onClick={() => fileInputRef.current?.click()}
              className={cn(
                "flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-7 text-center transition-colors",
                dragActive
                  ? "border-teal-500 bg-teal-50/60"
                  : "border-slate-200 bg-slate-50/70 hover:border-teal-300 hover:bg-slate-50"
              )}
            >
              <UploadCloud className="h-8 w-8 text-teal-600" />
              <p className="mt-2 text-sm font-medium text-slate-800">
                {selectedFile ? selectedFile.name : "Drop a PDF here, or click to pick a file"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {selectedFile ? `${formatBytes(selectedFile.size)} selected` : "PDF files up to 20 MB"}
              </p>
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,application/pdf"
                className="hidden"
                onChange={(e) => handleFilePick(e.target.files?.[0] || null)}
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">
                  Medicine Name (Recommended)
                </label>
                <input
                  type="text"
                  value={drugName}
                  onChange={(e) => setDrugName(e.target.value)}
                  placeholder="e.g., Metformin, Ibuprofen"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">
                  Label Title (Optional)
                </label>
                <input
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., FDA Prescribing Information"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-teal-500 focus:outline-none"
                />
              </div>
            </div>

            <div className="flex items-center justify-end gap-3">
              {selectedFile && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setSelectedFile(null);
                    if (fileInputRef.current) fileInputRef.current.value = "";
                  }}
                >
                  Clear
                </Button>
              )}
              <Button type="submit" disabled={!selectedFile || uploading}>
                {uploading ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Reading PDF...
                  </>
                ) : (
                  <>
                    <UploadCloud className="h-4 w-4" />
                    Add Document
                  </>
                )}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {/* Document Library */}
      <Card>
        <CardHeader>
          <CardTitle>Saved Documents ({documents.length})</CardTitle>
          <CardDescription>
            Preview pages or remove documents you no longer need.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="py-10 text-center text-sm text-slate-400">
              Loading your documents...
            </div>
          ) : documents.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/70 py-10 text-center">
              <FileText className="mx-auto h-7 w-7 text-slate-400" />
              <p className="mt-2 text-sm font-medium text-slate-700">
                No documents uploaded yet
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Add a PDF above to start asking questions or comparing medicines.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100">
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-900">
                        {doc.drug_name || doc.title}
                      </span>
                      <StatusBadge status={doc.status} />
                    </div>
                    <p className="truncate text-xs text-slate-500">
                      {doc.drug_name && doc.title !== doc.drug_name ? `${doc.title} · ` : ""}
                      {doc.page_count} pages · {formatBytes(doc.file_size_bytes)} · Added{" "}
                      {formatDateTime(doc.created_at)}
                    </p>
                    {doc.error_message && (
                      <p className="text-xs text-red-600">{doc.error_message}</p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => openInspector(doc.id)}
                    >
                      <BookOpen className="h-3.5 w-3.5" />
                      Preview
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      disabled={deletingId === doc.id}
                      onClick={() => handleDelete(doc)}
                    >
                      {deletingId === doc.id ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" />
                      )}
                      Remove
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Document Preview Drawer */}
      {(inspectLoading || inspectDoc) && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]">
          <div className="flex h-full w-full max-w-2xl flex-col bg-white shadow-xl">
            <div className="flex items-start justify-between border-b border-slate-200 px-6 py-4">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">
                  {inspectDoc?.drug_name || inspectDoc?.title || "Opening document..."}
                </h2>
                {inspectDoc && (
                  <p className="text-xs text-slate-500">
                    {inspectDoc.filename} · {inspectDoc.page_count} pages
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => {
                  setInspectDoc(null);
                  setInspectChunks(null);
                }}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 cursor-pointer"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="flex items-center justify-between border-b border-slate-200 px-6 py-2.5">
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setInspectTab("pages")}
                  className={cn(
                    "rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                    inspectTab === "pages"
                      ? "bg-teal-50 text-teal-800 border border-teal-200"
                      : "text-slate-600 hover:bg-slate-100"
                  )}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <FileText className="h-3.5 w-3.5" />
                    Pages ({inspectDoc?.pages.length ?? 0})
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setInspectTab("chunks")}
                  className={cn(
                    "rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer",
                    inspectTab === "chunks"
                      ? "bg-teal-50 text-teal-800 border border-teal-200"
                      : "text-slate-600 hover:bg-slate-100"
                  )}
                >
                  <span className="inline-flex items-center gap-1.5">
                    <Layers className="h-3.5 w-3.5" />
                    Searchable Sections ({inspectChunks?.total_chunks ?? 0})
                  </span>
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-6 space-y-3">
              {inspectLoading ? (
                <div className="flex items-center justify-center py-12 text-sm text-slate-500">
                  <Loader2 className="mr-2 h-4 w-4 animate-spin text-teal-600" />
                  Opening preview...
                </div>
              ) : inspectTab === "pages" ? (
                inspectDoc?.pages.map((page) => (
                  <div
                    key={page.page_number}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-4"
                  >
                    <div className="mb-1.5 flex items-center justify-between">
                      <Badge tone="blue">Page {page.page_number}</Badge>
                    </div>
                    <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-700">
                      {page.preview || "(No text on this page)"}
                    </p>
                  </div>
                ))
              ) : (
                inspectChunks?.chunks.map((chunk) => (
                  <div
                    key={chunk.chunk_id}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-4"
                  >
                    <div className="mb-2 flex flex-wrap items-center gap-2">
                      <Badge tone="blue">Page {chunk.page_number}</Badge>
                      <Badge tone="neutral">{chunk.section}</Badge>
                    </div>
                    <p className="whitespace-pre-wrap text-xs leading-relaxed text-slate-700">
                      {chunk.text}
                    </p>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
