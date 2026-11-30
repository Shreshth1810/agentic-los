"""Integration tests call Gemini: load the project .env (GOOGLE_GENAI_USE_ENTERPRISE, project,
location, LOS_BASE_URL) as the served app does in app/fast_api_app.py."""

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
