import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.globals import get_llm_cache

from app import config
from app.main import app


class StartupTests(unittest.TestCase):
    def start(self, enabled: bool, openai_key: str, anthropic_key: str) -> None:
        with (
            patch.multiple(
                config,
                USE_LLM_REVIEWS=enabled,
                OPENAI_API_KEY=openai_key,
                ANTHROPIC_API_KEY=anthropic_key,
            ),
            TestClient(app) as client,
        ):
            self.assertEqual(client.get("/health/").status_code, 200)

    def test_ai_needs_at_least_one_key(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "no provider key is set"):
            self.start(True, "", " \t")
        self.start(True, "test-openai", "")
        self.start(True, "", "test-anthropic")
        self.start(False, "", "")

    def test_same_input_is_answered_once(self) -> None:
        with TestClient(app):
            self.assertIsNotNone(get_llm_cache())
        self.assertIsNone(get_llm_cache())

    def test_startup_accepts_both_keys_and_keeps_rule_mode(self) -> None:
        with (
            patch.multiple(
                config,
                USE_LLM_REVIEWS=False,
                OPENAI_API_KEY="test-openai",
                ANTHROPIC_API_KEY="test-anthropic",
            ),
            TestClient(app) as client,
        ):
            self.assertEqual(client.get("/health/").status_code, 200)
            response = client.post(
                "/api/v1/reviews/design",
                json={
                    "diagram_text": "Client -> API Gateway -> API Service -> Database",
                    "review_depth": "deep",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].startswith("Rule-based"))
