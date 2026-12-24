from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.provider_manager import AIProviderManager
from app.ai.providers.base import (
    AuthenticationError,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    GenerationTimeoutError,
    InvalidRequestError,
    ModelUnavailableError,
    ProviderUnavailableError,
    RateLimitError,
)
from app.ai.providers.groq_provider import GroqProvider
from app.ai.providers.ollama_provider import OllamaProvider
from app.services.assistant_adapter import AssistantProviderAdapter, is_casual_greeting, is_project_info_query


def _make_req(text: str = "What is ferritin?") -> ChatRequest:
    return ChatRequest(messages=[ChatMessage(role="user", content=text)], system_prompt="Be safe.")


class TestGreetingIntentRouting(unittest.TestCase):
    def test_greetings_detected_across_languages(self):
        for phrase in ("hi", "hello", "yo", "hey", "good morning", "నమస్కారం", "नमस्ते", "thank you", "how are you?"):
            with self.subTest(phrase=phrase):
                self.assertTrue(is_casual_greeting(phrase))

    def test_medical_questions_with_greeting_not_treated_as_casual(self):
        for phrase in (
            "hi, I have chest pain",
            "hello explain my ferritin report",
            "good morning my blood pressure is 160/100",
            "నమస్కారం నాకు జ్వరం ఉంది",
            "नमस्ते मुझे सिरदर्द है",
        ):
            with self.subTest(phrase=phrase):
                self.assertFalse(is_casual_greeting(phrase))

    def test_greeting_skips_rag_and_medical_record_retrieval(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.services.security import get_current_user

        app.dependency_overrides[get_current_user] = lambda: {
            "sub": "DEMO-PT-042",
            "role": "patient",
            "email": "demo.patient@subrosa.example",
        }
        try:
            with (
                patch("app.routers.api.rag_service.search_patient_knowledge") as mock_pat_rag,
                patch("app.routers.api.medical_knowledge_rag.search") as mock_med_rag,
                patch("app.routers.api._load_workspace_payload") as mock_ws,
                patch("app.routers.api.list_memories") as mock_mem,
                patch("app.services.assistant_adapter.ai_manager.chat") as mock_chat,
            ):
                mock_chat.return_value = ChatResponse(
                    request_id="req-greet-1",
                    provider="groq:openai/gpt-oss-20b",
                    model="openai/gpt-oss-20b",
                    content="Hello! How can I help you with your health today?",
                    finish_reason="stop",
                    telemetry={"total_duration_ms": 12.0},
                )
                client = TestClient(app)
                resp = client.post("/api/assistant/query", json={"message": "hi", "language": "en"})
                self.assertEqual(resp.status_code, 200)
                body = resp.json()
                self.assertEqual(body["citations"], [])
                mock_pat_rag.assert_not_called()
                mock_med_rag.assert_not_called()
                mock_ws.assert_not_called()
                mock_mem.assert_not_called()
        finally:
            app.dependency_overrides.clear()


class TestProviderRoutingAndFallback(unittest.TestCase):
    def _manager_with_groq(self) -> tuple[AIProviderManager, MagicMock, MagicMock]:
        groq = MagicMock(spec=GroqProvider)
        groq.name = "groq"
        groq._model = "openai/gpt-oss-20b"
        groq.health_check.return_value = {
            "provider": "groq",
            "status": "ready",
            "reachable": True,
            "model": "openai/gpt-oss-20b",
            "model_available": True,
        }
        mgr = AIProviderManager(primary=groq)
        ollama = MagicMock(spec=OllamaProvider)
        ollama.name = "ollama"
        ollama.default_model = "qwen3.5:latest"
        ollama.health_check.return_value = {
            "provider": "ollama",
            "status": "ready",
            "reachable": True,
            "model": "qwen3.5:latest",
            "model_available": True,
            "embed_model_available": True,
        }
        mgr._ollama = ollama
        return mgr, groq, ollama

    def test_primary_provider_success(self):
        mgr, groq, ollama = self._manager_with_groq()
        groq.chat.return_value = ChatResponse("r1", "groq:openai/gpt-oss-20b", "openai/gpt-oss-20b", "OK", telemetry={})
        res = mgr.chat(_make_req())
        self.assertEqual(res.provider, "groq:openai/gpt-oss-20b")
        ollama.chat.assert_not_called()
        self.assertEqual(mgr.health_status()["connection_status"], "connected")

    def test_primary_timeout_falls_back_to_ollama(self):
        mgr, groq, ollama = self._manager_with_groq()
        groq.chat.side_effect = GenerationTimeoutError("timed out", http_status=504)
        ollama.chat.return_value = ChatResponse("r2", "ollama:qwen3.5:latest", "qwen3.5:latest", "Fallback OK", telemetry={})
        res = mgr.chat(_make_req())
        self.assertEqual(res.provider, "ollama:qwen3.5:latest")
        self.assertEqual(mgr.health_status()["connection_status"], "fallback_active")

    def test_primary_rate_limit_falls_back_to_ollama(self):
        mgr, groq, ollama = self._manager_with_groq()
        groq.chat.side_effect = RateLimitError("rate limited", http_status=429)
        ollama.chat.return_value = ChatResponse("r3", "ollama:qwen3.5:latest", "qwen3.5:latest", "Fallback OK", telemetry={})
        res = mgr.chat(_make_req())
        self.assertEqual(res.provider, "ollama:qwen3.5:latest")

    def test_primary_http_400_does_not_blindly_fallback(self):
        mgr, groq, ollama = self._manager_with_groq()
        groq.chat.side_effect = InvalidRequestError("bad request", detail="bad param", http_status=400)
        with self.assertRaises(InvalidRequestError):
            mgr.chat(_make_req())
        ollama.chat.assert_not_called()

    def test_primary_auth_401_does_not_blindly_fallback(self):
        mgr, groq, ollama = self._manager_with_groq()
        groq.chat.side_effect = AuthenticationError("invalid key", http_status=401)
        with self.assertRaises(AuthenticationError):
            mgr.chat(_make_req())
        ollama.chat.assert_not_called()

    def test_ollama_http_400_and_404_errors(self):
        prov = OllamaProvider()
        with self.assertRaises(InvalidRequestError):
            prov._raise_for_http_error(400, '{"error":"invalid option"}', "qwen3.5:latest")
        with self.assertRaises(ModelUnavailableError):
            prov._raise_for_http_error(404, '{"error":"model not found"}', "bad-model:latest")

    def test_both_providers_unavailable_and_recovery(self):
        mgr, groq, ollama = self._manager_with_groq()
        groq.health_check.return_value = {"provider": "groq", "status": "unavailable", "reachable": False, "model": "openai/gpt-oss-20b", "model_available": False}
        ollama.health_check.return_value = {"provider": "ollama", "status": "unavailable", "reachable": False, "model": "qwen3.5:latest", "model_available": False, "embed_model_available": False}
        self.assertEqual(mgr.health_status()["connection_status"], "unavailable")

        # Provider recovers
        groq.health_check.return_value = {"provider": "groq", "status": "ready", "reachable": True, "model": "openai/gpt-oss-20b", "model_available": True}
        groq.chat.return_value = ChatResponse("r4", "groq:openai/gpt-oss-20b", "openai/gpt-oss-20b", "Recovered", telemetry={})
        mgr.chat(_make_req())
        self.assertEqual(mgr.health_status()["connection_status"], "connected")


class TestCitationsAndFallbackQuality(unittest.TestCase):
    def setUp(self):
        self.adapter = AssistantProviderAdapter()

    def test_citation_deduplication_and_filtering(self):
        chunks = [
            {"document_id": "d1", "file_name": "ferritin_panel.pdf", "page_number": 1, "chunk_index": 0, "text": "Ferritin 12 ng/mL", "score": 0.85},
            {"document_id": "d2", "file_name": "ferritin_panel.pdf", "page_number": 1, "chunk_index": 0, "text": "Ferritin 12 ng/mL", "score": 0.82},
            {"document_id": "d3", "file_name": "ferritin_panel.pdf", "page_number": 2, "chunk_index": 1, "text": "Reference range 15-150", "score": 0.78},
            {"source_id": "who-1", "title": "WHO Anaemia Guide", "chunk_index": 0, "text": "Iron stores guidance", "score": 0.72},
            {"document_id": "d4", "file_name": "unrelated.pdf", "chunk_index": 0, "text": "Unrelated text", "score": 0.0},
            {"document_id": "d5", "file_name": "no_score.pdf", "text": "Missing score/page metadata"},
        ]
        citations = self.adapter._build_citations(chunks)
        names_locs = [(c["file_name"], c.get("page_number", c.get("chunk_index"))) for c in citations]
        self.assertEqual(
            names_locs,
            [
                ("ferritin_panel.pdf", 1),
                ("ferritin_panel.pdf", 2),
                ("WHO Anaemia Guide", 0),
                ("no_score.pdf", 0),
            ],
        )

    def test_fallback_greeting_when_providers_unavailable(self):
        with patch("app.services.assistant_adapter.ai_manager.chat", side_effect=ProviderUnavailableError("offline")):
            res = self.adapter.respond(
                "hi",
                "en",
                {"documents": [{"id": "1"}], "prescriptions": [{"id": "1"}]},
                rag_chunks=[{"document_id": "d1", "file_name": "ferritin_panel.pdf", "text": "x", "score": 0.9}],
                memories=[{"memory": "veg"}],
            )
        self.assertEqual(res["citations"], [])
        self.assertNotIn("documents", res["reply"].lower())
        self.assertIn("hello", res["reply"].lower())

    def test_fallback_medical_question_when_providers_unavailable(self):
        with patch("app.services.assistant_adapter.ai_manager.chat", side_effect=ProviderUnavailableError("offline")):
            res = self.adapter.respond(
                "What does my ferritin report say?",
                "en",
                {"documents": [{"id": "1"}], "prescriptions": [{"id": "1"}]},
                rag_chunks=[{"document_id": "d1", "file_name": "ferritin_panel.pdf", "text": "x", "score": 0.9}],
                memories=[],
            )
        self.assertTrue(res["fallback_used"])
        self.assertTrue(res.get("retry_recommended"))
        self.assertEqual(res["citations"], [])
        self.assertNotIn("Your record has", res["reply"])


class TestProjectInfoAndHelpSafety(unittest.TestCase):
    def test_project_info_query_classification(self):
        self.assertTrue(is_project_info_query("What features does SUB ROSA have?"))
        self.assertTrue(is_project_info_query("Does SUB ROSA use Supabase?"))
        self.assertTrue(is_project_info_query("What are the 5 provenance tags?"))
        self.assertFalse(is_project_info_query("What does my ferritin report say?"))
        self.assertFalse(is_project_info_query("hi"))

    def test_project_info_query_skips_patient_rag_and_records(self):
        from fastapi.testclient import TestClient
        from app.main import app
        from app.services.security import get_current_user

        app.dependency_overrides[get_current_user] = lambda: {
            "sub": "DEMO-PT-042",
            "role": "patient",
            "email": "demo.patient@subrosa.example",
        }
        try:
            with (
                patch("app.routers.api.rag_service.search_patient_knowledge") as mock_pat_rag,
                patch("app.routers.api.medical_knowledge_rag.search") as mock_med_rag,
                patch("app.routers.api._load_workspace_payload") as mock_ws,
                patch("app.routers.api.list_memories") as mock_mem,
                patch("app.services.assistant_adapter.ai_manager.chat") as mock_chat,
            ):
                mock_chat.return_value = ChatResponse(
                    request_id="req-proj-1",
                    provider="groq:openai/gpt-oss-20b",
                    model="openai/gpt-oss-20b",
                    content="SUB ROSA uses SQLite locally; Supabase is not configured.",
                    finish_reason="stop",
                    telemetry={"total_duration_ms": 10.0},
                )
                client = TestClient(app)
                resp = client.post("/api/assistant/query", json={"message": "Does SUB ROSA use Supabase?", "language": "en"})
                self.assertEqual(resp.status_code, 200)
                body = resp.json()
                self.assertEqual([c["file_name"] for c in body["citations"]], ["SUB ROSA About & Safety Centre"])
                mock_pat_rag.assert_not_called()
                mock_med_rag.assert_not_called()
                mock_ws.assert_not_called()
                mock_mem.assert_not_called()
        finally:
            app.dependency_overrides.clear()

    def test_system_features_endpoint_returns_verified_inventory(self):
        from fastapi.testclient import TestClient
        from app.main import app

        client = TestClient(app)
        resp = client.get("/api/system/features")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["project"]["team"], "Team SUB ROSA")
        self.assertEqual(data["project"]["institution"], "MVGR College of Engineering")
        self.assertEqual(len(data["features"]), 13)
        self.assertEqual(len(data["provenance_tags"]), 5)
        self.assertEqual(len(data["clinical_limitations"]), 7)


if __name__ == "__main__":
    unittest.main()
