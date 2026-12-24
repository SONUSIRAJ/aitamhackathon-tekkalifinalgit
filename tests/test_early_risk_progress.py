import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


class EarlyRiskProgressTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        login = cls.client.post(
            "/api/auth/login",
            json={"email": "demo.patient@subrosa.example", "password": "demo123"},
        )
        assert login.status_code == 200, login.text
        cls.headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_risk_progress_summary_and_date_filters(self) -> None:
        res = self.client.get("/api/clinical/risk-progress?patient_id=PT-SR-0042&range=1Y", headers=self.headers)
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()

        self.assertEqual(data["patient_overview"]["patient_id"], "PT-SR-0042")
        self.assertIn("completeness_pct", data["patient_overview"])
        self.assertIn("overall_risk", data["summary_cards"])
        self.assertIsInstance(data["checkup_planner"], list)
        self.assertTrue(any("guideline_source" in c for c in data["checkup_planner"]))
        self.assertIn("blood_glucose", data["metrics"])
        self.assertIn("blood_pressure", data["metrics"])
        self.assertIn("medical_history", data["medical_summary"])
        self.assertIn("clinical_disclaimer", data)

        # Custom narrow historical range with no data must return empty points & insufficient_data (never fabricated)
        empty_res = self.client.get(
            "/api/clinical/risk-progress?patient_id=PT-SR-0042&range=CUSTOM&start_date=1999-01-01&end_date=1999-01-31",
            headers=self.headers,
        )
        self.assertEqual(empty_res.status_code, 200)
        empty_data = empty_res.json()
        self.assertEqual(empty_data["metrics"]["blood_glucose"]["points"], [])
        self.assertEqual(empty_data["metrics"]["blood_glucose"]["trend"]["status"], "insufficient_data")

    def test_followup_plan_create_toggle_and_isolation(self) -> None:
        create = self.client.post(
            "/api/clinical/follow-ups",
            headers=self.headers,
            json={
                "patient_id": "PT-SR-0042",
                "text": "HbA1c (Glycated Hemoglobin) — Schedule test",
                "due_date": "2027-01-15",
                "item_type": "Checkup Plan",
            },
        )
        self.assertEqual(create.status_code, 200, create.text)
        fu_id = create.json()["followUp"]["id"]
        self.assertEqual(create.json()["followUp"]["provenance"], "patient_provided")

        toggle = self.client.patch(
            f"/api/clinical/follow-ups/{fu_id}",
            headers=self.headers,
            json={"patient_id": "PT-SR-0042", "completed": True},
        )
        self.assertEqual(toggle.status_code, 200, toggle.text)
        self.assertEqual(toggle.json()["followUp"]["completed"], 1)

        # Cross-patient access must be denied
        forbidden = self.client.get("/api/clinical/risk-progress?patient_id=PT-OTHER-9999", headers=self.headers)
        self.assertEqual(forbidden.status_code, 403)

        forbidden_post = self.client.post(
            "/api/clinical/follow-ups",
            headers=self.headers,
            json={"patient_id": "PT-OTHER-9999", "text": "Unauthorized", "due_date": ""},
        )
        self.assertEqual(forbidden_post.status_code, 403)


if __name__ == "__main__":
    unittest.main()
