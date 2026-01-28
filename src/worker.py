"""
Celery worker for background task processing.

Handles asynchronous review processing with rate limiting and retries.
"""

from celery import Celery

from src.config import settings

# Create Celery app
app = Celery(
    "code_review_agent",
    broker=settings.redis_url,
    backend=settings.redis_url,
)

# Configure Celery
app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,  # 10 minutes
    task_soft_time_limit=540,  # 9 minutes
    worker_prefetch_multiplier=1,
    worker_concurrency=settings.max_concurrent_reviews,
)


@app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
)
def process_review(
    self,
    repo: str,
    pr_number: int,
    commit_sha: str | None = None,
) -> dict:
    """
    Process a code review as a background task.

    Args:
        repo: Repository name
        pr_number: Pull request number
        commit_sha: Optional commit SHA

    Returns:
        Review result summary
    """
    import asyncio
    from src.services.review_service import get_review_service

    async def run_review():
        service = get_review_service()
        result = await service.review_pull_request(
            repo=repo,
            pr_number=pr_number,
            commit_sha=commit_sha,
            post_comment=True,
        )
        return {
            "review_id": str(result.id),
            "status": result.status.value,
            "findings": result.aggregated_review.total_findings if result.aggregated_review else 0,
        }

    return asyncio.get_event_loop().run_until_complete(run_review())


@app.task
def health_check() -> dict:
    """Simple health check task."""
    return {"status": "ok"}
