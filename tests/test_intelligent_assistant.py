"""End-to-End, Security & Preview/Apply Tests for SUB ROSA Intelligent Health Assistant."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.sqlite_db import sqlite_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.assistant_actions import plan_action_from_message  # noqa: E402

PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
    b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
)


class IntelligentAssistantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        p_login = cls.client.post(
            "/api/auth/login",
            json={"email": "demo.patient@subrosa.example", "password": "demo123"},
        )
        assert p_login.status_code == 200, p_login.text
        cls.headers = {"Authorization": f"Bearer {p_login.json()['access_token']}"}
        cls.user = {"sub": "DEMO-PT-042", "role": "patient", "email": "demo.patient@subrosa.example"}

    def test_01_profile_age_preview_cancel_apply_preserves_dob(self) -> None:
        with sqlite_db.connect() as conn:
            before = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            orig_age, orig_dob = before["age"], before["date_of_birth"]

        # Cancel flow
        p_cancel = plan_action_from_message("My age is 25. Change it.", "PT-SR-0042", self.user)
        self.assertIsNotNone(p_cancel)
        self.assertEqual(p_cancel["status"], "pending")
        self.assertEqual(p_cancel["proposed"]["value"], 25)
        c_res = self.client.post(f"/api/assistant/actions/{p_cancel['id']}/cancel", headers=self.headers)
        self.assertEqual(c_res.status_code, 200)

        with sqlite_db.connect() as conn:
            row = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            self.assertEqual(row["age"], orig_age)
            self.assertEqual(row["date_of_birth"], orig_dob)

        # Apply flow (mocking LLM so test stays deterministic/fast)
        with patch("app.services.assistant_adapter.assistant_adapter.respond", return_value={"reply": "Preview ready.", "language": "en", "provenance": "ai_suggested", "citations": [], "provider": "mock", "fallback_used": False}):
            q_res = self.client.post(
                "/api/assistant/query",
                headers=self.headers,
                json={"message": "My age is 18. Change it.", "language": "en"},
            )
        self.assertEqual(q_res.status_code, 200, q_res.text)
        pa = q_res.json()["pending_action"]
        self.assertIsNotNone(pa)
        self.assertEqual(pa["proposed"]["value"], 18)

        # Before apply, DB must still be unchanged
        with sqlite_db.connect() as conn:
            self.assertEqual(conn.execute("SELECT age FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()["age"], orig_age)

        # Apply change
        a_res = self.client.post(f"/api/assistant/actions/{pa['id']}/apply", headers=self.headers)
        self.assertEqual(a_res.status_code, 200, a_res.text)
        self.assertEqual(a_res.json()["status"], "applied")

        with sqlite_db.connect() as conn:
            after = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            self.assertEqual(after["age"], 18)
            self.assertEqual(after["date_of_birth"], orig_dob)  # DOB preserved!

        # Restore original age so test leaves DB clean
        with sqlite_db.connect() as conn:
            conn.execute("UPDATE patient_profiles SET age=? WHERE patient_id='PT-SR-0042'", (orig_age,))

    def test_02_medicine_reminder_nl_preview_and_apply(self) -> None:
        pa = plan_action_from_message("I need to take Paracetamol at 12 o'clock. Make a reminder.", "PT-SR-0042", self.user)
        self.assertIsNotNone(pa)
        self.assertEqual(pa["action_type"], "create_medicine_reminder")
        self.assertEqual(pa["proposed"]["medicine_name"], "Paracetamol")
        self.assertEqual(pa["proposed"]["reminder_time"], "12:00")

        ap = self.client.post(f"/api/assistant/actions/{pa['id']}/apply", headers=self.headers)
        self.assertEqual(ap.status_code, 200, ap.text)

        rem_list = self.client.get("/api/smart/medicine-reminders", headers=self.headers)
        self.assertEqual(rem_list.status_code, 200)
        self.assertTrue(any(s["medicine_name"] == "Paracetamol" for s in rem_list.json()["schedules"]))

    def test_03_attachment_and_wound_disclosure(self) -> None:
        w_res = self.client.post(
            "/api/assistant/analyze-attachment",
            headers=self.headers,
            data={"record_type": "Wound Progress"},
            files={"file": ("wound.png", PNG_1X1, "image/png")},
        )
        self.assertEqual(w_res.status_code, 200, w_res.text)
        self.assertFalse(w_res.json()["image_ai_available"])
        self.assertIn("not configured", w_res.json()["summary"])
        pa = w_res.json().get("pending_action")
        self.assertIsNotNone(pa)
        self.assertEqual(pa["action_type"], "add_wound_entry")

        # Apply wound entry only after explicit approval
        ap = self.client.post(f"/api/assistant/actions/{pa['id']}/apply", headers=self.headers)
        self.assertEqual(ap.status_code, 200, ap.text)
        self.assertTrue(ap.json()["verified_persisted"])

    def test_04_summary_conversation_rename_and_isolation(self) -> None:
        s_res = self.client.get("/api/assistant/summary?period=weekly", headers=self.headers)
        self.assertEqual(s_res.status_code, 200, s_res.text)
        self.assertIn("disclaimer", s_res.json())

        c_new = self.client.post("/api/conversations", headers=self.headers, json={"title": "Initial Chat"})
        self.assertEqual(c_new.status_code, 200)
        cid = c_new.json()["conversation"]["id"]
        ren = self.client.patch(f"/api/conversations/{cid}", headers=self.headers, json={"title": "Lab Review Chat"})
        self.assertEqual(ren.status_code, 200)
        self.assertEqual(ren.json()["title"], "Lab Review Chat")

        # Cross-patient isolation
        iso = self.client.get("/api/assistant/actions/pending?patient_id=PT-OTHER-999", headers=self.headers)
        self.assertEqual(iso.status_code, 403)

    def test_05_conversational_yes_approval_and_decline(self) -> None:
        with sqlite_db.connect() as conn:
            before = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            orig_age, orig_dob = before["age"], before["date_of_birth"]

        # Propose age = 19 then reply "No" -> must cancel cleanly
        q1 = self.client.post(
            "/api/assistant/query",
            headers=self.headers,
            json={"message": "My age is 19. Update it.", "language": "en"},
        )
        self.assertEqual(q1.status_code, 200, q1.text)
        cid = q1.json()["conversation_id"]
        self.assertIsNotNone(q1.json()["pending_action"])
        q_no = self.client.post(
            "/api/assistant/query",
            headers=self.headers,
            json={"message": "No", "language": "en", "conversation_id": cid},
        )
        self.assertEqual(q_no.status_code, 200, q_no.text)
        self.assertEqual(q_no.json()["pending_action"]["status"], "cancelled")

        # Propose age = 18 then confirm conversationally with "Yes"
        q2 = self.client.post(
            "/api/assistant/query",
            headers=self.headers,
            json={"message": "My age is 18. Update it.", "language": "en", "conversation_id": cid},
        )
        self.assertEqual(q2.status_code, 200, q2.text)
        pa = q2.json()["pending_action"]
        self.assertEqual(pa["proposed"]["value"], 18)

        q_yes = self.client.post(
            "/api/assistant/query",
            headers=self.headers,
            json={"message": "Yes", "language": "en", "conversation_id": cid},
        )
        self.assertEqual(q_yes.status_code, 200, q_yes.text)
        self.assertEqual(q_yes.json()["pending_action"]["status"], "applied")
        self.assertIn("updated successfully", q_yes.json()["reply"].lower())

        with sqlite_db.connect() as conn:
            after = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            self.assertEqual(after["age"], 18)
            self.assertEqual(after["date_of_birth"], orig_dob)
            conn.execute("UPDATE patient_profiles SET age=? WHERE patient_id='PT-SR-0042'", (orig_age,))

    def test_06_telugu_mixed_reminder_and_action_expiry(self) -> None:
        # Telugu-English mixed voice/chat request: "మధ్యాహ్నం 12 గంటలకు Paracetamol reminder పెట్టు."
        te_res = self.client.post(
            "/api/assistant/query",
            headers=self.headers,
            json={"message": "మధ్యాహ్నం 12 గంటలకు Paracetamol reminder పెట్టు.", "language": "te"},
        )
        self.assertEqual(te_res.status_code, 200, te_res.text)
        pa = te_res.json()["pending_action"]
        self.assertIsNotNone(pa)
        self.assertEqual(pa["action_type"], "create_medicine_reminder")
        self.assertEqual(pa["proposed"]["medicine_name"], "Paracetamol")
        self.assertEqual(pa["proposed"]["reminder_time"], "12:00")

        # Simulate expired pending action -> apply must be rejected cleanly
        with sqlite_db.connect() as conn:
            conn.execute(
                "UPDATE assistant_pending_actions SET expires_at='2020-01-01T00:00:00Z' WHERE id=?",
                (pa["id"],),
            )
        exp_res = self.client.post(f"/api/assistant/actions/{pa['id']}/apply", headers=self.headers)
        self.assertEqual(exp_res.status_code, 400)

    def test_07_multiturn_age_stale_yes_and_double_apply_guard(self) -> None:
        with sqlite_db.connect() as conn:
            orig = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
        target_age = 21 if orig["age"] == 18 else 18

        # Turn 1: patient asks to change age without value -> clarifying prompt
        c_res = self.client.post("/api/conversations", headers=self.headers, params={"title": "Age Scope Test"})
        self.assertEqual(c_res.status_code, 200)
        cid = c_res.json()["conversation"]["id"]

        t1 = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Change my age", "language": "en", "conversation_id": cid})
        self.assertEqual(t1.status_code, 200, t1.text)
        self.assertIsNone(t1.json()["pending_action"])

        # Turn 2: bare number resolves against prior turn
        t2 = self.client.post("/api/assistant/query", headers=self.headers, json={"message": str(target_age), "language": "en", "conversation_id": cid})
        self.assertEqual(t2.status_code, 200, t2.text)
        pa = t2.json()["pending_action"]
        self.assertIsNotNone(pa)
        self.assertEqual(pa["proposed"]["value"], target_age)

        # Turn 3: unrelated medical question shifts the immediate last assistant turn away from preview
        with patch("app.services.assistant_adapter.assistant_adapter.respond", return_value={"reply": "Hemoglobin carries oxygen.", "language": "en", "provenance": "evidence_supported", "citations": [], "provider": "mock", "fallback_used": False}):
            t3 = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "What is Hemoglobin?", "language": "en", "conversation_id": cid})
        self.assertEqual(t3.status_code, 200, t3.text)

        # Turn 4: saying "Yes" now MUST NOT silently execute the stale pending action
        with patch("app.services.assistant_adapter.assistant_adapter.respond", return_value={"reply": "Could you clarify what you'd like to proceed with?", "language": "en", "provenance": "ai_suggested", "citations": [], "provider": "mock", "fallback_used": False}):
            t4 = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Yes", "language": "en", "conversation_id": cid})
        self.assertEqual(t4.status_code, 200, t4.text)
        with sqlite_db.connect() as conn:
            row = conn.execute("SELECT age FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            self.assertEqual(row["age"], orig["age"])

        # Explicit button Apply succeeds once and preserves DOB
        a1 = self.client.post(f"/api/assistant/actions/{pa['id']}/apply", headers=self.headers)
        self.assertEqual(a1.status_code, 200, a1.text)
        self.assertEqual(a1.json()["status"], "applied")
        # Double-apply attempt must fail cleanly
        a2 = self.client.post(f"/api/assistant/actions/{pa['id']}/apply", headers=self.headers)
        self.assertIn(a2.status_code, (400, 409))

        with sqlite_db.connect() as conn:
            after = conn.execute("SELECT age, date_of_birth FROM patient_profiles WHERE patient_id='PT-SR-0042'").fetchone()
            self.assertEqual(after["age"], target_age)
            self.assertEqual(after["date_of_birth"], orig["date_of_birth"])
            conn.execute("UPDATE patient_profiles SET age=? WHERE patient_id='PT-SR-0042'", (orig["age"],))

    def test_08_two_option_reminder_menu_medicine_and_appointment(self) -> None:
        r_menu = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Set a reminder", "language": "en"})
        self.assertEqual(r_menu.status_code, 200, r_menu.text)
        self.assertIsNone(r_menu.json()["pending_action"])
        self.assertEqual(r_menu.json().get("meta", {}).get("ui_widget"), "reminder_choices")
        cid = r_menu.json()["conversation_id"]

        # Branch A: Medicine Reminder
        r_med_c = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Medicine Reminder", "language": "en", "conversation_id": cid})
        self.assertEqual(r_med_c.status_code, 200, r_med_c.text)
        self.assertEqual(r_med_c.json().get("meta", {}).get("clarifying"), "medicine_reminder")

        r_med_p = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Paracetamol at 08:30 AM daily", "language": "en", "conversation_id": cid})
        self.assertEqual(r_med_p.status_code, 200, r_med_p.text)
        pa_med = r_med_p.json()["pending_action"]
        self.assertIsNotNone(pa_med)
        self.assertEqual(pa_med["action_type"], "create_medicine_reminder")

        r_med_ok = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Yes", "language": "en", "conversation_id": cid})
        self.assertEqual(r_med_ok.status_code, 200, r_med_ok.text)
        self.assertEqual(r_med_ok.json()["pending_action"]["status"], "applied")

        with sqlite_db.connect() as conn:
            sched = conn.execute("SELECT id FROM medicine_schedules WHERE patient_id='PT-SR-0042' AND medicine_name LIKE '%Paracetamol%' ORDER BY created_at DESC LIMIT 1").fetchone()
            self.assertIsNotNone(sched)
            dlog = conn.execute("SELECT id FROM medicine_dose_logs WHERE schedule_id=?", (sched["id"],)).fetchone()
            self.assertIsNotNone(dlog)

        # Branch B: Doctor Appointment
        r_apt_c = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Doctor Appointment", "language": "en", "conversation_id": cid})
        self.assertEqual(r_apt_c.status_code, 200, r_apt_c.text)
        self.assertEqual(r_apt_c.json().get("meta", {}).get("clarifying"), "doctor_appointment")

        r_apt_p = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Consultation with Dr. Rao at Apollo Clinic tomorrow at 10:30 AM", "language": "en", "conversation_id": cid})
        self.assertEqual(r_apt_p.status_code, 200, r_apt_p.text)
        pa_apt = r_apt_p.json()["pending_action"]
        self.assertIsNotNone(pa_apt)
        self.assertEqual(pa_apt["action_type"], "create_appointment")

        r_apt_a = self.client.post(f"/api/assistant/actions/{pa_apt['id']}/apply", headers=self.headers)
        self.assertEqual(r_apt_a.status_code, 200, r_apt_a.text)
        with sqlite_db.connect() as conn:
            apt = conn.execute("SELECT id FROM appointments WHERE patient_id='PT-SR-0042' AND doctor_name LIKE '%Rao%' ORDER BY updated_at DESC LIMIT 1").fetchone()
            self.assertIsNotNone(apt)
            notif = conn.execute("SELECT id FROM notifications WHERE patient_id='PT-SR-0042' AND category='Appointment' ORDER BY created_at DESC LIMIT 1").fetchone()
            self.assertIsNotNone(notif)

    def test_09_settings_dark_mode_wound_photos_and_navigation(self) -> None:
        # Settings preview -> Yes -> client_effect.patch.themeMode == "dark"
        s1 = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Change the website to dark mode", "language": "en"})
        self.assertEqual(s1.status_code, 200, s1.text)
        pa = s1.json()["pending_action"]
        self.assertIsNotNone(pa)
        self.assertEqual(pa["action_type"], "update_settings")
        cid = s1.json()["conversation_id"]

        s2 = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Yes, apply it.", "language": "en", "conversation_id": cid})
        self.assertEqual(s2.status_code, 200, s2.text)
        self.assertEqual(s2.json()["pending_action"]["status"], "applied")
        self.assertEqual(s2.json().get("meta", {}).get("client_effect", {}).get("patch", {}).get("themeMode"), "dark")

        # Wound photographs lookup
        w_res = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Show my previous wound photographs", "language": "en", "conversation_id": cid})
        self.assertEqual(w_res.status_code, 200, w_res.text)
        self.assertEqual(w_res.json().get("meta", {}).get("nav_route"), "documents")

        # Open Pulse Scan navigation
        p_res = self.client.post("/api/assistant/query", headers=self.headers, json={"message": "Open Pulse Scan", "language": "en", "conversation_id": cid})
        self.assertEqual(p_res.status_code, 200, p_res.text)
        self.assertEqual(p_res.json().get("meta", {}).get("nav_route"), "rppg-scanner")

    def test_10_conversation_history_crud_and_clear_all(self) -> None:
        c = self.client.post("/api/conversations", headers=self.headers, params={"title": "Initial Thread"})
        self.assertEqual(c.status_code, 200)
        cid = c.json()["conversation"]["id"]

        # Append messages directly and confirm chronological order + rename + delete all
        m1 = self.client.post(f"/api/conversations/{cid}/messages", headers=self.headers, params={"role": "user", "content": "First message", "language": "en"})
        m2 = self.client.post(f"/api/conversations/{cid}/messages", headers=self.headers, params={"role": "assistant", "content": "Second message", "language": "en"})
        self.assertEqual(m1.status_code, 200)
        self.assertEqual(m2.status_code, 200)

        ren = self.client.patch(f"/api/conversations/{cid}", headers=self.headers, json={"title": "Renamed History"})
        self.assertEqual(ren.status_code, 200)
        self.assertEqual(ren.json()["title"], "Renamed History")

        fetched = self.client.get(f"/api/conversations/{cid}", headers=self.headers)
        self.assertEqual(fetched.status_code, 200)
        msgs = fetched.json()["messages"]
        self.assertGreaterEqual(len(msgs), 2)
        self.assertEqual([m["content"] for m in msgs[-2:]], ["First message", "Second message"])

        clr = self.client.delete("/api/conversations", headers=self.headers)
        self.assertEqual(clr.status_code, 200)
        after_list = self.client.get("/api/conversations", headers=self.headers)
        self.assertEqual(after_list.status_code, 200)
        self.assertEqual(after_list.json().get("conversations"), [])


if __name__ == "__main__":
    unittest.main()
