# Setup

Create a virtual environment, install `requirements.txt`, and set `OPENAI_API_KEY` in the environment or a local `.env` file. Optionally set `OPENAI_MODEL` and `OPENAI_BASE_URL` for an OpenAI-compatible provider.

Run the CLI with `python agent.py`. The agent cannot start model conversations without a configured provider. Never commit `.env` or credentials.
