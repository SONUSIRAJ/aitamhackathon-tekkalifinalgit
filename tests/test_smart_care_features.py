"""Phase 7 Acceptance & Security Tests for Smart Care (Glucose, Appointments, Medicine Reminders, SOS, QR Access)."""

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
from app.db.sqlite_db import sqlite_db  # noqa: E402


class SmartCareAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        # Login as demo patient and demo clinician
        p_login = cls.client.post(
            "/api/auth/login",
            json={"email": "demo.patient@subrosa.example", "password": "demo123"},
        )
        assert p_login.status_code == 200, p_login.text
        cls.patient_headers = {"Authorization": f"Bearer {p_login.json()['access_token']}"}

        c_login = cls.client.post(
            "/api/auth/login",
            json={"email": "dr.rao@subrosa.example", "password": "demo123"},
        )
        assert c_login.status_code == 200, c_login.text
        cls.clinician_headers = {"Authorization": f"Bearer {c_login.json()['access_token']}"}

    def test_01_glucose_readings_crud(self) -> None:
        res = self.client.post(
            "/api/smart/glucose",
            headers=self.patient_headers,
            json={"value": 106, "unit": "mg/dL", "context": "fasting", "notes": "Morning test"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        readings = res.json()["readings"]
        self.assertTrue(any(r["context"] == "fasting" and r["display_value"] == 106 for r in readings))

        # mmol/L conversion
        res2 = self.client.post(
            "/api/smart/glucose",
            headers=self.patient_headers,
            json={"value": 7.2, "unit": "mmol/L", "context": "after_lunch"},
        )
        self.assertEqual(res2.status_code, 200)

    def test_02_appointments_create_reschedule_cancel(self) -> None:
        create_res = self.client.post(
            "/api/smart/appointments",
            headers=self.patient_headers,
            json={
                "title": "Follow-up Check",
                "doctor_name": "Dr. Kavita Rao",
                "specialization": "Internal Medicine",
                "location": "SUB ROSA Clinic",
                "visit_mode": "In-Person",
                "scheduled_at": "2026-12-28T10:30",
                "reminder_minutes": 120,
            },
        )
        self.assertEqual(create_res.status_code, 200, create_res.text)
        apts = create_res.json()["appointments"]
        apt = next(a for a in apts if a["title"] == "Follow-up Check")

        upd_res = self.client.put(
            f"/api/smart/appointments/{apt['id']}",
            headers=self.patient_headers,
            json={
                "title": "Follow-up Check",
                "doctor_name": "Dr. Kavita Rao",
                "scheduled_at": "2026-12-29T11:00",
                "status": "Rescheduled",
                "reminder_minutes": 1440,
            },
        )
        self.assertEqual(upd_res.status_code, 200)
        updated = next(a for a in upd_res.json()["appointments"] if a["id"] == apt["id"])
        self.assertEqual(updated["status"], "Rescheduled")

    def test_03_medicine_reminders_take_and_snooze(self) -> None:
        sched_res = self.client.post(
            "/api/smart/medicine-reminders/schedules",
            headers=self.patient_headers,
            json={
                "medicine_name": "Example Tablet A",
                "strength": "500 mg",
                "prescribed_dose": "1",
                "dosage_unit": "tablet",
                "reminder_times": ["08:00", "20:00"],
                "hide_name_on_lockscreen": True,
                "timezone": "Asia/Kolkata",
            },
        )
        self.assertEqual(sched_res.status_code, 200, sched_res.text)
        doses = sched_res.json()["doses"]
        self.assertTrue(len(doses) >= 1)
        dose_id = doses[0]["id"]

        # Snooze 15, 30, 60
        for mins in (15, 30, 60):
            sn_res = self.client.post(
                f"/api/smart/medicine-reminders/doses/{dose_id}/snooze",
                headers=self.patient_headers,
                json={"minutes": mins},
            )
            self.assertEqual(sn_res.status_code, 200, sn_res.text)
            d = next(x for x in sn_res.json()["doses"] if x["id"] == dose_id)
            self.assertEqual(d["status"], "Snoozed")

        # Invalid snooze rejected
        bad_sn = self.client.post(
            f"/api/smart/medicine-reminders/doses/{dose_id}/snooze",
            headers=self.patient_headers,
            json={"minutes": 45},
        )
        self.assertEqual(bad_sn.status_code, 400)

        # Confirm Taken
        take_res = self.client.post(
            f"/api/smart/medicine-reminders/doses/{dose_id}/take",
            headers=self.patient_headers,
        )
        self.assertEqual(take_res.status_code, 200)
        taken = next(x for x in take_res.json()["doses"] if x["id"] == dose_id)
        self.assertEqual(taken["status"], "Taken")
        self.assertTrue(bool(taken["taken_at"]))

    def test_04_emergency_verify_and_sos(self) -> None:
        ec_res = self.client.post(
            "/api/profile/emergency-contacts",
            headers=self.patient_headers,
            json={
                "contact_name": "SOS Test Contact",
                "relationship": "Spouse",
                "primary_phone": "+919000000043",
                "priority_order": 1,
                "can_receive_alerts": True,
            },
        )
        self.assertEqual(ec_res.status_code, 200, ec_res.text)
        ec_id = ec_res.json()["emergency_contacts"][0]["id"]
        ver_res = self.client.post(
            f"/api/smart/emergency-contacts/{ec_id}/verify",
            headers=self.patient_headers,
        )
        self.assertEqual(ver_res.status_code, 200, ver_res.text)

        sos_res = self.client.post(
            "/api/smart/sos/trigger",
            headers=self.patient_headers,
            json={"location_status": "permission_denied", "note": "Test SOS"},
        )
        self.assertEqual(sos_res.status_code, 200, sos_res.text)
        data = sos_res.json()
        self.assertIsNone(data["summary"]["latitude"])
        self.assertTrue(len(data["delivery_results"]) >= 1)
        self.assertEqual(data["delivery_results"][0]["status"], "provider_not_configured")

    def test_05_qr_security_basic_clinician_revoke_and_isolation(self) -> None:
        # 1. Basic emergency QR exposes ONLY allowed fields
        basic_res = self.client.post(
            "/api/smart/qr/tokens",
            headers=self.patient_headers,
            json={
                "mode": "emergency_basic",
                "allowed_fields": ["name", "blood_group"],
                "expires_hours": 12,
                "max_uses": 3,
            },
        )
        self.assertEqual(basic_res.status_code, 200, basic_res.text)
        basic_token = basic_res.json()["token"]
        self.assertIn("<svg", basic_res.json()["qr_svg"])

        resolve_basic = self.client.get(f"/api/smart/qr/resolve?token={basic_token}")
        self.assertEqual(resolve_basic.status_code, 200, resolve_basic.text)
        bdata = resolve_basic.json()
        self.assertEqual(bdata["mode"], "emergency_basic")
        self.assertIn("name", bdata)
        self.assertNotIn("medications", bdata)
        self.assertNotIn("documents", bdata)

        # 2. Clinician Full Access QR requires clinician authentication
        clin_res = self.client.post(
            "/api/smart/qr/tokens",
            headers=self.patient_headers,
            json={"mode": "clinician_full", "expires_hours": 12, "max_uses": 3},
        )
        self.assertEqual(clin_res.status_code, 200)
        clin_token = clin_res.json()["token"]
        clin_token_id = clin_res.json()["token_id"]

        # Anonymous rejected (401)
        self.assertEqual(self.client.get(f"/api/smart/qr/resolve?token={clin_token}").status_code, 401)
        # Patient role rejected (403)
        self.assertEqual(
            self.client.get(f"/api/smart/qr/resolve?token={clin_token}", headers=self.patient_headers).status_code,
            403,
        )
        # Clinician allowed (200)
        ok_clin = self.client.get(f"/api/smart/qr/resolve?token={clin_token}", headers=self.clinician_headers)
        self.assertEqual(ok_clin.status_code, 200, ok_clin.text)
        self.assertEqual(ok_clin.json()["mode"], "clinician_full")

        # 3. Revoked token rejected (410)
        rev = self.client.post(f"/api/smart/qr/tokens/{clin_token_id}/revoke", headers=self.patient_headers)
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(
            self.client.get(f"/api/smart/qr/resolve?token={clin_token}", headers=self.clinician_headers).status_code,
            410,
        )

        # 4. Access logs recorded
        logs_res = self.client.get("/api/smart/qr/tokens", headers=self.patient_headers)
        self.assertEqual(logs_res.status_code, 200)
        self.assertTrue(len(logs_res.json()["access_logs"]) >= 3)

        # 5. Cross-patient isolation: accessing another patient_id returns 403
        iso = self.client.get("/api/smart/glucose?patient_id=PT-OTHER-999", headers=self.patient_headers)
        self.assertEqual(iso.status_code, 403)

    def test_06_profile_photo_and_three_demo_qr_modes(self) -> None:
        # Profile photo upload (minimal 1x1 PNG)
        png_bytes = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
            b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        up = self.client.post(
            "/api/smart/profile/photo",
            headers=self.patient_headers,
            files={"file": ("avatar.png", png_bytes, "image/png")},
        )
        self.assertEqual(up.status_code, 200, up.text)
        photo_url = up.json()["photo_url"]
        self.assertEqual(self.client.get(photo_url).status_code, 200)

        # All 3 fictional demo QR modes
        for mode in ("emergency_qr", "doctor_qr", "history_qr"):
            qr_res = self.client.post(
                "/api/smart/qr/demo",
                headers=self.patient_headers,
                json={"mode": mode, "expires_minutes": 15},
            )
            self.assertEqual(qr_res.status_code, 200, qr_res.text)
            self.assertIn("<svg", qr_res.json()["qr_svg"])
            tok = qr_res.json()["token"]
            res = self.client.get(f"/api/smart/qr/resolve?token={tok}")
            self.assertEqual(res.status_code, 200, res.text)
            self.assertEqual(res.json()["mode"], mode)
            self.assertIn("FICTIONAL DEMO DATA", res.json()["demo_notice"])


if __name__ == "__main__":
    unittest.main()
