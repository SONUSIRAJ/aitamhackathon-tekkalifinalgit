"""
FHIR R4 Bundle Parser & Importer (Module A & B).
Compatible with Synthea FHIR R4 exports and ABDM FHIR R4 profiles.
Never invents missing fields and preserves source provenance.
"""

from __future__ import annotations

from typing import Any, Dict, List


def _code_text(coding_obj: Any) -> str:
    if not isinstance(coding_obj, dict):
        return ""
    if coding_obj.get("text"):
        return str(coding_obj["text"]).strip()
    codings = coding_obj.get("coding") or []
    if codings and isinstance(codings[0], dict):
        return str(codings[0].get("display") or codings[0].get("code") or "").strip()
    return ""


def parse_fhir_bundle(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Extract normalized patient, conditions, observations, medications, and allergies from a FHIR R4 Bundle."""
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise ValueError("Input must be a valid FHIR R4 Bundle (resourceType='Bundle').")
    fhir_ver = str(bundle.get("fhirVersion") or "")
    if fhir_ver and not fhir_ver.startswith("4."):
        raise ValueError(f"Unsupported FHIR version '{fhir_ver}'. Only FHIR R4 (4.x) is supported.")

    entries = bundle.get("entry")
    if entries is not None and not isinstance(entries, list):
        raise ValueError("Invalid FHIR Bundle: 'entry' must be a list.")

    patient_info: Dict[str, Any] = {}
    conditions: List[Dict[str, Any]] = []
    observations: List[Dict[str, Any]] = []
    medications: List[Dict[str, Any]] = []
    allergies: List[Dict[str, Any]] = []
    seen_ids: set[tuple[str, str]] = set()

    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        res = entry.get("resource") or {}
        if not isinstance(res, dict):
            continue
        rtype = res.get("resourceType")
        rid = str(res.get("id") or "")
        if rtype and rid:
            key = (str(rtype), rid)
            if key in seen_ids:
                continue
            seen_ids.add(key)

        if rtype == "Patient":
            names = res.get("name") or []
            full_name = ""
            if names and isinstance(names[0], dict):
                given = " ".join(names[0].get("given") or [])
                family = names[0].get("family") or ""
                full_name = f"{given} {family}".strip()
            patient_info = {
                "fhir_id": res.get("id", ""),
                "full_name": full_name,
                "gender": res.get("gender", ""),
                "birth_date": res.get("birthDate", ""),
                "provenance": "fhir_imported",
            }

        elif rtype == "Condition":
            conditions.append(
                {
                    "name": _code_text(res.get("code")),
                    "clinical_status": _code_text(res.get("clinicalStatus")),
                    "onset_date": str(res.get("onsetDateTime") or res.get("recordedDate") or "")[:10],
                    "provenance": "fhir_imported",
                }
            )

        elif rtype == "Observation":
            vq = res.get("valueQuantity") or {}
            ref_ranges = res.get("referenceRange") or []
            ref_low = ref_ranges[0].get("low", {}).get("value") if ref_ranges else None
            ref_high = ref_ranges[0].get("high", {}).get("value") if ref_ranges else None
            observations.append(
                {
                    "test_name": _code_text(res.get("code")),
                    "value": vq.get("value", res.get("valueString")),
                    "unit": vq.get("unit", ""),
                    "reference_low": ref_low,
                    "reference_high": ref_high,
                    "effective_date": str(res.get("effectiveDateTime") or "")[:10],
                    "provenance": "fhir_imported",
                }
            )

        elif rtype in ("MedicationStatement", "MedicationRequest"):
            med_name = _code_text(res.get("medicationCodeableConcept"))
            dosage = ""
            dosages = res.get("dosageInstruction") or res.get("dosage") or []
            if dosages and isinstance(dosages[0], dict):
                dosage = str(dosages[0].get("text") or "").strip()
            medications.append(
                {
                    "medication": med_name,
                    "dosage": dosage,
                    "status": res.get("status", ""),
                    "provenance": "fhir_imported",
                }
            )

        elif rtype == "AllergyIntolerance":
            allergies.append(
                {
                    "substance": _code_text(res.get("code")),
                    "criticality": res.get("criticality", ""),
                    "clinical_status": _code_text(res.get("clinicalStatus")),
                    "provenance": "fhir_imported",
                }
            )

    return {
        "patient": patient_info,
        "conditions": [c for c in conditions if c["name"]],
        "observations": [o for o in observations if o["test_name"]],
        "medications": [m for m in medications if m["medication"]],
        "allergies": [a for a in allergies if a["substance"]],
    }
