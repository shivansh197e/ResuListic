"""Master 4-Tier Verification Suite for Salary Predictor (3.0 LPA to 30.0 LPA / Unemployed)."""

import json
import unittest
from pathlib import Path

from salary_predictor.data_generator import generate_salary_dataset
from salary_predictor.predictor import predict_salary
from schema.question_schema import PredictSalaryResponse
from tests.conftest import authenticate_test_client

REPO_ROOT = Path(__file__).resolve().parents[2]
ML_SERVICES_DIR = REPO_ROOT / "ml-services"


class TestSalaryPredictorE2E(unittest.TestCase):
    def test_tier1_dataset_contract(self):
        df = generate_salary_dataset(n_samples=50, seed=42)
        self.assertEqual(len(df), 50)
        self.assertGreaterEqual(df["salary_lpa"].min(), 4.0)
        self.assertLessEqual(df["salary_lpa"].max(), 35.0)
        for col in ["domain", "experience_tier", "num_skills", "high_impact_skills", "mcq_score", "coding_score", "total_score", "salary_lpa"]:
            self.assertIn(col, df.columns)

    def test_tier2_model_artifacts_and_metrics(self):
        metrics_file = ML_SERVICES_DIR / "salary_predictor" / "model_artifacts" / "salary_metrics.json"
        self.assertTrue(metrics_file.exists())
        metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        best = metrics.get("best_model", "")
        self.assertIn(best, metrics)
        best_stats = metrics[best]
        self.assertGreaterEqual(best_stats["test_r2"], 0.90)
        self.assertLessEqual(best_stats["test_mae_lpa"], 1.5)

        plot_file = ML_SERVICES_DIR / "salary_predictor" / "evaluation_plots" / "predicted_vs_actual_salary.png"
        self.assertTrue(plot_file.exists())

    def test_tier3_multi_tier_inference(self):
        entry_res = predict_salary(
            skills=["HTML", "CSS"], domain="Frontend Web Development",
            mcq_score=40.0, coding_score=35.0, experience_tier="fresher",
        )
        self.assertGreaterEqual(entry_res["predicted_lpa"], 3.0)
        self.assertLessEqual(entry_res["predicted_lpa"], 8.5)
        self.assertIn("Entry-Level", entry_res["compensation_tier"])

        mid_res = predict_salary(
            skills=["React", "JavaScript", "Node.js", "MongoDB", "REST APIs"], domain="Backend Web Development",
            mcq_score=75.0, coding_score=75.0, experience_tier="early_career",
        )
        self.assertGreaterEqual(mid_res["predicted_lpa"], 10.0)
        self.assertLessEqual(mid_res["predicted_lpa"], 22.0)

        top_res = predict_salary(
            skills=["System Design", "Microservices", "Kubernetes", "Docker", "AWS", "PyTorch", "Python", "Kafka"],
            domain="Data Science & AI/ML", mcq_score=95.0, coding_score=95.0, experience_tier="mid_level",
        )
        self.assertGreaterEqual(top_res["predicted_lpa"], 20.0)
        self.assertIn("Top-Tier Product", top_res["compensation_tier"])
        self.assertTrue(len(top_res["factors"]) > 0)

    def test_tier4_fastapi_endpoint(self):
        client, _uid, csrf = authenticate_test_client("verify_sal_pred@example.com")
        payload = {
            "skills": ["React", "JavaScript", "System Design", "Docker", "Node.js"],
            "domain": "Backend Web Development",
            "mcq_score": 88.0,
            "coding_score": 90.0,
        }
        response = client.post("/api/predict-salary", json=payload, headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertGreaterEqual(data["predicted_lpa"], 14.0)
        self.assertIn("salary_range", data)
        self.assertIn("compensation_tier", data)
        self.assertIn("factors", data)

        validated = PredictSalaryResponse(**data)
        self.assertEqual(validated.domain, "Backend Web Development")
