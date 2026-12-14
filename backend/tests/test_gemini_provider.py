"""
Focused mocked unit tests for GeminiProvider and get_llm_provider.
Does not make any real API calls.
"""

import sys
import types as py_types
import unittest
from unittest.mock import MagicMock, patch

from app.services.llm_provider import (
    GeminiProvider,
    LLMInvalidResponseError,
    LLMMessage,
    LLMMissingCredentialsError,
    LLMProviderError,
    LLMRateLimitError,
    LLMRequest,
    LLMTimeoutError,
    OpenAIProvider,
    get_llm_provider,
)


def _build_fake_google_modules():
    """Create minimal fake google.genai modules for isolated unit testing."""
    google_mod = py_types.ModuleType("google")
    genai_mod = py_types.ModuleType("google.genai")
    errors_mod = py_types.ModuleType("google.genai.errors")
    types_mod = py_types.ModuleType("google.genai.types")

    class FakeAPIError(Exception):
        def __init__(self, message: str, code: int = 500):
            super().__init__(message)
            self.code = code

    class FakePart:
        @staticmethod
        def from_text(text: str):
            return {"text": text}

    class FakeContent:
        def __init__(self, role: str, parts: list):
            self.role = role
            self.parts = parts

    class FakeHttpOptions:
        def __init__(self, timeout: int):
            self.timeout = timeout

    class FakeGenerateContentConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    errors_mod.APIError = FakeAPIError
    types_mod.Part = FakePart
    types_mod.Content = FakeContent
    types_mod.HttpOptions = FakeHttpOptions
    types_mod.GenerateContentConfig = FakeGenerateContentConfig

    genai_mod.errors = errors_mod
    genai_mod.types = types_mod
    genai_mod.Client = MagicMock()
    google_mod.genai = genai_mod

    return {
        "google": google_mod,
        "google.genai": genai_mod,
        "google.genai.errors": errors_mod,
        "google.genai.types": types_mod,
    }, FakeAPIError, genai_mod


class TestGeminiProvider(unittest.TestCase):
    def test_missing_credentials_raises_error(self):
        provider = GeminiProvider(api_key="")
        req = LLMRequest(messages=[LLMMessage(role="user", content="Hello")])
        with self.assertRaises(LLMMissingCredentialsError):
            provider.generate(req)

    def test_generate_success_extracts_content_and_usage(self):
        fake_modules, _, genai_mod = _build_fake_google_modules()

        fake_usage = MagicMock()
        fake_usage.prompt_token_count = 12
        fake_usage.candidates_token_count = 8
        fake_usage.total_token_count = 20

        fake_response = MagicMock()
        fake_response.text = "Hello from Gemini!"
        fake_response.usage_metadata = fake_usage

        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = fake_response
        genai_mod.Client.return_value = mock_client

        with patch.dict(sys.modules, fake_modules):
            provider = GeminiProvider(api_key="test-gemini-key", default_model="gemini-2.5-flash")
            req = LLMRequest(
                messages=[
                    LLMMessage(role="system", content="You are helpful."),
                    LLMMessage(role="user", content="Hi"),
                ],
                temperature=0.5,
                max_tokens=256,
            )
            resp = provider.generate(req)

        self.assertEqual(resp.provider, "gemini")
        self.assertEqual(resp.model, "gemini-2.5-flash")
        self.assertEqual(resp.content, "Hello from Gemini!")
        self.assertIsNotNone(resp.usage)
        self.assertEqual(resp.usage.prompt_tokens, 12)
        self.assertEqual(resp.usage.completion_tokens, 8)
        self.assertEqual(resp.usage.total_tokens, 20)
        self.assertGreaterEqual(resp.latency_ms, 0.0)
        genai_mod.Client.assert_called_once_with(api_key="test-gemini-key")

    def test_rate_limit_error_mapped(self):
        fake_modules, FakeAPIError, genai_mod = _build_fake_google_modules()
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = FakeAPIError("Rate limited", code=429)
        genai_mod.Client.return_value = mock_client

        with patch.dict(sys.modules, fake_modules):
            provider = GeminiProvider(api_key="test-gemini-key")
            req = LLMRequest(messages=[LLMMessage(role="user", content="Hi")])
            with self.assertRaises(LLMRateLimitError):
                provider.generate(req)

    def test_auth_error_mapped_to_provider_error(self):
        fake_modules, FakeAPIError, genai_mod = _build_fake_google_modules()
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = FakeAPIError("Unauthorized", code=401)
        genai_mod.Client.return_value = mock_client

        with patch.dict(sys.modules, fake_modules):
            provider = GeminiProvider(api_key="bad-key")
            req = LLMRequest(messages=[LLMMessage(role="user", content="Hi")])
            with self.assertRaises(LLMProviderError):
                provider.generate(req)

    def test_404_error_includes_api_message(self):
        fake_modules, FakeAPIError, genai_mod = _build_fake_google_modules()
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = FakeAPIError(
            "models/gemini-1.5-flash is not found", code=404
        )
        genai_mod.Client.return_value = mock_client

        with patch.dict(sys.modules, fake_modules):
            provider = GeminiProvider(api_key="test-gemini-key", default_model="gemini-1.5-flash")
            req = LLMRequest(messages=[LLMMessage(role="user", content="Hi")])
            with self.assertRaises(LLMProviderError) as ctx:
                provider.generate(req)
            self.assertIn("404", str(ctx.exception))
            self.assertIn("models/gemini-1.5-flash is not found", str(ctx.exception))

    def test_timeout_error_mapped(self):
        fake_modules, _, genai_mod = _build_fake_google_modules()
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = TimeoutError("timed out")
        genai_mod.Client.return_value = mock_client

        with patch.dict(sys.modules, fake_modules):
            provider = GeminiProvider(api_key="test-gemini-key")
            req = LLMRequest(messages=[LLMMessage(role="user", content="Hi")])
            with self.assertRaises(LLMTimeoutError):
                provider.generate(req)

    def test_empty_response_raises_invalid_response(self):
        fake_modules, _, genai_mod = _build_fake_google_modules()
        fake_response = MagicMock()
        fake_response.text = ""
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = fake_response
        genai_mod.Client.return_value = mock_client

        with patch.dict(sys.modules, fake_modules):
            provider = GeminiProvider(api_key="test-gemini-key")
            req = LLMRequest(messages=[LLMMessage(role="user", content="Hi")])
            with self.assertRaises(LLMInvalidResponseError):
                provider.generate(req)


class TestGetLLMProvider(unittest.TestCase):
    def test_defaults_to_openai(self):
        with patch("app.services.llm_provider.settings.LLM_PROVIDER", "openai"):
            provider = get_llm_provider()
            self.assertIsInstance(provider, OpenAIProvider)

    def test_selects_gemini_explicitly(self):
        provider = get_llm_provider("gemini")
        self.assertIsInstance(provider, GeminiProvider)

    def test_unsupported_provider_raises(self):
        with self.assertRaises(LLMProviderError):
            get_llm_provider("unknown_provider")


if __name__ == "__main__":
    unittest.main()
