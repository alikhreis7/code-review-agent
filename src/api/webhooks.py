"""
GitHub webhook handlers.

Receives and processes GitHub webhook events for pull requests.
"""

import hashlib
import hmac
from typing import Any

import structlog
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request, status

from src.config import settings
from src.models.github import WebhookAction, WebhookPayload
from src.services.review_service import ReviewService

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Review service singleton
_review_service: ReviewService | None = None


def get_review_service() -> ReviewService:
    """Get or create the review service."""
    global _review_service
    if _review_service is None:
        _review_service = ReviewService()
    return _review_service


def verify_signature(payload: bytes, signature: str) -> bool:
    """
    Verify GitHub webhook signature.

    Args:
        payload: Raw request body
        signature: X-Hub-Signature-256 header value

    Returns:
        True if signature is valid
    """
    secret = settings.github_webhook_secret.get_secret_value()

    if not secret:
        logger.warning("Webhook secret not configured, skipping verification")
        return True

    if not signature or not signature.startswith("sha256="):
        return False

    expected_sig = signature[7:]
    computed_sig = hmac.new(
        secret.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected_sig, computed_sig)


@router.post("/github")
async def handle_github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_github_event: str = Header(..., alias="X-GitHub-Event"),
    x_hub_signature_256: str = Header(None, alias="X-Hub-Signature-256"),
    x_github_delivery: str = Header(None, alias="X-GitHub-Delivery"),
):
    """
    Handle GitHub webhook events.

    Processes pull_request events and triggers code reviews.
    """
    # Get raw body for signature verification
    body = await request.body()

    # Verify signature
    if not verify_signature(body, x_hub_signature_256 or ""):
        logger.warning(
            "Invalid webhook signature",
            delivery_id=x_github_delivery,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid signature",
        )

    # Only process pull_request events
    if x_github_event != "pull_request":
        logger.debug(
            "Ignoring non-pull_request event",
            event=x_github_event,
            delivery_id=x_github_delivery,
        )
        return {"status": "ignored", "event": x_github_event}

    # Parse payload
    try:
        payload_data = await request.json()
        payload = WebhookPayload(**payload_data)
    except Exception as e:
        logger.error(
            "Failed to parse webhook payload",
            error=str(e),
            delivery_id=x_github_delivery,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid payload: {str(e)}",
        )

    # Check if we should review this PR
    if not payload.should_review:
        logger.info(
            "Ignoring PR action",
            action=payload.action.value,
            repo=payload.repository.full_name,
            pr=payload.number,
        )
        return {
            "status": "ignored",
            "action": payload.action.value,
            "reason": "Action does not trigger review",
        }

    # Check if PR is a draft
    if payload.pull_request.draft:
        logger.info(
            "Ignoring draft PR",
            repo=payload.repository.full_name,
            pr=payload.number,
        )
        return {
            "status": "ignored",
            "reason": "Draft PR",
        }

    logger.info(
        "Processing PR webhook",
        repo=payload.repository.full_name,
        pr=payload.number,
        action=payload.action.value,
        delivery_id=x_github_delivery,
    )

    # Trigger review in background
    review_service = get_review_service()
    background_tasks.add_task(
        review_service.review_pull_request,
        repo=payload.repository.full_name,
        pr_number=payload.number,
        commit_sha=payload.pull_request.head_sha,
    )

    return {
        "status": "accepted",
        "repo": payload.repository.full_name,
        "pr_number": payload.number,
        "message": "Review triggered",
    }


@router.post("/github/test")
async def test_webhook():
    """
    Test endpoint for webhook connectivity.

    Returns basic info about the webhook configuration.
    """
    return {
        "status": "ok",
        "webhook_secret_configured": bool(
            settings.github_webhook_secret.get_secret_value()
        ),
        "enabled_agents": settings.get_enabled_agents(),
    }
