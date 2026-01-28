"""
API module for the Code Review Agent system.

Provides FastAPI routers for:
- GitHub webhooks
- Manual review triggers
- Health checks
- Review status
"""

from src.api.health import router as health_router
from src.api.reviews import router as reviews_router
from src.api.webhooks import router as webhooks_router

__all__ = [
    "health_router",
    "reviews_router",
    "webhooks_router",
]
