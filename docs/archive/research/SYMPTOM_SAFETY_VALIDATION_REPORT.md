# Symptom Safety Validation Report

**Date:** 2026-12-16

- **Deterministic-First Safety:** `check_multilingual_emergency` (EN/HI/TE/Romanized + negation) and `_check_combination_red_flags` (`fever + stiff neck/confusion`, `headache + sudden/vision/fainting`, `abdominal pain + pregnancy/fainting/blood`) execute *before* any routine question and immediately terminate routine interviewing (`completed: True`, `emergency_triggered: True`).
- **LLM Isolation:** The LLM cannot downgrade or override deterministic emergency flags.
- **Test Classification:** All automated tests in `test_clinical_intelligence.py` and `test_phase3_multilingual.py` are **rule-based software tests**; formal **clinician review** of all symptom trees and red-flag combinations is still required before clinical deployment.
