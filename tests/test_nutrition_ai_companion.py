import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


class NutritionAiCompanionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        login = cls.client.post(
            "/api/auth/login",
            json={"email": "demo.patient@subrosa.example", "password": "demo123"},
        )
        assert login.status_code == 200, login.text
        cls.headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_end_to_end_nutrition_ai_workflow_and_isolation(self) -> None:
        # 1. Dashboard & report insights
        dash = self.client.get("/api/nutrition/dashboard?patient_id=PT-SR-0042", headers=self.headers)
        self.assertEqual(dash.status_code, 200, dash.text)
        d_json = dash.json()
        self.assertIn("report_insights", d_json)
        self.assertIn("recommendations", d_json)
        self.assertIn("meal_plan", d_json)
        self.assertIn("food_diary", d_json)

        # 2. Switch Veg / Non-Veg and verify recommendations exclude meat/fish in Veg mode
        pref_veg = self.client.put(
            "/api/nutrition/food-preferences",
            headers=self.headers,
            json={"patient_id": "PT-SR-0042", "diet_type": "veg", "region_pref": "indian"},
        )
        self.assertEqual(pref_veg.status_code, 200)
        self.assertEqual(pref_veg.json()["diet_type"], "veg")

        recs_veg = self.client.get("/api/nutrition/recommendations?patient_id=PT-SR-0042&diet_type=veg", headers=self.headers)
        self.assertEqual(recs_veg.status_code, 200)
        veg_ids = {r["food_id"] for r in recs_veg.json()["eat_recommendations"]}
        self.assertNotIn("grilled-chicken-breast", veg_ids)
        self.assertNotIn("grilled-fish", veg_ids)

        recs_nv = self.client.get("/api/nutrition/recommendations?patient_id=PT-SR-0042&diet_type=non_veg", headers=self.headers)
        self.assertEqual(recs_nv.status_code, 200)
        nv_ids = {r["food_id"] for r in recs_nv.json()["eat_recommendations"]}
        self.assertTrue("grilled-chicken-breast" in nv_ids or "grilled-fish" in nv_ids or "boiled-egg" in nv_ids)

        # 3. Meal plan generation & regeneration (daily + weekly)
        plan1 = self.client.post(
            "/api/nutrition/meal-plan/regenerate",
            headers=self.headers,
            json={"patient_id": "PT-SR-0042", "diet_type": "veg", "plan_type": "daily", "variation_seed": 0},
        )
        self.assertEqual(plan1.status_code, 200)
        self.assertEqual(len(plan1.json()["meals"]), 5)

        plan_wk = self.client.post(
            "/api/nutrition/meal-plan/regenerate",
            headers=self.headers,
            json={"patient_id": "PT-SR-0042", "diet_type": "veg", "plan_type": "weekly", "variation_seed": 1},
        )
        self.assertEqual(plan_wk.status_code, 200)
        self.assertEqual(len(plan_wk.json()["meals"]), 35)

        # 4. Food photo recognition: reject invalid MIME, handle valid image honestly
        bad_img = self.client.post(
            "/api/nutrition/food-recognition",
            headers=self.headers,
            data={"patient_id": "PT-SR-0042"},
            files={"file": ("bad.txt", io.BytesIO(b"not an image"), "text/plain")},
        )
        self.assertEqual(bad_img.status_code, 400)

        good_img = self.client.post(
            "/api/nutrition/food-recognition",
            headers=self.headers,
            data={"patient_id": "PT-SR-0042"},
            files={"file": ("meal.jpg", io.BytesIO(b"\xff\xd8\xff\xe0demojpeg"), "image/jpeg")},
        )
        self.assertEqual(good_img.status_code, 200, good_img.text)
        self.assertIn(good_img.json()["status"], ("pending_confirmation", "unavailable"))

        # 5. Food diary CRUD + 7-day history
        add_entry = self.client.post(
            "/api/nutrition/food-diary/manual",
            headers=self.headers,
            json={
                "patient_id": "PT-SR-0042",
                "food_id": "steamed-idli",
                "quantity": 2,
                "unit": "piece",
                "meal_type": "breakfast",
            },
        )
        self.assertEqual(add_entry.status_code, 200, add_entry.text)
        entry_id = add_entry.json()["id"]

        upd_entry = self.client.put(
            f"/api/nutrition/food-diary/{entry_id}",
            headers=self.headers,
            json={"patient_id": "PT-SR-0042", "quantity": 3, "unit": "piece", "meal_type": "breakfast", "notes": "with sambar"},
        )
        self.assertEqual(upd_entry.status_code, 200)
        self.assertEqual(upd_entry.json()["quantity"], 3)

        hist = self.client.get("/api/nutrition/food-diary/history?patient_id=PT-SR-0042&days=7", headers=self.headers)
        self.assertEqual(hist.status_code, 200)
        self.assertGreaterEqual(len(hist.json()["days"]), 1)

        # 6. Ask Nutrition AI (uses report insights + confirmed diary + preferences)
        chat = self.client.post(
            "/api/nutrition/chat",
            headers=self.headers,
            json={"patient_id": "PT-SR-0042", "message": "What should I eat for dinner?"},
        )
        self.assertEqual(chat.status_code, 200, chat.text)
        self.assertTrue(len(chat.json()["answer"]) > 10)
        self.assertGreaterEqual(chat.json()["used_diary_entries_today"], 1)

        # Cleanup diary entry
        del_entry = self.client.delete(f"/api/nutrition/food-diary/{entry_id}?patient_id=PT-SR-0042", headers=self.headers)
        self.assertEqual(del_entry.status_code, 200)

        # 7. Cross-patient authorization isolation (403)
        for url in [
            "/api/nutrition/dashboard?patient_id=PT-OTHER-9999",
            "/api/nutrition/food-diary?patient_id=PT-OTHER-9999",
            "/api/nutrition/food-preferences?patient_id=PT-OTHER-9999",
        ]:
            res = self.client.get(url, headers=self.headers)
            self.assertEqual(res.status_code, 403, f"Expected 403 for {url}")


if __name__ == "__main__":
    unittest.main()
