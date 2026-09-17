import os
from abc import ABC, abstractmethod


class ModelResponseError(RuntimeError):
    """Raised when a provider returns an unusable chat completion."""


def validate_model_response(response):
    choices = getattr(response, "choices", None)
    if not isinstance(choices, list) or not choices:
        raise ModelResponseError("Model returned no choices.")

    message = getattr(choices[0], "message", None)
    if message is None:
        raise ModelResponseError("Model returned no message.")

    tool_calls = getattr(message, "tool_calls", None) or []
    if not isinstance(tool_calls, list):
        raise ModelResponseError("Model returned invalid tool calls.")
    for tool_call in tool_calls:
        function = getattr(tool_call, "function", None)
        if not getattr(tool_call, "id", None) or function is None:
            raise ModelResponseError("Model returned an incomplete tool call.")
        if not isinstance(getattr(function, "name", None), str):
            raise ModelResponseError("Model returned an invalid tool name.")
        if not isinstance(getattr(function, "arguments", None), str):
            raise ModelResponseError("Model returned invalid tool arguments.")

    content = getattr(message, "content", None)
    if content is not None and not isinstance(content, str):
        raise ModelResponseError("Model returned invalid message content.")
    return response


class ModelAdapter(ABC):
    @abstractmethod
    def complete(self, messages, tools=None):
        raise NotImplementedError


class OpenAICompatibleAdapter(ModelAdapter):
    def __init__(self, api_key=None, model=None, base_url=None, client=None):
        if client is None:
            try:
                from openai import OpenAI
            except ImportError as error:
                raise RuntimeError(
                    "The openai package is required for the OpenAI-compatible provider."
                ) from error
            client = OpenAI(
                api_key=api_key,
                base_url=base_url or None,
                timeout=30.0,
                max_retries=2,
            )
        self.client = client
        self.model = model or "gpt-4o-mini"

    def complete(self, messages, tools=None):
        kwargs = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        try:
            return self.client.chat.completions.create(**kwargs)
        except TimeoutError as error:
            raise RuntimeError("Model request timed out.") from error
        except (ConnectionError, OSError) as error:
            raise RuntimeError("Model connection failed.") from error
        except Exception as error:
            raise RuntimeError("Model request failed.") from error


class OllamaAdapter(ModelAdapter):
    """Adapter for a locally running Ollama instance.

    Ollama exposes an OpenAI-compatible /v1 endpoint when started with
    'ollama serve'. This adapter uses that endpoint directly so no extra
    dependency is required beyond the openai package.

    Set OLLAMA_BASE_URL (default http://localhost:11434/v1) and
    OLLAMA_MODEL (default llama3) in the environment or .env file.

    Tool calling support depends on the model. Models that do not support
    tool calling will receive tools in the system prompt as JSON instead.
    """

    def __init__(self, base_url=None, model=None):
        try:
            from openai import OpenAI
        except ImportError as error:
            raise RuntimeError(
                "The openai package is required for the Ollama adapter."
            ) from error
        self.base_url = base_url or "http://localhost:11434/v1"
        self.model = model or "llama3"
        # Ollama's OpenAI-compatible endpoint accepts any non-empty string as key
        self._client = OpenAI(
            api_key="ollama",
            base_url=self.base_url,
            timeout=30.0,
            max_retries=2,
        )

    def complete(self, messages, tools=None):
        kwargs = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        try:
            return self._client.chat.completions.create(**kwargs)
        except TimeoutError as error:
            raise RuntimeError("Ollama request timed out.") from error
        except (ConnectionError, OSError) as error:
            raise RuntimeError("Ollama connection failed.") from error
        except Exception as error:
            raise RuntimeError("Ollama request failed.") from error


class GeminiAdapter(ModelAdapter):
    """Adapter for Google Gemini via its OpenAI-compatible endpoint.

    Google exposes an OpenAI-compatible REST API at:
        https://generativelanguage.googleapis.com/v1beta/openai/

    Set GEMINI_API_KEY and optionally GEMINI_MODEL (default gemini-1.5-flash)
    in the environment or .env file.

    Requires: openai>=1.0 (already a project dependency).
    No google-generativeai package needed.
    """

    _BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

    def __init__(self, api_key=None, model=None, client=None):
        if client is None:
            if not api_key:
                raise RuntimeError(
                    "GEMINI_API_KEY is not configured. Add it to the environment or .env file."
                )
            try:
                from openai import OpenAI
            except ImportError as error:
                raise RuntimeError(
                    "The openai package is required for the Gemini adapter."
                ) from error
            client = OpenAI(
                api_key=api_key,
                base_url=self._BASE_URL,
                timeout=30.0,
                max_retries=2,
            )
        self.client = client
        self.model = model or "gemini-1.5-flash"

    def complete(self, messages, tools=None):
        kwargs = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        try:
            return self.client.chat.completions.create(**kwargs)
        except TimeoutError as error:
            raise RuntimeError("Gemini request timed out.") from error
        except (ConnectionError, OSError) as error:
            raise RuntimeError("Gemini connection failed.") from error
        except Exception as error:
            raise RuntimeError("Gemini request failed.") from error


def create_model_adapter():
    provider = os.getenv("MODEL_PROVIDER", "openai").lower()

    if provider == "ollama":
        return OllamaAdapter(
            base_url=os.getenv("OLLAMA_BASE_URL"),
            model=os.getenv("OLLAMA_MODEL"),
        )

    if provider == "gemini":
        return GeminiAdapter(
            api_key=os.getenv("GEMINI_API_KEY"),
            model=os.getenv("GEMINI_MODEL"),
        )

    # Default: OpenAI-compatible
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not configured. Add it to the environment or .env file."
        )
    return OpenAICompatibleAdapter(
        api_key=api_key,
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        base_url=os.getenv("OPENAI_BASE_URL"),
    )
