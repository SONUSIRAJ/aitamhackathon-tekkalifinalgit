# Medical RAG Citation Validation

**Date:** 2026-12-16

---

## 1. Root Cause of Repeated `Source: ferritin_panel.pdf (#0)`

- Multiple test/runtime uploads of `ferritin_panel.pdf` existed in `patient_knowledge` Qdrant collection under distinct `document_id`s (`doc-7aa6978d31`, `doc-7a2e6398e4`, `doc-805acbd6d2`), each indexed at `chunk_index: 0`.
- On casual greetings (`"hi"`, `"yo"`), Qdrant retrieval still executed and returned those 3 chunks with `score: 0.0`.
- Neither `_build_citations()` nor `AiAssistantPage.js` deduplicated citations or filtered `score <= 0.05` fallback results.

## 2. Validation Rules Implemented

1. **Greeting Gate:** `is_casual_greeting()` skips Qdrant retrieval entirely for greetings/small talk (`citations == []`).
2. **Low-Relevance Filter:** Numeric scores `<= 0.05` are excluded in `_build_citations()`.
3. **Deduplication:** Both backend (`_build_citations`) and frontend (`AiAssistantPage.js`) deduplicate by `(normalized_file_name, page_number_or_chunk_index)`.
4. **Multi-Page & Multi-Document Preservation:** Distinct pages (`Page 1`, `Page 2`) of the same document and distinct documents (`WHO Anaemia & Hb Reference`, `ferritin_panel.pdf`) are preserved.
