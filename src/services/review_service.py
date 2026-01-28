"""
Review service for orchestrating code reviews.

Provides the main entry point for running code reviews on pull requests.
"""

from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

import structlog

from src.config import settings
from src.models.github import FileChange, ReviewEvent
from src.models.review import (
    AgentOutput,
    AggregatedReview,
    ReviewOptions,
    ReviewResult,
    ReviewStatus,
)
from src.orchestration.graph import create_review_graph
from src.services.github_service import GitHubService, get_github_service

logger = structlog.get_logger(__name__)


class ReviewService:
    """
    Service for orchestrating code reviews.

    Coordinates the review process from fetching PR data to
    posting the review comment.
    """

    def __init__(
        self,
        github_service: Optional[GitHubService] = None,
    ):
        """
        Initialize the review service.

        Args:
            github_service: Optional pre-configured GitHub service
        """
        self._github = github_service
        self._reviews: dict[UUID, ReviewResult] = {}

    @property
    def github(self) -> GitHubService:
        """Get the GitHub service."""
        if self._github is None:
            self._github = get_github_service()
        return self._github

    async def create_review_job(
        self,
        repo: str,
        pr_number: int,
        options: Optional[ReviewOptions] = None,
    ) -> UUID:
        """
        Create a new review job.

        Args:
            repo: Repository name
            pr_number: Pull request number
            options: Review options

        Returns:
            UUID of the created review job
        """
        review_id = uuid4()

        result = ReviewResult(
            id=review_id,
            status=ReviewStatus.PENDING,
            repo=repo,
            pr_number=pr_number,
            commit_sha="",  # Will be set when review starts
            started_at=datetime.utcnow(),
        )

        self._reviews[review_id] = result

        logger.info(
            "Created review job",
            review_id=str(review_id),
            repo=repo,
            pr_number=pr_number,
        )

        return review_id

    async def get_review_status(self, review_id: UUID) -> Optional[ReviewResult]:
        """
        Get the status of a review job.

        Args:
            review_id: UUID of the review

        Returns:
            ReviewResult or None if not found
        """
        return self._reviews.get(review_id)

    async def cancel_review(self, review_id: UUID) -> bool:
        """
        Cancel a pending review.

        Args:
            review_id: UUID of the review

        Returns:
            True if cancelled successfully
        """
        result = self._reviews.get(review_id)
        if not result:
            return False

        if result.status not in {ReviewStatus.PENDING, ReviewStatus.IN_PROGRESS}:
            return False

        result.status = ReviewStatus.CANCELLED
        result.completed_at = datetime.utcnow()

        logger.info(
            "Review cancelled",
            review_id=str(review_id),
        )

        return True

    async def review_pull_request(
        self,
        repo: str,
        pr_number: int,
        commit_sha: Optional[str] = None,
        review_id: Optional[UUID] = None,
        options: Optional[ReviewOptions] = None,
        post_comment: bool = True,
    ) -> ReviewResult:
        """
        Run a complete code review on a pull request.

        Args:
            repo: Repository in 'owner/repo' format
            pr_number: Pull request number
            commit_sha: Optional specific commit to review
            review_id: Optional existing review job ID
            options: Review options
            post_comment: Whether to post the review to GitHub

        Returns:
            ReviewResult with all findings
        """
        # Get or create review result
        if review_id and review_id in self._reviews:
            result = self._reviews[review_id]
        else:
            review_id = review_id or uuid4()
            result = ReviewResult(
                id=review_id,
                status=ReviewStatus.PENDING,
                repo=repo,
                pr_number=pr_number,
                commit_sha="",
                started_at=datetime.utcnow(),
            )
            self._reviews[review_id] = result

        result.status = ReviewStatus.IN_PROGRESS

        logger.info(
            "Starting review",
            review_id=str(review_id),
            repo=repo,
            pr_number=pr_number,
        )

        try:
            # Get PR data
            pr = await self.github.get_pull_request(repo, pr_number)
            result.commit_sha = commit_sha or pr.head_sha

            # Get files
            files = await self.github.get_pull_request_files(
                repo, pr_number, max_files=settings.max_files_per_pr
            )

            if not files:
                logger.warning(
                    "No files to review",
                    repo=repo,
                    pr_number=pr_number,
                )
                result.complete(success=True)
                return result

            # Get context
            context = await self.github.get_repository_context(repo, pr_number)

            # Run the review graph
            graph = create_review_graph()
            state = await graph.run(
                repo=repo,
                pr_number=pr_number,
                commit_sha=result.commit_sha,
                files=files,
                context=context,
            )

            # Extract results from state
            result.agent_outputs = AgentOutput(
                security=state.get("security_output"),
                style=state.get("style_output"),
                bugs=state.get("bug_output"),
                performance=state.get("performance_output"),
                docs=state.get("docs_output"),
                tests=state.get("test_output"),
            )
            result.aggregated_review = state.get("aggregated_review")
            result.formatted_comment = state.get("formatted_comment")

            # Post to GitHub if requested
            if post_comment and result.formatted_comment:
                await self._post_review_to_github(
                    repo, pr_number, result, commit_sha=result.commit_sha
                )

            result.complete(success=True)

            logger.info(
                "Review completed",
                review_id=str(review_id),
                repo=repo,
                pr_number=pr_number,
                findings=result.aggregated_review.total_findings if result.aggregated_review else 0,
            )

        except Exception as e:
            logger.error(
                "Review failed",
                review_id=str(review_id),
                repo=repo,
                pr_number=pr_number,
                error=str(e),
            )
            result.complete(success=False, error=str(e))

        return result

    async def _post_review_to_github(
        self,
        repo: str,
        pr_number: int,
        result: ReviewResult,
        commit_sha: Optional[str] = None,
    ) -> None:
        """Post the review results to GitHub."""
        if not result.formatted_comment:
            return

        # Determine review event based on assessment
        event = ReviewEvent.COMMENT
        if result.aggregated_review:
            assessment = result.aggregated_review.overall_assessment
            if assessment.value == "approve":
                event = ReviewEvent.APPROVE
            elif assessment.value == "request_changes":
                event = ReviewEvent.REQUEST_CHANGES

        # Build inline comments for high-severity issues
        inline_comments = []
        if result.aggregated_review:
            # Add inline comments for critical and high issues
            for issue in result.aggregated_review.critical_issues + result.aggregated_review.high_issues:
                if issue.file_path and issue.line_number:
                    inline_comments.append({
                        "path": issue.file_path,
                        "line": issue.line_number,
                        "body": f"**{issue.category}**\n\n{issue.description}\n\n**Suggestion:** {issue.fix_suggestion}",
                    })

        try:
            await self.github.post_review(
                repo=repo,
                pr_number=pr_number,
                body=result.formatted_comment,
                event=event,
                inline_comments=inline_comments[:20],  # Limit inline comments
                commit_sha=commit_sha,
            )

            logger.info(
                "Posted review to GitHub",
                repo=repo,
                pr_number=pr_number,
                event=event.value,
                inline_comments=len(inline_comments),
            )

        except Exception as e:
            logger.error(
                "Failed to post review to GitHub",
                repo=repo,
                pr_number=pr_number,
                error=str(e),
            )
            # Don't fail the review, just log the error


# Singleton instance
_review_service: Optional[ReviewService] = None


def get_review_service() -> ReviewService:
    """Get or create the review service singleton."""
    global _review_service
    if _review_service is None:
        _review_service = ReviewService()
    return _review_service
