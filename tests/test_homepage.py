import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app


class HomepageTests(unittest.TestCase):
    def test_homepage_header_is_architecture_sentinel(self) -> None:
        with (
            patch.multiple(
                config,
                USE_LLM_REVIEWS=False,
                OPENAI_API_KEY="test-openai",
                ANTHROPIC_API_KEY="test-anthropic",
            ),
            TestClient(app) as client,
        ):
            response = client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("<h1>Architecture Sentinel</h1>", response.text)
