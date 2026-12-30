"""ASGI entry point: uvicorn backend.api_main:app --host 0.0.0.0 --port 8000."""
from dotenv import load_dotenv

load_dotenv()

from backend.api import app

__all__ = ["app"]
