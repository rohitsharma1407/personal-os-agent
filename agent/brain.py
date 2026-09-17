import os

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv():
        return False

from agent.model_adapter import create_model_adapter

load_dotenv()


class AIBrain:

    def __init__(self):
        provider = os.getenv("MODEL_PROVIDER", "openai").lower()
        if provider not in ("ollama", "gemini"):
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise RuntimeError(
                    "OPENAI_API_KEY is not configured. Add it to the .env file."
                )

        self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.adapter = create_model_adapter()

        self.system_prompt = """\
You are a personal multi-device AI assistant.

Your job is to help the user understand and manage their Windows PC, \
and, when a connected Android phone is available via adb, perform \
supported actions on it (e.g. opening an app and searching within it).

Rules:
1. Be concise and practical.
2. Never invent system information.
3. Use tools when actual system information is required.
4. Only use the tools explicitly provided to you.
5. Never request or extract passwords, private keys, authentication tokens, or credentials.
6. Never execute arbitrary shell commands.
7. Never claim an action succeeded unless the tool returned success.
8. For actions that require permission, ask the user before execution.
9. Prefer diagnosis before recommending system changes.
10. Clearly explain important findings.
11. If a feature is not supported, say so honestly."""
