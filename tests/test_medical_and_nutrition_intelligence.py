import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.lab_report_scanner.lab_intelligence import (  # noqa: E402
    analyze_lab_history,
    check_critical_value,
    convert_lab_unit,
    summarize_lab_panel,
)
from app.services.medicine_safety import analyze_medication_safety, normalize_medication_entry  # noqa: E402
from app.services.nutrition_service import (  # noqa: E402
    calculate_food_nutrition,
    calculate_recipe_nutrition,
    search_foods,
)


class MedicalAndNutritionIntelligenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        login = cls.client.post(
            "/api/auth/login",
            json={"email": "demo.patient@subrosa.example", "password": "demo123"},
        )
        assert login.status_code == 200, login.text
        cls.patient_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    def test_lab_unit_conversion_and_history_trend(self) -> None:
        conv = convert_lab_unit("Fasting Glucose", 6.0, "mmol/L")
        self.assertTrue(conv["converted"])
        self.assertEqual(conv["original_value"], 6.0)
        self.assertEqual(conv["original_unit"], "mmol/L")
        self.assertEqual(conv["canonical_unit"], "mg/dL")
        self.assertAlmostEqual(conv["canonical_value"], 108.11, places=1)

        history = analyze_lab_history(
            "Fasting Glucose",
            [
                {"numeric_value": 5.5, "original_unit": "mmol/L", "is_abnormal": False},
                {"numeric_value": 135.0, "original_unit": "mg/dL", "is_abnormal": True},
            ],
            convert_units=True,
        )
        self.assertEqual(history["trend_direction"], "rising")
        self.assertEqual(history["unit_conversions_applied"], 1)
        self.assertEqual(history["provenance"], "deterministic_rule")

        # Genuinely incompatible units still blocked
        bad_history = analyze_lab_history(
            "Fasting Glucose",
            [
                {"numeric_value": 100.0, "original_unit": "mg/dL"},
                {"numeric_value": 6.5, "original_unit": "%"},
            ],
        )
        self.assertEqual(bad_history["trend_direction"], "incompatible_units")

        # Critical value check works across SI units too
        self.assertEqual(check_critical_value("Hemoglobin", 65.0, "g/L"), "critical_low")

        panel = summarize_lab_panel(
            [
                {
                    "standardized_test_name": "Hemoglobin",
                    "original_value": "6.5",
                    "numeric_value": 6.5,
                    "original_unit": "g/dL",
                    "reference_low": 12.0,
                    "reference_high": 16.0,
                    "abnormality_status": "low",
                    "is_abnormal": True,
                }
            ],
            include_rag=False,
        )
        self.assertEqual(panel["abnormal_count"], 1)
        self.assertEqual(panel["critical_count"], 1)

    def test_medication_normalization_duplicates_interactions_and_allergies(self) -> None:
        norm = normalize_medication_entry("Tab. Dolo 650 mg")
        self.assertEqual(norm["active_ingredients"], ["acetaminophen"])
        self.assertEqual(norm["confidence"], "high")

        safety = analyze_medication_safety(
            medications=["Tab. Dolo 650 mg", "Tab. Combiflam", "Warfarin 5mg", "Tab. Augmentin 625mg"],
            allergies=["Penicillin"],
            include_rag=False,
        )
        self.assertEqual(safety["summary"]["duplicate_count"], 1)
        self.assertEqual(safety["duplicate_ingredients"][0]["active_ingredient"], "acetaminophen")
        self.assertGreaterEqual(safety["summary"]["interaction_count"], 1)
        self.assertEqual(safety["interactions"][0]["severity"], "major")
        self.assertEqual(safety["summary"]["allergy_warning_count"], 1)
        self.assertIn("Penicillin", safety["allergy_warnings"][0]["allergen"])

    def test_nutrition_search_portion_recipe_and_api_isolation(self) -> None:
        foods = search_foods("Dal Tadka")
        self.assertTrue(any(f["id"] == "dal-tadka" for f in foods))

        portion = calculate_food_nutrition("dal-tadka", 1, "katori")
        self.assertEqual(portion["grams_equivalent"], 150.0)
        self.assertTrue(portion["is_estimate"])
        self.assertAlmostEqual(portion["nutrients"]["calories_kcal"], 174.0, places=1)
        # Unverified micronutrients must remain None, never fabricated
        self.assertIsNone(portion["nutrients"]["iron_mg"])

        recipe = calculate_recipe_nutrition(
            ingredients=[
                {"food_id": "dal-tadka", "quantity": 1, "unit": "katori"},
                {"food_id": "steamed-white-rice", "quantity": 1, "unit": "katori"},
            ],
            servings=2,
        )
        self.assertAlmostEqual(recipe["total_nutrients"]["calories_kcal"], 369.0, places=1)
        self.assertAlmostEqual(recipe["per_serving_nutrients"]["calories_kcal"], 184.5, places=1)

        # Authenticated API flow: log food, read log, delete log
        res_foods = self.client.get("/api/nutrition/foods?query=roti", headers=self.patient_headers)
        self.assertEqual(res_foods.status_code, 200)
        self.assertTrue(any(f["id"] == "whole-wheat-roti" for f in res_foods.json()["foods"]))

        res_log = self.client.post(
            "/api/nutrition/log",
            headers=self.patient_headers,
            json={
                "patient_id": "PT-SR-0042",
                "food_id": "whole-wheat-roti",
                "quantity": 2,
                "unit": "piece",
                "meal_type": "dinner",
                "log_date": "2026-12-18",
            },
        )
        self.assertEqual(res_log.status_code, 200, res_log.text)
        entry_id = res_log.json()["id"]

        res_get = self.client.get(
            "/api/nutrition/log?patient_id=PT-SR-0042&log_date=2026-12-18",
            headers=self.patient_headers,
        )
        self.assertEqual(res_get.status_code, 200)
        self.assertGreaterEqual(res_get.json()["entry_count"], 1)

        res_del = self.client.delete(
            f"/api/nutrition/log/{entry_id}?patient_id=PT-SR-0042",
            headers=self.patient_headers,
        )
        self.assertEqual(res_del.status_code, 200)

        # Cross-patient access must be denied
        res_forbidden = self.client.get(
            "/api/nutrition/log?patient_id=PT-OTHER-9999",
            headers=self.patient_headers,
        )
        self.assertEqual(res_forbidden.status_code, 403)

        # Medication safety API endpoint
        res_med = self.client.post(
            "/api/clinical/medication-safety",
            headers=self.patient_headers,
            json={
                "patient_id": "PT-SR-0042",
                "medications": ["Tab. Dolo 650mg", "Tab. Crocin 500mg"],
                "include_patient_records": False,
                "include_rag": False,
            },
        )
        self.assertEqual(res_med.status_code, 200, res_med.text)
        self.assertEqual(res_med.json()["summary"]["duplicate_count"], 1)

        # Lab panel summary API endpoint
        res_lab = self.client.get(
            "/api/labs/panel-summary?patient_id=PT-SR-0042&include_rag=false",
            headers=self.patient_headers,
        )
        self.assertEqual(res_lab.status_code, 200, res_lab.text)
        self.assertEqual(res_lab.json()["provenance"], "deterministic_rule")


if __name__ == "__main__":
    unittest.main()
