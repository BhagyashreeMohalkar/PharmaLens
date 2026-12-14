# PharmaLens

**Making pharmaceutical knowledge searchable, understandable, and evidence-backed.**

PharmaLens is an educational, AI-powered pharmaceutical document intelligence platform built with **Retrieval-Augmented Generation (RAG)**. Users can upload pharmaceutical PDFs (drug labels, monographs, regulatory documents), ask natural-language questions grounded strictly in retrieved passages with page-level citations, inspect original source pages, and compare two drug documents side by side.

> **Disclaimer:** PharmaLens is an educational and informational retrieval tool. It is not intended to diagnose diseases, prescribe medications, or make clinical treatment recommendations.

## Architecture Overview

- **Frontend:** Next.js 16 (App Router) + React + TypeScript + Tailwind CSS + Lucide icons
- **Backend:** Python + FastAPI + Pydantic + SQLAlchemy (SQLite locally, PostgreSQL-ready)
- **RAG Pipeline:**
  - `PyMuPDF` — page-by-page PDF text extraction and cleaning
  - Custom section-aware chunker — preserves `page_number`, FDA/monograph section headings, and overlap
  - `Sentence Transformers` (`all-MiniLM-L6-v2`) — local, free semantic embeddings
  - `ChromaDB` — persistent local vector store with document-ID filtering
  - `Google Gemini API` (`gemini-3.5-flash-lite` via `google-genai`) — structured, citation-grounded generation

## Setup & Running Locally

### 1. Configure Environment
```powershell
Copy-Item d:\PharmaLens\.env.example d:\PharmaLens\.env
```
Add your free Google AI Studio API key (`GEMINI_API_KEY=...`) inside `d:\PharmaLens\.env`.

### 2. Run the FastAPI Backend
```powershell
cd d:\PharmaLens\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
API docs are available at `http://127.0.0.1:8000/docs`.

### 3. Run the Next.js Frontend
```powershell
cd d:\PharmaLens\frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

## Running Tests & Verification

```powershell
# Backend unit & API tests (Phases 1-6)
cd d:\PharmaLens\backend
.\.venv\Scripts\python.exe -m pytest -v

# Frontend build & lint
cd d:\PharmaLens\frontend
npm run build
npm run lint
```
