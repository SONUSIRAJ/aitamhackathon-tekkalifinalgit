"""Tests for Medical Records Hub: Wound Progress Tracking, Folders, Metadata Patch, Medicine Analysis & Isolation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
    b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
)


class MedicalRecordsHubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        cls.headers = {"X-Demo-Role": "patient"}

    def test_01_wound_tracking_multiple_wounds_and_report(self) -> None:
        # Create wound 1 with initial photo
        w1 = self.client.post(
            "/api/records/wounds",
            headers=self.headers,
            data={"title": "Left Forearm Scrape", "body_location": "Left forearm", "start_date": "2026-12-10", "cause": "Minor fall"},
            files={"file": ("day1.png", PNG_1X1, "image/png")},
        )
        self.assertEqual(w1.status_code, 200, w1.text)
        wound1 = next(w for w in w1.json()["wounds"] if w["title"] == "Left Forearm Scrape")
        self.assertEqual(len(wound1["entries"]), 1)
        day1_url = wound1["entries"][0]["photo_url"]

        # Add Day 2 entry (must preserve Day 1 photo)
        e2 = self.client.post(
            f"/api/records/wounds/{wound1['id']}/entries",
            headers=self.headers,
            data={"notes": "Day 2 clean dressing", "pain_rating": "2", "reported_changes": "Less tenderness"},
            files={"file": ("day2.png", PNG_1X1, "image/png")},
        )
        self.assertEqual(e2.status_code, 200, e2.text)
        updated_w1 = next(w for w in e2.json()["wounds"] if w["id"] == wound1["id"])
        self.assertEqual(len(updated_w1["entries"]), 2)
        self.assertEqual(updated_w1["entries"][0]["photo_url"], day1_url)
        self.assertNotEqual(updated_w1["entries"][1]["photo_url"], day1_url)
        self.assertEqual(self.client.get(day1_url).status_code, 200)

        # Create separate wound 2 (isolation)
        w2 = self.client.post(
            "/api/records/wounds",
            headers=self.headers,
            data={"title": "Right Knee Cut", "body_location": "Right knee", "start_date": "2026-12-11"},
        )
        self.assertEqual(w2.status_code, 200)
        wound2 = next(w for w in w2.json()["wounds"] if w["title"] == "Right Knee Cut")
        self.assertEqual(len(wound2["entries"]), 0)

        # Download report
        rep = self.client.get(f"/api/records/wounds/{wound1['id']}/report", headers=self.headers)
        self.assertEqual(rep.status_code, 200)
        self.assertIn("NOT a medical diagnosis", rep.text)

    def test_02_folders_and_document_metadata_patch(self) -> None:
        f_res = self.client.post("/api/records/folders", headers=self.headers, json={"name": "Cardiology 2026"})
        self.assertEqual(f_res.status_code, 200, f_res.text)
        self.assertTrue(any(f["name"] == "Cardiology 2026" for f in f_res.json()["folders"]))

        # Patch existing seeded doc-1 category/summary
        p_res = self.client.patch(
            "/api/records/documents/doc-1",
            headers=self.headers,
            json={"category": "Lab Report"},
        )
        self.assertEqual(p_res.status_code, 200, p_res.text)

    def test_03_medicine_package_analysis_known_and_uncertain(self) -> None:
        res_ok = self.client.post(
            "/api/records/medicine-analyze",
            headers=self.headers,
            data={"query_name": "Ferrous Ascorbate EXP 10/2027"},
        )
        self.assertEqual(res_ok.status_code, 200, res_ok.text)
        d = res_ok.json()
        self.assertEqual(d["confidence"], "high")
        self.assertIsNotNone(d["medicine"])
        self.assertEqual(d["expiry_date"], "10/2027")

        res_unc = self.client.post(
            "/api/records/medicine-analyze",
            headers=self.headers,
            data={"query_name": "UnknownMysteryPill999"},
        )
        self.assertEqual(res_unc.status_code, 200)
        self.assertEqual(res_unc.json()["confidence"], "uncertain")
        self.assertIsNone(res_unc.json()["medicine"])

    def test_04_cross_patient_isolation(self) -> None:
        iso = self.client.get("/api/records/wounds?patient_id=PT-OTHER-999", headers=self.headers)
        self.assertEqual(iso.status_code, 403)


if __name__ == "__main__":
    unittest.main()
