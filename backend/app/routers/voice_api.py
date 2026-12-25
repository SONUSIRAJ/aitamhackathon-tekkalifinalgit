"""
Grok Voice Session, Qdrant RAG Search, Long-Term Memory & Conversation History Endpoints.
"""

import os
from typing import Dict, Optional

import certifi
import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

os.environ.setdefault("SSL_CERT_FILE", certifi.where())

from app.config import settings
from app.models.schemas import MemoryCreate, MemoryUpdate, RagSearchQuery
from app.services.memory import (
    add_memory,
    append_message,
    clear_all_conversations,
    create_conversation,
    delete_conversation,
    delete_memory,
    get_conversation_messages,
    list_conversations,
    list_memories,
    update_memory,
)
from app.services.rag import medical_knowledge_rag, merge_rag_chunks, rag_service
from app.services.security import (
    check_patient_access,
    enforce_rate_limit,
    get_current_user,
    log_audit,
    resolve_patient_id_for_user,
)

router = APIRouter(prefix="/api", tags=["grok-voice-rag-memory"])

DEFAULT_PATIENT_ID = "PT-SR-0042"


@router.post("/voice/session")
async def create_grok_voice_session(
    request: Request,
    patient_id: str = DEFAULT_PATIENT_ID,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """
    Mints a short-lived ephemeral xAI Realtime client secret (never exposes permanent XAI_API_KEY).
    Includes user memories and safety instructions for the voice session.
    """
    enforce_rate_limit(request, limit=30, window_seconds=60)
    check_patient_access(user, patient_id, mode="read")

    memories = list_memories(user["sub"], patient_id)
    memory_block = "\n".join(f"- [{m['category']}] {m['memory']}" for m in memories[:20]) or "None saved yet."

    system_instructions = (
        "You are the Inochi Multilingual Healthcare Support Assistant.\n"
        "LANGUAGE: Automatically detect English, Hindi, Telugu, or mixed-language speech and reply naturally in the user's language.\n"
        "SAFETY: Never diagnose diseases or prescribe medication. Always distinguish patient-provided facts, extracted document text, and clinician-confirmed findings.\n"
        f"AUTHORIZED USER MEMORIES:\n{memory_block}"
    )

    if not settings.cloud_ai_enabled or not settings.xai_api_key:
        log_audit(user["sub"], user["role"], "voice_session_unconfigured", "voice_session", "", patient_id, "allowed")
        reason = (
            "Cloud AI providers are disabled by policy (local-first zero-spend mode)."
            if not settings.cloud_ai_enabled
            else "XAI_API_KEY is not configured in .env yet."
        )
        return {
            "configured": False,
            "cloud_ai_enabled": bool(settings.cloud_ai_enabled),
            "model": settings.grok_voice_model,
            "ws_url": f"wss://api.x.ai/v1/realtime?model={settings.grok_voice_model}",
            "instructions": system_instructions,
            "message": reason,
        }

    url = "https://api.x.ai/v1/realtime/client_secrets"
    headers = {
        "Authorization": f"Bearer {settings.xai_api_key}",
        "Content-Type": "application/json",
    }
    payload = {"expires_after": {"seconds": 60}}

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(url, headers=headers, json=payload)
        if response.status_code not in (200, 201):
            raise HTTPException(status_code=502, detail="Could not create Grok voice ephemeral token from xAI.")
        token_data = response.json()
        log_audit(user["sub"], user["role"], "voice_session_created", "voice_session", "", patient_id, "allowed")
        return {
            "configured": True,
            "model": settings.grok_voice_model,
            "ws_url": f"wss://api.x.ai/v1/realtime?model={settings.grok_voice_model}",
            "instructions": system_instructions,
            **token_data,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"xAI realtime token request failed: {exc}")


@router.post("/rag/search")
def search_patient_rag(
    payload: RagSearchQuery,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    enforce_rate_limit(request, limit=60, window_seconds=60)
    patient_id = resolve_patient_id_for_user(user, payload.patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, patient_id, mode="read")
    q_vec = None
    if payload.query and payload.query.strip():
        try:
            from app.services.rag import embed_text

            q_vec = embed_text(payload.query)
        except Exception:
            q_vec = None
    patient_chunks = rag_service.search_patient_knowledge(patient_id, payload.query, limit=payload.limit, query_vector=q_vec)
    for c in patient_chunks:
        c.setdefault("source_type", "patient_document")

    knowledge_chunks = []
    if getattr(payload, "include_knowledge", True):
        raw_k = medical_knowledge_rag.search(payload.query, limit=payload.limit, approved_only=True, query_vector=q_vec)
        for kc in raw_k:
            knowledge_chunks.append(
                {
                    **kc,
                    "file_name": kc.get("title") or kc.get("source_id") or "Approved Medical Reference",
                    "source_type": "approved_medical_knowledge",
                }
            )

    combined = merge_rag_chunks(
        patient_chunks,
        knowledge_chunks,
        max_patient=payload.limit,
        max_knowledge=payload.limit,
        min_score=0.45,
        query=payload.query,
    )
    log_audit(user["sub"], user["role"], "rag_search", "qdrant_knowledge", patient_id, patient_id, "allowed")
    return {
        "patient_id": patient_id,
        "query": payload.query,
        "embed_model": settings.ollama_embed_model,
        "chunks": combined,
        "patient_chunks": patient_chunks,
        "knowledge_chunks": knowledge_chunks,
        "notice": "Untrusted extracted reference chunks; verify against original uploaded document or approved medical source.",
    }


@router.get("/memories")
def api_list_memories(patient_id: str = DEFAULT_PATIENT_ID, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    check_patient_access(user, patient_id, mode="read")
    return {"memories": list_memories(user["sub"], patient_id)}


@router.post("/memories")
def api_add_memory(payload: MemoryCreate, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    check_patient_access(user, payload.patient_id, mode="read")
    mem = add_memory(user["sub"], payload.patient_id, payload.category, payload.memory)
    return {"memory": mem}


@router.patch("/memories/{memory_id}")
def api_update_memory(memory_id: str, payload: MemoryUpdate, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    mem = update_memory(user["sub"], memory_id, payload.memory)
    if not mem:
        raise HTTPException(status_code=404, detail="Memory item not found for this user.")
    return {"memory": mem}


@router.delete("/memories/{memory_id}")
def api_delete_memory(memory_id: str, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    ok = delete_memory(user["sub"], memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory item not found for this user.")
    return {"deleted": memory_id}


@router.get("/conversations")
def api_list_conversations(patient_id: Optional[str] = None, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    return {"conversations": list_conversations(user["sub"], resolved_pid)}


@router.post("/conversations")
def api_create_conversation(
    title: str = "New Health Conversation",
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="read")
    return {"conversation": create_conversation(user["sub"], resolved_pid, title)}


@router.get("/conversations/{conversation_id}")
def api_get_conversation(conversation_id: str, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    msgs = get_conversation_messages(user["sub"], conversation_id)
    if msgs is None:
        raise HTTPException(status_code=404, detail="Conversation not found or unauthorized.")
    return {"conversation_id": conversation_id, "messages": msgs}


@router.post("/conversations/{conversation_id}/messages")
def api_append_voice_message(
    conversation_id: str,
    role: str,
    content: str,
    language: str = "en",
    action_outcome: str = "",
    action_id: str = "",
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    if role not in ("user", "assistant"):
        raise HTTPException(status_code=400, detail="Role must be 'user' or 'assistant'.")
    meta = {}
    if action_outcome:
        meta["action_outcome"] = action_outcome
    if action_id:
        meta["action_id"] = action_id
    prov = "patient_provided" if (role == "user" or action_outcome == "applied") else "ai_suggested"
    msg = append_message(user["sub"], conversation_id, role, content, language, provenance=prov, meta=meta)
    if not msg:
        raise HTTPException(status_code=404, detail="Conversation not found or unauthorized.")
    return {"message": msg}


class ConversationRename(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)


@router.patch("/conversations/{conversation_id}")
def api_rename_conversation(
    conversation_id: str,
    payload: ConversationRename,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    from app.db.sqlite_db import sqlite_db, now_iso
    with sqlite_db.connect() as conn:
        cur = conn.execute(
            "UPDATE conversations SET title=?, updated_at=? WHERE id=? AND user_id=?",
            (payload.title.strip(), now_iso(), conversation_id, user["sub"]),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Conversation not found or unauthorized.")
    return {"id": conversation_id, "title": payload.title.strip()}


@router.delete("/conversations/{conversation_id}")
def api_delete_conversation(conversation_id: str, user: Dict[str, str] = Depends(get_current_user)) -> dict:
    ok = delete_conversation(user["sub"], conversation_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Conversation not found or unauthorized.")
    log_audit(user["sub"], user["role"], "delete_conversation", "conversations", conversation_id, None, "allowed")
    return {"deleted": conversation_id}


@router.delete("/conversations")
def api_clear_all_conversations(
    patient_id: Optional[str] = None,
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    resolved_pid = resolve_patient_id_for_user(user, patient_id, DEFAULT_PATIENT_ID)
    check_patient_access(user, resolved_pid, mode="write")
    count = clear_all_conversations(user["sub"], resolved_pid)
    log_audit(user["sub"], user["role"], "clear_all_conversations", "conversations", resolved_pid, resolved_pid, "allowed")
    return {"deleted_count": count}


class TtsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    language: str = Field(default="en", pattern="^(en|hi|te)$")
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


EDGE_TTS_VOICES = {
    "en": "en-IN-NeerjaNeural",
    "hi": "hi-IN-SwaraNeural",
    "te": "te-IN-ShrutiNeural",
}


@router.post("/voice/transcribe")
async def transcribe_voice_input(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form("auto"),
    user: Dict[str, str] = Depends(get_current_user),
) -> dict:
    """Transcribe microphone audio using Groq Whisper (whisper-large-v3-turbo) for EN/HI/TE."""
    enforce_rate_limit(request, limit=30, window_seconds=60)
    api_key = getattr(settings, "groq_api_key", "")
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="GROQ_API_KEY is not configured in backend .env for Whisper transcription.",
        )

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording.")

    form_data = {
        "model": "whisper-large-v3-turbo",
        "response_format": "verbose_json",
    }
    if language in ("en", "hi", "te"):
        form_data["language"] = language

    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                data=form_data,
                files={"file": (file.filename or "recording.webm", audio_bytes, file.content_type or "audio/webm")},
            )
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail=f"Groq Whisper transcription failed ({resp.status_code}).")
        payload = resp.json()
        return {
            "text": str(payload.get("text") or "").strip(),
            "language": str(payload.get("language") or language),
            "provider": "groq:whisper-large-v3-turbo",
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Transcription error: {exc}") from exc


@router.post("/voice/tts")
async def synthesize_voice_output(
    payload: TtsRequest,
    request: Request,
    user: Dict[str, str] = Depends(get_current_user),
) -> Response:
    """
    Synthesize speech for AI answers:
    - Uses Groq TTS (canopylabs/orpheus-v1-english) for English when GROQ_API_KEY is configured.
    - Uses Edge-TTS neural voices (en-IN / hi-IN / te-IN) for Hindi, Telugu, and fallback.
    """
    enforce_rate_limit(request, limit=40, window_seconds=60)
    api_key = getattr(settings, "groq_api_key", "")

    if payload.language == "en" and api_key and getattr(settings, "cloud_ai_enabled", False):
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    "https://api.groq.com/openai/v1/audio/speech",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": "canopylabs/orpheus-v1-english",
                        "input": payload.text,
                        "voice": "troy",
                        "response_format": "wav",
                    },
                )
            if resp.status_code < 400 and resp.content:
                return Response(
                    content=resp.content,
                    media_type="audio/wav",
                    headers={"X-TTS-Provider": "groq:orpheus-v1-english"},
                )
        except Exception:
            pass  # Fall through to Edge-TTS

    try:
        import edge_tts

        voice = EDGE_TTS_VOICES.get(payload.language, EDGE_TTS_VOICES["en"])
        rate_pct = int(round((payload.speed - 1.0) * 100))
        rate_str = f"{rate_pct:+d}%"
        comm = edge_tts.Communicate(payload.text, voice, rate=rate_str)
        audio_buf = bytearray()
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                audio_buf.extend(chunk["data"])
        if not audio_buf:
            raise HTTPException(status_code=502, detail="TTS returned empty audio.")
        return Response(
            content=bytes(audio_buf),
            media_type="audio/mpeg",
            headers={"X-TTS-Provider": f"edge-tts:{voice}"},
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"TTS synthesis failed: {exc}") from exc
