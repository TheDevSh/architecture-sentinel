import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI

from app import config
from app.main import app
from app.services.answer_cache import AnswerCache, track_answers
from app.services.llm import _build_chat_model
from tests.test_image_upload import encode

DIAGRAM = "Client -> API Gateway -> Database"


class RepeatedReviewTests(unittest.TestCase):
    """Uses the real OpenAI client against a fake server, so the cache really runs."""

    def setUp(self) -> None:
        self.calls = 0
        self.fail = False
        _build_chat_model.cache_clear()
        self.addCleanup(_build_chat_model.cache_clear)
        self.enterContext(
            patch.multiple(
                config, USE_LLM_REVIEWS=True, OPENAI_API_KEY="test", ANTHROPIC_API_KEY=""
            )
        )
        server = self.enterContext(
            httpx.Client(transport=httpx.MockTransport(self.respond))
        )
        self.enterContext(
            patch(
                "app.services.llm.ChatOpenAI",
                side_effect=lambda **kwargs: ChatOpenAI(
                    **kwargs, http_client=server, base_url="http://test/v1", max_retries=0
                ),
            )
        )
        self.client = self.enterContext(TestClient(app))

    def respond(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        body = json.loads(request.content)
        if "response_format" not in body:
            content = DIAGRAM
        elif body["response_format"]["json_schema"]["name"].startswith("DiagramValid"):
            content = json.dumps(
                {"is_valid": True, "score": 90, "reasons": [], "summary": "ok"}
            )
        elif self.fail:
            return httpx.Response(500, json={"error": {"message": "down"}})
        else:
            content = json.dumps(
                {
                    "understanding": "An API",
                    "checks": [],
                    "findings": [],
                    "summary": f"Answer {self.calls}",
                }
            )
        message = {"role": "assistant", "content": content}
        return httpx.Response(
            200,
            json={
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            },
        )

    def review(self, kind: str = "full", **extra: object) -> dict:
        response = self.client.post(
            f"/api/v1/reviews/{kind}", json={"diagram_text": DIAGRAM, **extra}
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_repeat_is_reused_and_reported(self) -> None:
        first = self.review()
        self.assertEqual(self.calls, 6)
        self.assertEqual(first["overview"]["ai_answers"], 6)
        self.assertEqual(first["overview"]["reused_answers"], 0)
        self.assertIsNone(first["overview"]["reused_from"])

        again = self.review()
        self.assertEqual(self.calls, 6)
        self.assertEqual(again["overview"]["reused_answers"], 6)
        self.assertIsNotNone(again["overview"]["reused_from"])
        self.assertEqual(again["summary"], first["summary"])

        # One specialist of the same input was already answered too.
        self.assertEqual(self.review("security")["overview"]["reused_answers"], 2)
        self.assertEqual(self.calls, 6)

    def test_fresh_asks_again_and_replaces_the_old_answer(self) -> None:
        first = self.review()
        fresh = self.review(fresh=True)
        self.assertEqual(self.calls, 12)
        self.assertEqual(fresh["overview"]["reused_answers"], 0)
        self.assertNotEqual(fresh["summary"], first["summary"])
        self.assertEqual(self.review()["summary"], fresh["summary"])
        self.assertEqual(self.calls, 12)

    def test_changed_input_is_not_reused(self) -> None:
        self.review()
        for extra in ({"context": "Public"}, {"review_depth": "deep"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.review(**extra)["overview"]["reused_answers"], 0)

    def test_failed_calls_are_asked_again(self) -> None:
        self.fail = True
        self.assertIsNone(self.review()["overall_score"])
        self.fail = False
        retried = self.review()
        self.assertEqual(retried["overall_score"], 100)
        self.assertEqual(retried["overview"]["reused_answers"], 1)  # Only the check.

    def test_image_reading_reports_reuse(self) -> None:
        def read(**extra: object) -> dict:
            payload = {"diagram_image_base64": encode("PNG"), **extra}
            return self.client.post("/api/v1/reviews/read-image", json=payload).json()

        self.assertIsNone(read()["reused_from"])
        self.assertIsNotNone(read()["reused_from"])
        self.assertIsNone(read(fresh=True)["reused_from"])
        self.assertEqual(self.calls, 2)


class AnswerCacheTests(unittest.TestCase):
    def test_drops_the_oldest_answer(self) -> None:
        cache = AnswerCache(max_answers=2)
        for prompt in ("a", "b", "c"):
            cache.update(prompt, "model", [])
        with track_answers() as log:
            for prompt in ("a", "b", "c"):
                cache.lookup(prompt, "model")
        self.assertEqual([at is not None for at in log.answers], [False, True, True])


if __name__ == "__main__":
    unittest.main()
