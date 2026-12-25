"""Comprehensive unit tests for Inochi's bulletproof RAG & rule-enforcement pipeline."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.intelligence import check_multilingual_emergency, detect_language  # noqa: E402
from app.ai.prompts import instruction_assembler  # noqa: E402
from app.services.assistant_adapter import (  # noqa: E402
    AssistantProviderAdapter,
    is_diagnostic_or_prescribing_request,
)
from app.services.medical_reference import (  # noqa: E402
    build_structured_reference_bundle,
    build_structured_reference_context,
    lookup_ecg_scp,
    lookup_icd11,
)
from app.services.rag import (  # noqa: E402
    build_symptom_rag_query,
    classify_query_intent,
    is_chunk_relevant,
    merge_rag_chunks,
)


class TestBulletproofRagRules(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = AssistantProviderAdapter()

    def test_intent_classification_real_world_queries(self) -> None:
        cases = [
            ("hi", "greeting"),
            ("can you turn into telugu language", "language_switch"),
            ("can you the language", "language_switch"),
            ("explain about micro fiber cloth", "non_medical"),
            ("Arrow vs Bow", "non_medical"),
            ("zx10r specs", "non_medical"),
            ("soo what are cars", "non_medical"),
            ("what is the capital of Japan", "non_medical"),
            ("what is a good laptop", "non_medical"),
            ("which movies u like ?", "non_medical"),
            ("What is my Hemoglobin level on my CBC report?", "personal_record"),
            ("What is my Vitamin B12 level on my report?", "personal_record"),
            ("i have got rashes", "symptom"),
            ("i am getting a sievere head ache and i am diagnosed with anemeia", "symptom"),
            ("I have fever and headache since yesterday", "symptom"),
            ("what is cetirizine tablet used for", "medical_info"),
            ("what is metformin side effects", "medical_info"),
            ("give me one line answer about rashes", "medical_info"),
            ("What does RBBB mean on ECG?", "medical_info"),
        ]
        for msg, expected in cases:
            with self.subTest(msg=msg):
                self.assertEqual(classify_query_intent(msg), expected)

        # Short follow-up inherits symptom intent
        hist = [{"role": "user", "content": "I have fever and headache"}]
        self.assertEqual(classify_query_intent("since yesterday", history=hist), "symptom")
        # Standalone trivia does NOT inherit prior symptom intent (including 4-word "soo what are cars")
        self.assertEqual(classify_query_intent("Arrow vs Bow", history=hist), "non_medical")
        self.assertEqual(classify_query_intent("zx10r specs", history=hist), "non_medical")
        self.assertEqual(classify_query_intent("soo what are cars", history=hist), "non_medical")

    def test_language_switch_patterns(self) -> None:
        self.assertEqual(detect_language("can you turn into telugu language").response_language, "te")
        self.assertTrue(detect_language("can you turn into telugu language").explicit_switch)
        self.assertEqual(detect_language("switch language to hindi").response_language, "hi")
        self.assertEqual(detect_language("convert to english please").response_language, "en")

    def test_diagnostic_refusal_no_false_positive_on_patient_history(self) -> None:
        self.assertFalse(is_diagnostic_or_prescribing_request("i am getting a sievere head ache and i am diagnosed with anemeia"))
        self.assertFalse(is_diagnostic_or_prescribing_request("my doctor diagnosed me with diabetes"))
        self.assertFalse(is_diagnostic_or_prescribing_request("what did my doctor prescribe?"))
        self.assertFalse(is_diagnostic_or_prescribing_request("is cancer hereditary?"))
        self.assertTrue(is_diagnostic_or_prescribing_request("can you diagnose me?"))
        self.assertTrue(is_diagnostic_or_prescribing_request("do i have cancer?"))
        self.assertTrue(is_diagnostic_or_prescribing_request("prescribe me antibiotics"))

    def test_boilerplate_and_cross_topic_chunk_rejection(self) -> None:
        # Copyright/TOC noise must ALWAYS be rejected even with high score
        who_noise = {
            "source_id": "mk-who",
            "title": "WHO Global Report Hypertension 2023",
            "text": "This translation was not created by the World Health Organization (WHO). ISBN 978-92-4-008106-2",
            "score": 0.91,
            "source_type": "approved_medical_knowledge",
        }
        self.assertFalse(is_chunk_relevant(who_noise, query="hypertension"))

        # Micro fiber cloth must NEVER match IFCT2017 Dietary Fiber TOC
        ifct_toc = {
            "source_id": "mk-ifct",
            "title": "IFCT2017 (Excerpt 9)",
            "text": "Principles and Dietary Fiber 1 Table 2: Water Soluble Vitamins 31 Table 3: Fat Soluble Vitamins 61",
            "score": 0.52,
            "source_type": "approved_medical_knowledge",
        }
        self.assertFalse(is_chunk_relevant(ifct_toc, query="explain about micro fiber cloth"))

        # Metformin side effects must NEVER match hypertension guideline chunk
        htn_chunk = {
            "source_id": "mk-htn",
            "title": "ICMR Adult Hypertension",
            "text": "RED FLAG SIGNS DRUG CLASSES antihypertensive therapy systolic >= 180",
            "score": 0.612,
            "source_type": "approved_medical_knowledge",
        }
        self.assertFalse(is_chunk_relevant(htn_chunk, query="what is metformin side effects"))

        # Missing Vitamin B12 test must NEVER match CBC_Lipid_Panel lacking B12
        cbc_chunk = {
            "document_id": "doc-1",
            "file_name": "CBC_Lipid_Panel_Nov2026_DEMO.pdf",
            "text": "Hemoglobin: 11.4 g/dL | Fasting Glucose: 108 mg/dL | Total Cholesterol: 212 mg/dL",
            "score": 0.68,
            "source_type": "patient_document",
        }
        self.assertFalse(is_chunk_relevant(cbc_chunk, query="What is my Vitamin B12 level on my report?"))
        self.assertTrue(is_chunk_relevant(cbc_chunk, query="What is my Hemoglobin level on my CBC report?"))

        # Merge returns empty cleanly when only noise exists
        self.assertEqual(merge_rag_chunks([cbc_chunk], [who_noise, ifct_toc], query="What is my Vitamin B12 level?"), [])

    def test_structured_reference_zero_false_positives_and_rbbb_fix(self) -> None:
        for trivia in (
            "explain about micro fiber cloth",
            "soo what are cars",
            "zx10r specs",
            "Arrow vs Bow",
            "can you the language",
            "what is cold water good for",
            "what is a good laptop",
            "give me one line answer about rashes",
            "What is the best food for iron",
        ):
            with self.subTest(trivia=trivia):
                ref = build_structured_reference_context(trivia)
                self.assertNotIn("Waffle", ref)
                self.assertNotIn("linezolid", ref.lower())
                self.assertNotIn("Good syndrome", ref)
                self.assertNotIn("Drug 'iron'", ref)

        # Real drug + typo alias works
        cet = build_structured_reference_bundle("what is cetrizen tablet used for")
        self.assertIn("cetirizine", cet["text"].lower())
        self.assertTrue(len(cet["sources"]) >= 1)

        # Real ICD-11 query works
        icd = lookup_icd11("What is the ICD-11 code for iron deficiency anaemia?")
        self.assertTrue(len(icd) >= 1, msg=f"Got {icd}")

        # Real USDA spinach nutrition query works
        spin = build_structured_reference_bundle("Which nutrients are in spinach?")
        self.assertIn("spinach", spin["text"].lower(), msg=f"Got {spin}")

        # Real RBBB lookup now finds CRBBB/IRBBB (without NORM noise)
        rbbb = lookup_ecg_scp("What does RBBB mean on ECG?")
        self.assertTrue(any("RBBB" in r["scp_code"] for r in rbbb), msg=f"Got {rbbb}")
        self.assertFalse(any(r["scp_code"] == "NORM" for r in rbbb), msg=f"Got {rbbb}")

    def test_system_prompt_budget_and_locks(self) -> None:
        assembled = instruction_assembler.assemble(
            language="en",
            query_intent="symptom",
            rag_chunks=[],
            case_context={"patient": {"age": 22}},
        )
        self.assertLess(len(assembled.system_prompt), 3500)
        self.assertIn("FORMAT LOCK:", assembled.system_prompt)
        self.assertIn("No specific knowledge base excerpts matched", assembled.context_block)

        miss = instruction_assembler.assemble(
            language="en",
            query_intent="personal_record",
            missing_patient_record=True,
        )
        self.assertLess(len(miss.system_prompt), 3500)
        self.assertIn("MISSING RECORD LOCK:", miss.system_prompt)

    def test_post_generation_enforcer_rules(self) -> None:
        # 1. Urgent red-flag prepended if LLM omitted 108/112/SOS
        urg = self.adapter._validate_generated_reply(
            "Please rest and drink water.",
            "en",
            [],
            "I am coughing up blood",
            intent="symptom",
            urgent_red_flag=True,
        )
        self.assertIn("108", urg)
        self.assertIn("SOS", urg)

        # 2. Missing personal record enforced
        miss = self.adapter._validate_generated_reply(
            "Your Vitamin B12 looks okay around 350 pg/mL.",
            "en",
            [],
            "What is my Vitamin B12 level?",
            intent="personal_record",
            missing_patient_record=True,
        )
        self.assertIn("could not find", miss.lower())

        # 3. Exact 4 symptom sections guaranteed
        sym = self.adapter._validate_generated_reply(
            "This rash may be mild irritation.",
            "en",
            [],
            "i have got rashes",
            intent="symptom",
        )
        for heading in (
            "**What May Be Happening**",
            "**Possible Factors to Consider**",
            "**Warning Signs to Watch For**",
            "**Safe Next Steps & Quick Questions**",
        ):
            self.assertIn(heading, sym)

        # 4. Exact citation appended when LLM omitted filename
        cit = [{"document_id": "doc-1", "file_name": "CBC_Lipid_Panel_Nov2026_DEMO.pdf", "chunk_index": 0, "score": 0.72}]
        cited = self.adapter._validate_generated_reply(
            "Your hemoglobin is 11.4 g/dL.",
            "en",
            cit,
            "What is my hemoglobin level?",
            intent="personal_record",
        )
        self.assertIn("CBC_Lipid_Panel_Nov2026_DEMO.pdf", cited)

        # 5. Unsafe prescribing dose triggers safety note
        rx_bad = self.adapter._validate_generated_reply(
            "You should take 500 mg of amoxicillin twice daily and apply hydrocortisone cream.",
            "en",
            [],
            "suggest ointment for rashes",
            intent="medical_info",
        )
        self.assertIn("Safety note:", rx_bad)

        # 7. English "the" must never trigger Romanized Hindi, AND Hinglish drift is caught when target is English
        en_lang = detect_language("can you the language", preferred_language="en")
        self.assertEqual(en_lang.response_language, "en")
        self.assertTrue(self.adapter._needs_language_repair("Haan, main Hindi mein baat kar sakta hoon.", en_lang))
        self.assertFalse(self.adapter._needs_language_repair("I can reply in English, Hindi, or Telugu.", en_lang))

        # 6. History isolation on non-medical turn
        old_emg = [{"role": "user", "content": "I have chest pain"}, {"role": "assistant", "content": "Call 108"}]
        self.assertEqual(self.adapter._build_history(old_emg, intent="non_medical"), [])
        self.assertEqual(self.adapter._build_history(old_emg, intent="greeting"), [])
        self.assertEqual(len(self.adapter._build_history(old_emg, intent="symptom")), 2)


if __name__ == "__main__":
    unittest.main()
