"""Master Verification Suite for Job Predictor & Career Switch Engine."""

import json
import tempfile
import unittest
from pathlib import Path

from job_predictor.data_generator import TARGET_DOMAINS, load_or_generate_dataset
from job_predictor.predictor import get_model, predict_job_domain
from schema.question_schema import PredictDomainResponse
from tests.conftest import authenticate_test_client

REPO_ROOT = Path(__file__).resolve().parents[2]
ML_SERVICES_DIR = REPO_ROOT / "ml-services"


class TestJobPredictorE2E(unittest.TestCase):
    def test_tier1_dataset_contract(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            df = load_or_generate_dataset(
                csv_path=str(Path(tmpdir) / "job_domain_training_data.csv"),
                n_samples_per_domain=30,
                seed=42,
            )
        self.assertEqual(len(df), 30 * len(TARGET_DOMAINS))
        self.assertEqual(set(df["domain"].unique()), set(TARGET_DOMAINS))
        for col in ["resume_text", "skills_text", "mcq_score", "coding_score", "total_score", "num_skills"]:
            self.assertIn(col, df.columns)

    def test_tier2_model_artifacts_and_metrics(self):
        model, encoder = get_model()
        self.assertIsNotNone(model)
        self.assertIsNotNone(encoder)
        self.assertEqual(len(encoder.classes_), 5)

        metrics_file = ML_SERVICES_DIR / "job_predictor" / "model_artifacts" / "benchmark_metrics.json"
        self.assertTrue(metrics_file.exists())
        metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        best = metrics["best_model"]
        best_stats = metrics[best]
        self.assertGreaterEqual(best_stats["test_roc_auc_macro"], 0.85)
        self.assertGreaterEqual(best_stats["test_f1_macro"], 0.85)

        plots_dir = ML_SERVICES_DIR / "job_predictor" / "evaluation_plots"
        for plot_name in ["roc_curves.png", "precision_recall_curves.png", "confusion_matrix.png"]:
            p = plots_dir / plot_name
            self.assertTrue(p.exists())
            self.assertGreater(p.stat().st_size, 1000)

    def test_tier3_multi_domain_inference_and_switching(self):
        test_cases = [
            {"skills": ["React", "JavaScript", "HTML/CSS", "Next.js", "Redux", "Tailwind CSS"], "expected": "Frontend Web Development", "mcq": 85.0, "code": 80.0},
            {"skills": ["Machine Learning", "Deep Learning", "PyTorch", "NLP", "Pandas", "Computer Vision"], "expected": "Data Science & AI/ML", "mcq": 90.0, "code": 85.0},
            {"skills": ["Docker", "Kubernetes", "AWS", "Terraform", "CI/CD", "Linux"], "expected": "Cloud & DevOps", "mcq": 80.0, "code": 80.0},
            {"skills": ["FastAPI", "Django", "PostgreSQL", "Redis", "REST APIs", "Node.js"], "expected": "Backend Web Development", "mcq": 85.0, "code": 85.0},
            {"skills": ["Flutter", "React Native", "Android", "iOS", "Dart", "Swift"], "expected": "Mobile App Development", "mcq": 82.0, "code": 78.0},
        ]

        for tc in test_cases:
            res = predict_job_domain(skills=tc["skills"], mcq_score=tc["mcq"], coding_score=tc["code"])
            self.assertEqual(res["primary_domain"], tc["expected"])
            self.assertGreaterEqual(res["confidence"], 0.40)
            self.assertGreaterEqual(len(res["switch_domains"]), 1)
            for sw in res["switch_domains"]:
                self.assertNotEqual(sw["domain"], tc["expected"])
                self.assertIsInstance(sw["missing_skills"], list)
                self.assertIn(sw["feasibility"], ["High", "Moderate", "Low"])

    def test_tier4_fastapi_endpoint(self):
        client, _uid, csrf = authenticate_test_client("verify_job_pred@example.com")
        payload = {
            "skills": ["FastAPI", "Django", "PostgreSQL", "Redis", "REST APIs"],
            "mcq_score": 85.0,
            "coding_score": 90.0,
        }
        response = client.post("/api/predict-domain", json=payload, headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["primary_domain"], "Backend Web Development")
        self.assertGreaterEqual(data["confidence"], 0.40)
        self.assertEqual(data["overall_test_score"], 88.0)
        self.assertTrue(len(data["switch_domains"]) > 0)
        validated_resp = PredictDomainResponse(**data)
        self.assertEqual(validated_resp.primary_domain, "Backend Web Development")
