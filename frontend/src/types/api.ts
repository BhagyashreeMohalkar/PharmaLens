/** TypeScript interfaces matching PharmaLens FastAPI Pydantic schemas. */

export interface HealthResponse {
  status: string;
  app_name: string;
  database: string;
  llm_configured: boolean;
  embedding_model: string;
}

export interface RecentQueryItem {
  id: string;
  question: string;
  evidence_sufficient: boolean;
  created_at: string;
}

export interface DashboardStatsResponse {
  total_documents: number;
  indexed_documents: number;
  total_chunks: number;
  recent_queries: RecentQueryItem[];
}

export interface DocumentResponse {
  id: string;
  filename: string;
  title: string;
  drug_name: string | null;
  file_size_bytes: number;
  page_count: number;
  chunk_count: number;
  status: "pending" | "processing" | "extracted" | "indexed" | "failed" | string;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface PageSummary {
  page_number: number;
  char_count: number;
  preview: string;
}

export interface DocumentDetailResponse extends DocumentResponse {
  pages: PageSummary[];
}

export interface DocumentPageResponse {
  document_id: string;
  filename: string;
  title: string;
  page_number: number;
  total_pages: number;
  char_count: number;
  text: string;
}

export interface ChunkPreview {
  chunk_id: string;
  document_id: string;
  document_name: string;
  drug_name: string | null;
  page_number: number;
  section: string;
  chunk_index: int_or_number;
  char_count: number;
  text: string;
}

type int_or_number = number;

export interface DocumentChunksResponse {
  document_id: string;
  filename: string;
  chunk_size: number;
  chunk_overlap: number;
  total_chunks: number;
  chunks: ChunkPreview[];
}

export interface DeleteDocumentResponse {
  deleted: boolean;
  id: string;
}

export interface ConversationTurnSchema {
  role: "user" | "assistant";
  content: string;
}

export interface AssistantAskRequest {
  question: string;
  document_ids?: string[] | null;
  session_id?: string | null;
  conversation_history?: ConversationTurnSchema[] | null;
  top_k?: number;
}

export interface CitationResponse {
  citation_index: number;
  chunk_id: string;
  document_id: string;
  document_name: string;
  drug_name: string;
  page_number: number;
  section: string;
  passage: string;
  similarity_score: number;
  cited_in_answer: boolean;
}

export interface RetrievalDebugInfo {
  effective_query: string;
  chunks_retrieved: number;
  chunks_filtered_out: number;
  min_similarity_score: number;
  embedding_model: string;
  llm_model: string;
}

export interface AssistantAskResponse {
  history_id: string;
  session_id: string;
  question: string;
  answer: string;
  evidence_sufficient: boolean;
  missing_information_note: string | null;
  citations: CitationResponse[];
  retrieval_debug: RetrievalDebugInfo;
}

export interface QAHistoryItem {
  id: string;
  session_id: string;
  question: string;
  answer: string;
  evidence_sufficient: boolean;
  citations: CitationResponse[];
  created_at: string;
}

export interface CompareRequest {
  doc_a_id: string;
  doc_b_id: string;
  sections?: string[] | null;
  top_k_per_section?: number;
}

export type SideStatus = "present" | "confirmed_absent" | "not_found_in_retrieved";
export type ComparabilityStatus = "comparable" | "partial_evidence" | "not_comparable";

export interface ComparisonSideResponse {
  status: SideStatus;
  summary: string;
  citations: CitationResponse[];
}

export interface ComparisonRowResponse {
  section_key: string;
  section_label: string;
  comparability: ComparabilityStatus;
  key_differences: string;
  doc_a: ComparisonSideResponse;
  doc_b: ComparisonSideResponse;
}

export interface CompareResponse {
  comparison_id: string;
  doc_a_id: string;
  doc_a_name: string;
  doc_a_drug: string | null;
  doc_b_id: string;
  doc_b_name: string;
  doc_b_drug: string | null;
  rows: ComparisonRowResponse[];
  llm_model: string;
  created_at: string;
}
