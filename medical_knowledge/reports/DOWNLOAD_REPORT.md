# Inochi — Medical Dataset Download Report
_Generated: 2026-12-25 09:06 UTC_

## Summary
- **Total unique resources in registry:** 25 (deduplicated across 12 categories)
- **Downloaded (including open demos / partial metadata):** 18
- **Awaiting authorization (full restricted or agreement-gated):** 8
- **Portal-only / unavailable via automated HTTP:** 1
- **Total raw download size:** 205.60 MB
- **Total extracted size:** 636.44 MB
- **Free disk on `C:`:** before `23.75 GB` → after `23.57 GB`
- **Storage root:** `C:\Users\Pranav\Desktop\backfrontmerge\backend_perfect\sonu\medical_knowledge`

## Clarification: CLCI
- **CLCI** = Common Lab Codes for India (CLCI) — curated subset of LOINC maintained by NRCeS (C-DAC / MoHFW, India) for ABDM/FHIR lab interoperability. Requires NRCeS portal registration/license acceptance.

## Resource Status Table
| Dataset | Categories | Downloaded | Extracted | Validated | Integrated | Raw Size | Status |
|---|---|---|---|---|---|---|---|
| CDC NHANES (CBC, Ferritin, Folate, Vitamin B12, HbA1c, Glucose, Diabetes, Kidney, Liver, Thyroid, BP, Lipids, Demographics) | diabetes, kidney, liver, thyroid, anaemia, cardiovascular | Yes | Yes | Yes | Yes | 13.19 MB | `downloaded` |
| Diabetes 130-US Hospitals (1999-2008) | diabetes | Yes | Yes | Yes | Yes | 3.02 MB | `downloaded` |
| ICMR-INDIAB | diabetes | No | No | No | No | 0.00 MB | `awaiting_authorization` |
| UCI Heart Disease | cardiovascular | Yes | Yes | Yes | Yes | 0.12 MB | `downloaded` |
| PTB-XL ECG Dataset (Metadata & Diagnostic Statements) | cardiovascular | Yes | Yes | Yes | Yes | 14.20 MB | `partial_metadata_downloaded` |
| MIMIC-IV-ECG Diagnostic Electrocardiogram Matched Subset | cardiovascular | Yes | Yes | Yes | Yes | 0.13 MB | `partial_metadata_downloaded` |
| UCI Chronic Kidney Disease | kidney | Yes | Yes | Yes | Yes | 0.02 MB | `downloaded` |
| Indian Liver Patient Dataset (ILPD) | liver | Yes | Yes | Yes | Yes | 0.02 MB | `downloaded` |
| UCI Thyroid Disease | thyroid | Yes | Yes | Yes | Yes | 0.60 MB | `downloaded` |
| MIMIC-IV Clinical Database (Full — Restricted) + Open Demo v2.2 | clinical_records, kidney, liver | Yes | Yes | Yes | Yes | 3.65 MB | `demo_downloaded_full_awaiting_authorization` |
| eICU Collaborative Research Database (Full — Restricted) + Open Demo v2.0.1 | clinical_records | Yes | Yes | Yes | Yes | 5.94 MB | `demo_downloaded_full_awaiting_authorization` |
| MMPD (Multi-Domain Mobile Video Physiology Dataset) | pulse_studio | No | Yes | Yes | Yes | 0.10 MB | `agreement_downloaded_awaiting_authorization` |
| VIPL-HR / VIPL-HR-V2 | pulse_studio | No | No | No | No | 0.00 MB | `awaiting_authorization` |
| DrugCentral (Official UNM Mirror — Structures & Drug-Target Interactions) | medicines | Yes | Yes | Yes | Yes | 1.78 MB | `downloaded` |
| SIDER 4.1 (Side Effect Resource) | medicines | Yes | Yes | Yes | Yes | 4.63 MB | `downloaded` |
| FDA FAERS (Adverse Event Reporting System — Latest Quarter) | medicines | Yes | Yes | Yes | Yes | 60.29 MB | `downloaded` |
| National List of Essential Medicines (NLEM) 2022, India | medicines | No | No | No | No | 0.00 MB | `unavailable_portal_only` |
| Indian Food Composition Tables (IFCT 2017) | nutrition | Yes | Yes | Yes | Yes | 11.83 MB | `downloaded` |
| USDA FoodData Central (SR Legacy & Foundation Foods CSV) | nutrition | Yes | Yes | Yes | Yes | 9.06 MB | `downloaded` |
| WHO Clinical & Public Health Guidelines (Anaemia/Hb, Hypertension, Diabetes, CVD HEARTS, Iodine/Thyroid) | guidelines, anaemia, cardiovascular, diabetes, thyroid | Yes | Yes | Yes | Yes | 13.60 MB | `downloaded` |
| ICMR Guidelines & Standard Treatment Workflows (STWs) | guidelines, diabetes, cardiovascular, anaemia | Yes | Yes | Yes | Yes | 59.39 MB | `downloaded` |
| WHO ICD-11 MMS (Simple Tabulation) | terminology | Yes | Yes | Yes | Yes | 4.01 MB | `downloaded` |
| LOINC (Logical Observation Identifiers Names and Codes) | terminology | No | No | No | No | 0.00 MB | `awaiting_authorization` |
| CLCI (Common Lab Codes for India — NRCeS/C-DAC LOINC Subset) | terminology | No | No | No | No | 0.00 MB | `awaiting_authorization` |
| SNOMED CT (International Edition & India Extension) | terminology | No | No | No | No | 0.00 MB | `awaiting_authorization` |

## Processed Knowledge Stores
- **Structured SQLite Reference DB:** `medical_knowledge/processed/medical_reference.db` (20.60 MB)
  - `dataset_provenance`: 25 rows
  - `lab_reference_stats`: 57 rows
  - `drug_safety_sider`: 140,677 rows
  - `drug_indications_sider`: 0 rows
  - `faers_top_signals`: 1,917 rows
  - `nutrition_foods_usda`: 8,204 rows
  - `icd11_codes`: 37,052 rows
  - `ecg_scp_codes`: 71 rows
- **Curated Qdrant Semantic Documents:** `medical_knowledge/processed/qdrant_knowledge_docs.jsonl` (147 documents indexed into `aditya_medical_knowledge`)

## File-Level Warnings / Errors
- `mimic_iv_ecg/SHA256SUMS.txt`: `skipped_too_large` — File size 167.9 MB exceeds cap 10 MB
