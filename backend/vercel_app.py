"""Expose the existing API under Vercel's public /api path."""

from fastapi import FastAPI

from app.main import app as api

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.mount("/api", api)
