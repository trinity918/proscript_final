import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx


class PrescriptionPregnancyTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test"}):
            from services.image_processor import ImageProcessor

            with patch.object(ImageProcessor, "_ensure_temp_dir"):
                from main import app, ocr_service

        self.app = app
        self.ocr_service = ocr_service

    def payload(self):
        return {
            "patient_name": "Synthetic fixture",
            "age": 25,
            "sex": "female",
            "allergy": "",
            "condition": "Acne",
            "drugs": "isotretinoin",
            "dosage": "40",
            "frequency": "2",
        }

    async def test_v2_passes_pregnancy_status_to_safety_engine(self):
        transport = httpx.ASGITransport(app=self.app)
        with (
            patch("services.embeddings.find_similar_cases", return_value=[]),
            patch("services.recommendations._llm_summarize", side_effect=RuntimeError("offline test")),
        ):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                for category in (0, 1):
                    with self.subTest(pregnancy_category=category):
                        response = await client.post(
                            "/check-prescription-v2",
                            json={**self.payload(), "pregnancy_category": category},
                        )
                        self.assertEqual(response.status_code, 200)
                        safety = response.json()["safety"]
                        self.assertEqual(len(safety["rule_findings"]), 7)
                        finding = next(
                            item for item in safety["rule_findings"]
                            if item["check_name"] == "pregnancy_check"
                        )
                        self.assertIs(finding["flag"], category == 1)
                        if category == 1:
                            self.assertEqual(finding["severity"], "critical")
                            self.assertIn(safety["risk_level"], {"high", "critical"})

    async def test_full_analysis_carries_ocr_pregnancy_status_into_safety_check(self):
        payload = {**self.payload(), "pregnancy_category": 1}
        extracted = {k: {"value": v, "confidence": "high"} for k, v in payload.items()}
        responses = [
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
            for content in ("Synthetic prescription", json.dumps(extracted))
        ]
        transport = httpx.ASGITransport(app=self.app)
        with (
            patch.object(self.ocr_service.client.chat.completions, "create", side_effect=responses),
            patch("services.embeddings.find_similar_cases", return_value=[]),
            patch("services.recommendations._llm_summarize", side_effect=RuntimeError("offline test")),
        ):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                response = await client.post(
                    "/full-analysis", files={"file": ("fixture.png", b"synthetic bytes", "image/png")},
                )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ocr"]["json_output"], payload)
        finding = next(
            item for item in body["safety"]["rule_findings"]
            if item["check_name"] == "pregnancy_check"
        )
        self.assertTrue(finding["flag"])
        self.assertEqual(finding["severity"], "critical")
