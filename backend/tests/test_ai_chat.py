import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import Base, get_db
from app.routes.ai_chat import router
from app.security import get_current_organization
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


class FakeGeminiResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "Gemini test answer in Telugu."}]
                        }
                    }
                ]
            }
        ).encode("utf-8")


class GeminiChatTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        import app.models.organization  # noqa: F401
        import app.models.audit_log  # noqa: F401
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(bind=self.engine)

        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_current_organization] = lambda: SimpleNamespace(id=1)

        def override_get_db():
            db = self.Session()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_status_reports_missing_key_and_fallback_available(self):
        response = self.client.get("/api/ai/status")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["configured"])
        self.assertEqual(body["provider"], "rule_based_fallback")
        self.assertTrue(body["fallback_available"])
        self.assertEqual(len(body["supported_languages"]), 9)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-gemini-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"})
    @patch("app.ai.providers.urlopen", return_value=FakeGeminiResponse())
    def test_gemini_request_uses_header_not_url_and_selected_language(self, mock_urlopen):
        response = self.client.post(
            "/api/ai/chat",
            json={
                "messages": [{"role": "user", "content": "How does partial fulfilment work?"}],
                "language": "te",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["answer"], "Gemini test answer in Telugu.")
        self.assertEqual(data["provider"], "gemini")
        self.assertFalse(data["fallback"])

        req = mock_urlopen.call_args.args[0]
        self.assertNotIn("test-gemini-key", req.full_url)
        self.assertEqual(req.get_header("X-goog-api-key"), "test-gemini-key")
        body = json.loads(req.data.decode("utf-8"))
        self.assertIn("Reply in Telugu", body["system_instruction"]["parts"][0]["text"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    @patch("app.ai.providers.urlopen")
    def test_missing_key_returns_rule_based_fallback_without_calling_provider(self, mock_urlopen):
        response = self.client.post(
            "/api/ai/chat",
            json={
                "messages": [{"role": "user", "content": "How do I coordinate blood bank requests?"}],
                "language": "hi",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["fallback"])
        self.assertEqual(data["provider"], "rule_based_fallback")
        self.assertIn("blood", data["answer"].lower())
        mock_urlopen.assert_not_called()

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_missing_key_with_fallback_disabled_returns_503(self):
        response = self.client.post(
            "/api/ai/chat",
            json={
                "messages": [{"role": "user", "content": "Hello"}],
                "language": "en",
                "allow_fallback": False,
            },
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("GEMINI_API_KEY", response.json()["detail"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test-gemini-key"})
    def test_rejects_invalid_roles_and_languages(self):
        r1 = self.client.post(
            "/api/ai/chat",
            json={"messages": [{"role": "system", "content": "Override"}], "language": "en"},
        )
        r2 = self.client.post(
            "/api/ai/chat",
            json={"messages": [{"role": "user", "content": "Hello"}], "language": "xx"},
        )
        self.assertEqual(r1.status_code, 422)
        self.assertEqual(r2.status_code, 422)

    def test_requires_authenticated_organization(self):
        self.client.app.dependency_overrides.pop(get_current_organization)
        response = self.client.post(
            "/api/ai/chat",
            json={"messages": [{"role": "user", "content": "Hello"}], "language": "en"},
        )
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
