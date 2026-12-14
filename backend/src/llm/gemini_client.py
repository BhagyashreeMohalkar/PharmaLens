"""Google Gemini API wrapper using the official google-genai SDK."""

from functools import lru_cache
import logging
from typing import Protocol, TypeVar

from google import genai
from google.genai import types
from pydantic import BaseModel

logger = logging.getLogger(__name__)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class LLMNotConfiguredError(Exception):
    """Raised when GEMINI_API_KEY is missing."""


class LLMServiceError(Exception):
    """Raised when the Gemini API call fails or returns invalid output."""


class LLMClient(Protocol):
    """Protocol for structured LLM generation clients."""

    model_name: str

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        """Generate a response validated against a Pydantic schema."""
        ...


class GeminiClient:
    """Free-tier friendly Gemini API client returning validated structured JSON."""

    def __init__(self, api_key: str, model_name: str = "gemini-3.5-flash-lite") -> None:
        self.api_key = api_key.strip()
        self.model_name = model_name
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if not self.api_key:
            raise LLMNotConfiguredError(
                "GEMINI_API_KEY is not configured. Add a free Google AI Studio API key to your .env file."
            )
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_schema: type[SchemaT],
    ) -> SchemaT:
        """Call Gemini with low temperature and JSON schema enforcement."""
        client = self._get_client()
        try:
            response = client.models.generate_content(
                model=self.model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.1,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
        except LLMNotConfiguredError:
            raise
        except Exception as exc:
            logger.exception("Gemini API request failed: %s", exc)
            raise LLMServiceError(f"Gemini API error: {exc}") from exc

        if response.parsed is not None and isinstance(response.parsed, response_schema):
            return response.parsed

        raw_text = (response.text or "").strip()
        if not raw_text:
            raise LLMServiceError("Gemini returned an empty response.")

        try:
            return response_schema.model_validate_json(raw_text)
        except Exception as exc:
            raise LLMServiceError(f"Failed to parse Gemini JSON output: {exc}") from exc


@lru_cache(maxsize=4)
def get_llm_client(api_key: str, model_name: str = "gemini-3.5-flash-lite") -> GeminiClient:
    """Return a cached GeminiClient instance."""
    return GeminiClient(api_key=api_key, model_name=model_name)
