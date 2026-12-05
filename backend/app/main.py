"""ASGI entry point:  uvicorn app.main:app --reload --port 8000"""
from .api import create_app

app = create_app()
