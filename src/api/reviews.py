"""
Review API endpoints.

Provides manual review triggers and review status queries.
"""

from typing import Any
from uuid import UUID

import structlog
from fastapi import APIRouter, BackgroundTasks, HTTPException, status

from src.models.review import ReviewRequest, ReviewResult, ReviewStatus
from src.services.review_service import ReviewService

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])

# Review service singleton
_review_service: ReviewService | None = None


def get_review_service() -> ReviewService:
    """Get or create the review service."""
    global _review_service
    if _review_service is None:
        _review_service = ReviewService()
    return _review_service


@router.post("", response_model=dict[str, Any])
async def trigger_review(
    request: ReviewRequest,
    background_tasks: BackgroundTasks,
):
    """
    Manually trigger a code review for a pull request.

    Args:
        request: Review request with repo, PR number, and options

    Returns:
        Review job information
    """
    logger.info(
        "Manual review triggered",
        repo=request.repo,
        pr_number=request.pr_number,
        options=request.options.model_dump(),
    )

    review_service = get_review_service()

    # Create a review job
    review_id = await review_service.create_review_job(
        repo=request.repo,
        pr_number=request.pr_number,
        options=request.options,
    )

    # Trigger review in background
    background_tasks.add_task(
        review_service.review_pull_request,
        repo=request.repo,
        pr_number=request.pr_number,
        review_id=review_id,
        options=request.options,
    )

    return {
        "status": "accepted",
        "review_id": str(review_id),
        "repo": request.repo,
        "pr_number": request.pr_number,
        "message": "Review job created",
    }


@router.get("/{review_id}", response_model=dict[str, Any])
async def get_review_status(review_id: str):
    """
    Get the status of a review job.

    Args:
        review_id: UUID of the review job

    Returns:
        Review status and results (if complete)
    """
    try:
        uuid_id = UUID(review_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid review ID format",
        )

    review_service = get_review_service()
    result = await review_service.get_review_status(uuid_id)

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review not found",
        )

    response = {
        "id": str(result.id),
        "status": result.status.value,
        "repo": result.repo,
        "pr_number": result.pr_number,
        "commit_sha": result.commit_sha,
        "started_at": result.started_at.isoformat(),
    }

    if result.completed_at:
        response["completed_at"] = result.completed_at.isoformat()
        response["duration_ms"] = result.duration_ms

    if result.status == ReviewStatus.COMPLETED and result.aggregated_review:
        response["assessment"] = result.aggregated_review.overall_assessment.value
        response["total_findings"] = result.aggregated_review.total_findings
        response["blocking_count"] = result.aggregated_review.blocking_count
        response["summary"] = result.aggregated_review.summary

    if result.error:
        response["error"] = result.error

    return response


@router.get("/{review_id}/details", response_model=dict[str, Any])
async def get_review_details(review_id: str):
    """
    Get detailed results of a review.

    Args:
        review_id: UUID of the review job

    Returns:
        Full review results including all findings
    """
    try:
        uuid_id = UUID(review_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid review ID format",
        )

    review_service = get_review_service()
    result = await review_service.get_review_status(uuid_id)

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review not found",
        )

    if result.status != ReviewStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Review not completed (status: {result.status.value})",
        )

    return {
        "id": str(result.id),
        "status": result.status.value,
        "repo": result.repo,
        "pr_number": result.pr_number,
        "commit_sha": result.commit_sha,
        "started_at": result.started_at.isoformat(),
        "completed_at": result.completed_at.isoformat() if result.completed_at else None,
        "duration_ms": result.duration_ms,
        "aggregated_review": (
            result.aggregated_review.model_dump()
            if result.aggregated_review
            else None
        ),
        "agent_outputs": (
            result.agent_outputs.model_dump()
            if result.agent_outputs
            else None
        ),
        "formatted_comment": result.formatted_comment,
    }


@router.get("/{review_id}/comment", response_model=dict[str, str])
async def get_review_comment(review_id: str):
    """
    Get the formatted GitHub comment for a review.

    Args:
        review_id: UUID of the review job

    Returns:
        Formatted markdown comment
    """
    try:
        uuid_id = UUID(review_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid review ID format",
        )

    review_service = get_review_service()
    result = await review_service.get_review_status(uuid_id)

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review not found",
        )

    if not result.formatted_comment:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No formatted comment available",
        )

    return {
        "comment": result.formatted_comment,
    }


@router.delete("/{review_id}")
async def cancel_review(review_id: str):
    """
    Cancel a pending review job.

    Args:
        review_id: UUID of the review job

    Returns:
        Cancellation status
    """
    try:
        uuid_id = UUID(review_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid review ID format",
        )

    review_service = get_review_service()
    success = await review_service.cancel_review(uuid_id)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review not found or already completed",
        )

    return {"status": "cancelled", "review_id": review_id}
