import io
import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app  # noqa: E402


class TestClinicalIntelligenceModules(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        login = cls.client.post(
            "/api/auth/login",
            json={"email": "demo.patient@subrosa.example", "password": "demo123"},
        )
        assert login.status_code == 200, login.text
        cls.headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_fhir_r4_bundle_parser(self) -> None:
        synthea_like = {
            "resourceType": "Bundle",
            "type": "collection",
            "entry": [
                {"resource": {"resourceType": "Patient", "id": "syn-1", "name": [{"given": ["Aarav"], "family": "Sharma"}], "gender": "male", "birthDate": "1985-06-15"}},
                {"resource": {"resourceType": "Condition", "code": {"text": "Essential hypertension"}, "clinicalStatus": {"text": "active"}, "onsetDateTime": "2024-01-10"}},
                {"resource": {"resourceType": "Observation", "code": {"text": "Hemoglobin"}, "valueQuantity": {"value": 11.4, "unit": "g/dL"}, "referenceRange": [{"low": {"value": 13.0}, "high": {"value": 17.0}}], "effectiveDateTime": "2026-11-01"}},
                {"resource": {"resourceType": "MedicationRequest", "code": {}, "medicationCodeableConcept": {"text": "Metformin 500 MG"}, "dosageInstruction": [{"text": "1 tab once daily"}], "status": "active"}},
                {"resource": {"resourceType": "AllergyIntolerance", "code": {"text": "Penicillin"}, "criticality": "high", "clinicalStatus": {"text": "active"}}},
            ],
        }
        r = self.client.post("/api/clinical/fhir/parse", headers=self.headers, json=synthea_like)
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["patient"]["full_name"], "Aarav Sharma")
        self.assertEqual(d["conditions"][0]["name"], "Essential hypertension")
        self.assertEqual(d["observations"][0]["value"], 11.4)
        self.assertEqual(d["medications"][0]["medication"], "Metformin 500 MG")
        self.assertEqual(d["allergies"][0]["substance"], "Penicillin")

    def test_adaptive_symptom_interview_and_emergency_guard(self) -> None:
        # Emergency stops immediately
        emg = self.client.post("/api/clinical/symptoms/start", headers=self.headers, json={"message": "I have severe chest pain and cannot breathe", "language": "en"})
        self.assertEqual(emg.status_code, 200)
        self.assertTrue(emg.json()["emergency_triggered"])
        self.assertTrue(emg.json()["completed"])

        # Abdominal pain adaptive interview
        start = self.client.post("/api/clinical/symptoms/start", headers=self.headers, json={"message": "I have stomach pain for 2 days", "language": "en"})
        self.assertEqual(start.status_code, 200)
        sdata = start.json()
        self.assertFalse(sdata["emergency_triggered"])
        self.assertEqual(sdata["domain"], "abdominal_pain")
        self.assertEqual(sdata["next_question"]["key"], "location")

        ans = self.client.post("/api/clinical/symptoms/answer", headers=self.headers, json={"session_id": sdata["session_id"], "answer": "Upper right abdomen"})
        self.assertEqual(ans.status_code, 200)
        self.assertNotEqual(ans.json()["next_question"]["key"], "location")

    def test_risk_engine_idrs_and_abstention(self) -> None:
        from app.services.risk_engine import assess_cvd_risk, assess_hypertension_risk, assess_idrs

        # Pure engine functions must abstain when required inputs are missing
        self.assertTrue(assess_idrs(age=45, waist_cm=None, sex=None, physical_activity=None, family_history_diabetes=None)["abstained"])
        self.assertTrue(assess_hypertension_risk(systolic_bp=None, diastolic_bp=80, age=45)["abstained"])
        self.assertTrue(assess_cvd_risk(age=45, sex=None, systolic_bp=None, smoker=None, has_diabetes=None)["abstained"])

        # API auto-gathers PT-SR-0042 profile/vitals, while IDRS still abstains without waist_cm
        abstain = self.client.post("/api/clinical/risk/assess", headers=self.headers, json={"age": 45})
        self.assertEqual(abstain.status_code, 200)
        by_cond = {a["condition"]: a for a in abstain.json()["assessments"]}
        self.assertTrue(by_cond["Type 2 Diabetes (IDRS Screening)"]["abstained"])
        self.assertEqual(by_cond["Type 2 Diabetes (IDRS Screening)"]["status"], "insufficient_data")

        # Complete IDRS high-risk profile
        full = self.client.post(
            "/api/clinical/risk/assess",
            headers=self.headers,
            json={
                "age": 52,
                "sex": "male",
                "waist_cm": 102,
                "physical_activity": "sedentary",
                "family_history_diabetes": "one_parent",
                "systolic_bp": 146,
                "diastolic_bp": 92,
                "bmi": 27.5,
                "smoker": True,
                "has_diabetes": False,
            },
        )
        self.assertEqual(full.status_code, 200)
        assessments = {a["condition"]: a for a in full.json()["assessments"]}
        idrs = assessments["Type 2 Diabetes (IDRS Screening)"]
        self.assertFalse(idrs["abstained"])
        self.assertEqual(idrs["score"], 90)  # 30 (age>=50) + 20 (waist>=100) + 30 (sedentary) + 10 (one parent)
        self.assertEqual(idrs["risk_tier"], "High")
        self.assertGreaterEqual(len(full.json()["recommendations"]), 2)

    def test_medical_image_modality_gating(self) -> None:
        # Unsupported modality rejected
        buf = io.BytesIO()
        Image.new("RGB", (300, 300), "white").save(buf, format="PNG")
        bad = self.client.post("/api/clinical/images/inspect", headers=self.headers, files={"file": ("x.png", buf.getvalue(), "image/png")}, data={"modality": "mri_brain"})
        self.assertEqual(bad.status_code, 400)

        # Valid skin_photo accepted with honest not_configured model status
        ok = self.client.post("/api/clinical/images/inspect", headers=self.headers, files={"file": ("skin.png", buf.getvalue(), "image/png")}, data={"modality": "skin_photo"})
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["accepted"])
        self.assertEqual(ok.json()["model_status"], "not_configured")
        self.assertTrue(ok.json()["requires_clinician_review"])

        # Low-resolution image rejected
        small_buf = io.BytesIO()
        Image.new("RGB", (100, 100), "white").save(small_buf, format="PNG")
        small = self.client.post("/api/clinical/images/inspect", headers=self.headers, files={"file": ("small.png", small_buf.getvalue(), "image/png")}, data={"modality": "skin_photo"})
        self.assertEqual(small.status_code, 400)

    def test_fhir_malformed_version_and_dedup(self) -> None:
        bad_ver = self.client.post("/api/clinical/fhir/parse", headers=self.headers, json={"resourceType": "Bundle", "fhirVersion": "3.0.1", "entry": []})
        self.assertEqual(bad_ver.status_code, 400)

        dup_bundle = {
            "resourceType": "Bundle",
            "fhirVersion": "4.0.1",
            "entry": [
                {"resource": {"resourceType": "Condition", "id": "c1", "code": {"text": "Diabetes"}}},
                {"resource": {"resourceType": "Condition", "id": "c1", "code": {"text": "Diabetes"}}},
            ],
        }
        r = self.client.post("/api/clinical/fhir/parse", headers=self.headers, json=dup_bundle)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["conditions"]), 1)

    def test_symptom_combo_red_flag_and_session_authorization(self) -> None:
        # Fever + stiff neck combination red flag
        combo = self.client.post("/api/clinical/symptoms/start", headers=self.headers, json={"message": "I have high fever and stiff neck", "language": "en"})
        self.assertEqual(combo.status_code, 200)
        self.assertTrue(combo.json()["emergency_triggered"])

        # Unauthorized user cannot answer another patient's symptom session
        start = self.client.post("/api/clinical/symptoms/start", headers=self.headers, json={"message": "నొప్పిగా ఉంది", "language": "te"})
        sid = start.json()["session_id"]
        unauth = self.client.post("/api/clinical/symptoms/answer", json={"session_id": sid, "answer": "test"})
        self.assertEqual(unauth.status_code, 401)

    def test_risk_pediatric_gate_and_emergency_recommendations(self) -> None:
        from app.services.recommendations import generate_recommendations
        from app.services.risk_engine import assess_cvd_risk, assess_idrs

        idrs_10 = assess_idrs(age=30, waist_cm=85, sex="male", physical_activity="regular_exercise", family_history_diabetes="none")
        self.assertEqual(idrs_10["score"], 10)

        ped_cvd = assess_cvd_risk(age=15, sex="male", systolic_bp=110, smoker=False, has_diabetes=False)
        self.assertTrue(ped_cvd["abstained"])
        self.assertEqual(ped_cvd["status"], "not_applicable")

        emg_recs = generate_recommendations(emergency_triggered=True)
        self.assertEqual(len(emg_recs), 1)
        self.assertEqual(emg_recs[0]["urgency"], "urgent")

    def test_phase2_lab_intelligence_trends_and_critical(self) -> None:
        from app.services.lab_report_scanner.lab_intelligence import analyze_lab_history, check_critical_value

        self.assertEqual(check_critical_value("Hemoglobin", 6.2), "critical_low")
        self.assertIsNone(check_critical_value("Hemoglobin", 13.5))

        # Incompatible units must refuse numeric trend
        bad_units = analyze_lab_history("Fasting Glucose", [
            {"numeric_value": 110.0, "original_unit": "mg/dL"},
            {"numeric_value": 6.1, "original_unit": "mmol/L"},
        ])
        self.assertEqual(bad_units["trend_direction"], "incompatible_units")
        self.assertIsNone(bad_units["delta"])

        # Compatible units compute rising trend
        rising = analyze_lab_history("HbA1c", [
            {"numeric_value": 6.2, "original_unit": "%"},
            {"numeric_value": 7.4, "original_unit": "%"},
        ])
        self.assertEqual(rising["trend_direction"], "rising")
        self.assertEqual(rising["delta"], 1.2)

    def test_phase3_symptom_sqlite_persistence_and_resume(self) -> None:
        from app.services.symptom_interview import SymptomInterviewService

        s1 = self.client.post("/api/clinical/symptoms/start", headers=self.headers, json={"message": "I have fever for 3 days", "language": "en"})
        self.assertEqual(s1.status_code, 200)
        sid = s1.json()["session_id"]

        # Fresh service instance simulates server restart reading from SQLite
        fresh_svc = SymptomInterviewService()
        resumed = fresh_svc.get_session_state(sid)
        self.assertEqual(resumed["session_id"], sid)
        self.assertEqual(resumed["domain"], "fever")

        get_ep = self.client.get(f"/api/clinical/symptoms/session/{sid}", headers=self.headers)
        self.assertEqual(get_ep.status_code, 200)
        self.assertEqual(get_ep.json()["domain"], "fever")

    def test_phase4_risk_persistence_bp_crisis_and_implausible(self) -> None:
        from app.services.risk_engine import assess_hypertension_risk

        implausible = assess_hypertension_risk(systolic_bp=80, diastolic_bp=90, age=40)
        self.assertTrue(implausible["abstained"])
        self.assertEqual(implausible["status"], "invalid_input")

        crisis = assess_hypertension_risk(systolic_bp=185, diastolic_bp=122, age=55)
        self.assertTrue(crisis["urgent_escalation"])

        res = self.client.post("/api/clinical/risk/assess", headers=self.headers, json={"waist_cm": 94})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["assessment_ids"]), 3)

        hist = self.client.get("/api/clinical/risk/history", headers=self.headers)
        self.assertEqual(hist.status_code, 200)
        self.assertGreaterEqual(len(hist.json()["history"]), 3)

    def test_phase5_image_registry_corrupted_and_history(self) -> None:
        reg = self.client.get("/api/clinical/images/registry", headers=self.headers)
        self.assertEqual(reg.status_code, 200)
        self.assertEqual(reg.json()["models"]["skin_photo"]["deployment_status"], "not_configured")

        corrupt = self.client.post(
            "/api/clinical/images/inspect",
            headers=self.headers,
            files={"file": ("bad.png", b"not-a-valid-png", "image/png")},
            data={"modality": "skin_photo"},
        )
        self.assertEqual(corrupt.status_code, 400)

        hist = self.client.get("/api/clinical/images/history", headers=self.headers)
        self.assertEqual(hist.status_code, 200)
        self.assertGreaterEqual(len(hist.json()["assessments"]), 1)

    def test_phase6_personalized_recommendations_and_cross_patient_isolation(self) -> None:
        # Generate & persist recommendations for demo patient
        gen = self.client.post("/api/clinical/recommendations/generate", headers=self.headers)
        self.assertEqual(gen.status_code, 200)
        recs = gen.json()["recommendations"]
        self.assertGreaterEqual(len(recs), 1)
        rec_id = recs[0]["recommendation_id"]

        # List & update status
        listed = self.client.get("/api/clinical/recommendations", headers=self.headers)
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(any(r["recommendation_id"] == rec_id for r in listed.json()["recommendations"]))

        upd = self.client.patch(f"/api/clinical/recommendations/{rec_id}", headers=self.headers, json={"status": "completed"})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["status"], "completed")

        # Patient cannot self-mark clinician_reviewed
        forbid = self.client.patch(f"/api/clinical/recommendations/{rec_id}", headers=self.headers, json={"review_status": "clinician_reviewed"})
        self.assertEqual(forbid.status_code, 403)

        # Register a second patient and verify 403 isolation across all clinical modules
        reg = self.client.post("/api/auth/register", json={
            "full_name": "E2E Isolation Patient",
            "email": "e2e_iso_batch4@example.com",
            "password": "StrongPassword123!",
            "role": "patient",
            "consent_acknowledged": True,
        })
        self.assertEqual(reg.status_code, 200)
        iso_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        for ep in (
            "/api/clinical/risk/history?patient_id=PT-SR-0042",
            "/api/clinical/images/history?patient_id=PT-SR-0042",
            "/api/clinical/recommendations?patient_id=PT-SR-0042",
        ):
            r = self.client.get(ep, headers=iso_hdr)
            self.assertEqual(r.status_code, 403, f"Expected 403 on {ep}, got {r.status_code}")


if __name__ == "__main__":
    unittest.main()
