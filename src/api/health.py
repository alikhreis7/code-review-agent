"""
Health check endpoints.

Provides health and readiness endpoints for monitoring and orchestration.
"""

from datetime import datetime
from typing import Any

import structlog
from fastapi import APIRouter

from src.config import settings

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict[str, Any]:
    """
    Basic health check endpoint.

    Returns:
        Health status and basic info
    """
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "service": "code-review-agent",
        "version": "1.0.0",
    }


@router.get("/health/ready")
async def readiness_check() -> dict[str, Any]:
    """
    Readiness check endpoint.

    Verifies that all required services are available.

    Returns:
        Readiness status and component statuses
    """
    checks = {
        "config": _check_config(),
        "openai": await _check_openai(),
    }

    # Overall status
    all_healthy = all(c["status"] == "ok" for c in checks.values())

    return {
        "status": "ready" if all_healthy else "not_ready",
        "timestamp": datetime.utcnow().isoformat(),
        "checks": checks,
    }


@router.get("/health/live")
async def liveness_check() -> dict[str, str]:
    """
    Liveness check endpoint.

    Simple check to verify the service is running.

    Returns:
        Liveness status
    """
    return {"status": "alive"}


def _check_config() -> dict[str, Any]:
    """Check configuration is valid."""
    issues = []

    if not settings.openai_api_key.get_secret_value():
        issues.append("OpenAI API key not configured")

    if not settings.github_app_id and not settings.github_token:
        issues.append("GitHub authentication not configured")

    return {
        "status": "ok" if not issues else "error",
        "issues": issues if issues else None,
    }


async def _check_openai() -> dict[str, Any]:
    """Check OpenAI API connectivity."""
    try:
        from langchain_openai import ChatOpenAI

        llm = ChatOpenAI(
            model="gpt-3.5-turbo",
            max_tokens=5,
            api_key=settings.openai_api_key.get_secret_value(),
        )

        # Quick test call
        response = await llm.ainvoke("Hi")

        return {
            "status": "ok",
            "model": settings.openai_model,
        }
    except Exception as e:
        logger.warning("OpenAI health check failed", error=str(e))
        return {
            "status": "error",
            "error": str(e),
        }


@router.get("/info")
async def service_info() -> dict[str, Any]:
    """
    Get service information.

    Returns:
        Service configuration and status
    """
    return {
        "service": "code-review-agent",
        "version": "1.0.0",
        "environment": settings.app_env,
        "enabled_agents": settings.get_enabled_agents(),
        "config": {
            "openai_model": settings.openai_model,
            "max_files_per_pr": settings.max_files_per_pr,
            "auto_approve_max_issues": settings.auto_approve_max_issues,
            "block_on_critical": settings.block_on_critical,
            "block_on_high": settings.block_on_high,
        },
    }
