import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app


class StartupTests(unittest.TestCase):
    def test_startup_rejects_missing_or_blank_keys(self) -> None:
        cases = (
            ("", "test-anthropic", ("OPENAI_API_KEY",)),
            ("test-openai", " \t", ("ANTHROPIC_API_KEY",)),
            ("", "", ("OPENAI_API_KEY", "ANTHROPIC_API_KEY")),
        )
        for enabled in (False, True):
            for openai_key, anthropic_key, missing in cases:
                with (
                    self.subTest(llm_enabled=enabled, missing=missing),
                    patch.multiple(
                        config,
                        USE_LLM_REIVEWS=enabled,
                        OPENAI_API_KEY=openai_key,
                        ANTHROPIC_API_KEY=anthropic_key,
                    ),
                    self.assertRaisesRegex(
                        RuntimeError,
                        f"missing required provider keys: {', '.join(missing)}\\.",
                    ),
                ):
                    with TestClient(app):
                        self.fail("Startup should have failed")

    def test_startup_accepts_both_keys_and_keeps_rule_mode(self) -> None:
        with (
            patch.multiple(
                config,
                USE_LLM_REIVEWS=False,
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
                    "use_llm_validator": True,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].startswith("Rule-based"))
