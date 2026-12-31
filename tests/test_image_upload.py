import base64
import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from app import config
from app.main import app

SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"></svg>'


def encode(image_format: str) -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, image_format)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class ImageUploadTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def test_unusable_images_are_rejected_before_any_model_call(self) -> None:
        images = {
            "svg": base64.b64encode(SVG).decode("ascii"),
            "bmp": encode("BMP"),
            "garbage": base64.b64encode(b"not an image").decode("ascii"),
            "not base64": "%%%",
        }
        with (
            patch.multiple(config, USE_LLM_REVIEWS=True, OPENAI_API_KEY="test"),
            patch("app.services.llm.ChatOpenAI") as openai,
        ):
            for name, image in images.items():
                for text in (None, "Client -> API Gateway -> Database"):
                    with self.subTest(name=name, text=text):
                        response = self.client.post(
                            "/api/v1/reviews/design",
                            json={"diagram_image_base64": image, "diagram_text": text},
                        )
                        self.assertEqual(response.status_code, 422)
                        detail = response.json()["detail"]
                        self.assertEqual(
                            detail["message"], "The diagram image could not be read."
                        )
                        self.assertTrue(detail["validation"]["reasons"])
        openai.assert_not_called()

    def test_image_without_text_is_rejected_clearly(self) -> None:
        with patch.object(config, "USE_LLM_REVIEWS", False):
            response = self.client.post(
                "/api/v1/reviews/design", json={"diagram_image_base64": encode("PNG")}
            )
        self.assertEqual(response.status_code, 422)
        self.assertIn("no readable text", str(response.json()))

    def test_real_image_type_wins_over_the_declared_one(self) -> None:
        with (
            patch("app.services.image_parser.get_chat_model"),
            patch(
                "app.services.image_parser._parse_with_llm",
                return_value="Client -> API Gateway -> Database",
            ) as parse,
        ):
            response = self.client.post(
                "/api/v1/reviews/design",
                json={
                    "diagram_image_base64": encode("WEBP"),
                    "diagram_image_media_type": "image/png",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(parse.call_args.args[2], "image/webp")

    def test_image_is_read_once_and_reviewed_as_corrected(self) -> None:
        with (
            patch("app.services.image_parser.get_chat_model") as get_model,
            patch(
                "app.services.image_parser._parse_with_llm",
                return_value="Database -> API Gateway",
            ) as parse,
        ):
            get_model.return_value.model = "vision-model"
            read = self.client.post(
                "/api/v1/reviews/read-image", json={"diagram_image_base64": encode("PNG")}
            )
            self.assertEqual(
                read.json(),
                {
                    "image_text": "Database -> API Gateway",
                    "model": "vision-model",
                    "reused_from": None,
                },
            )
            with patch.object(config, "USE_LLM_REVIEWS", False):
                response = self.client.post(
                    "/api/v1/reviews/full",
                    json={
                        "diagram_image_base64": encode("PNG"),
                        "image_text": "API Gateway -> Database",
                    },
                )
        parse.assert_called_once()
        body = response.json()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(body["validation"]["diagram_text"], "API Gateway -> Database")
        self.assertIn("after you checked it", body["overview"]["approach"][0])
        self.assertIn("cost", body["overview"]["not_assessed"])

    def test_checked_text_is_still_validated(self) -> None:
        response = self.client.post(
            "/api/v1/reviews/design", json={"image_text": "Mix dough -> Bake loaf"}
        )
        self.assertEqual(response.status_code, 422)

    def test_reading_rejects_bad_images_and_non_diagrams(self) -> None:
        bad = self.client.post(
            "/api/v1/reviews/read-image", json={"diagram_image_base64": "%%%"}
        )
        self.assertEqual(bad.status_code, 422)
        with (
            patch("app.services.image_parser.get_chat_model"),
            patch(
                "app.services.image_parser._parse_with_llm",
                return_value="No architecture diagram found.",
            ),
        ):
            photo = self.client.post(
                "/api/v1/reviews/read-image", json={"diagram_image_base64": encode("PNG")}
            )
        self.assertEqual(photo.status_code, 422)
        self.assertIn("No architecture diagram", photo.json()["detail"]["message"])


if __name__ == "__main__":
    unittest.main()
