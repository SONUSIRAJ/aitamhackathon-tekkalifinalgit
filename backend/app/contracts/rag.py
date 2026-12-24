"""
RAG Integration Contract wired to Qdrant + Ollama `nomic-embed-text:latest`.

Preserves `MedicalKnowledgeRetriever` and `StubMedicalKnowledgeRetriever` while
exposing `QdrantMedicalKnowledgeRetriever` backed by `medical_knowledge_rag`.
"""

from dataclasses import dataclass, field
from typing import List, Protocol


@dataclass(frozen=True)
class ReferenceChunk:
    chunk_id: str
    source_title: str
    source_version: str
    passage: str
    similarity_score: float


@dataclass(frozen=True)
class RetrievalResult:
    status: str  # "not_configured" | "ready" | "error"
    query_summary: str
    chunks: List[ReferenceChunk] = field(default_factory=list)
    notice: str = ""


class MedicalKnowledgeRetriever(Protocol):
    """Contract for trusted medical corpus ingestion & vector search."""

    def ingest_reference(self, title: str, version: str, content: str) -> dict:
        ...

    def retrieve_evidence(self, patient_context: str, top_k: int = 4) -> RetrievalResult:
        ...


class QdrantMedicalKnowledgeRetriever:
    """Live medical knowledge retriever backed by Qdrant and Ollama `nomic-embed-text:latest`."""

    def ingest_reference(self, title: str, version: str, content: str) -> dict:
        from app.services.rag import medical_knowledge_rag
        import uuid

        source_id = f"src-{uuid.uuid5(uuid.NAMESPACE_DNS, f'{title}:{version}').hex[:12]}"
        chunk_count = medical_knowledge_rag.index_document(
            source_id=source_id,
            title=title,
            text=content,
            metadata={"version": version, "approval_status": "pending"},
        )
        return {
            "status": "indexed_pending_approval",
            "source_id": source_id,
            "title": title,
            "version": version,
            "chunk_count": chunk_count,
        }

    def retrieve_evidence(self, patient_context: str, top_k: int = 4) -> RetrievalResult:
        from app.services.rag import medical_knowledge_rag

        if not (patient_context or "").strip():
            return RetrievalResult(status="ready", query_summary="", chunks=[], notice="Empty query.")
        try:
            raw = medical_knowledge_rag.search(patient_context, limit=top_k, approved_only=True)
            chunks = [
                ReferenceChunk(
                    chunk_id=f"{c.get('source_id', '')}:{c.get('chunk_index', 0)}",
                    source_title=str(c.get("title") or c.get("source_id") or "Medical Reference"),
                    source_version=str(c.get("version") or "1.0"),
                    passage=str(c.get("text") or ""),
                    similarity_score=float(c.get("score") or 0.0),
                )
                for c in raw
            ]
            return RetrievalResult(
                status="ready",
                query_summary=patient_context[:120],
                chunks=chunks,
                notice="Retrieved from approved medical references in Qdrant using nomic-embed-text embeddings.",
            )
        except Exception as exc:
            return RetrievalResult(
                status="error",
                query_summary=patient_context[:120],
                chunks=[],
                notice=f"RAG retrieval error: {exc}",
            )


class StubMedicalKnowledgeRetriever:
    """Placeholder fallback when vector store is intentionally disconnected."""

    def ingest_reference(self, title: str, version: str, content: str) -> dict:
        return {
            "status": "not_configured",
            "title": title,
            "version": version,
            "message": "No vector store connected.",
        }

    def retrieve_evidence(self, patient_context: str, top_k: int = 4) -> RetrievalResult:
        return RetrievalResult(
            status="not_configured",
            query_summary=patient_context[:120],
            chunks=[],
            notice="RAG retrieval is not enabled in stub mode.",
        )
