"""API process entrypoint. Run with: ``uvicorn app.entrypoints.api_main:app``."""

from app.api.app import create_app

app = create_app()
