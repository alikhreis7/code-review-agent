"""
GitHub API client for interacting with pull requests and repositories.

Supports both GitHub App authentication and personal access tokens.
"""

import hmac
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx
import structlog
from github import Auth, Github, GithubIntegration
from github.PullRequest import PullRequest as GHPullRequest
from github.Repository import Repository as GHRepository
from tenacity import retry, stop_after_attempt, wait_exponential

from src.config import settings
from src.models.github import (
    FileChange,
    FileStatus,
    PullRequest,
    Repository,
    ReviewComment,
    ReviewEvent,
    ReviewSubmission,
    User,
    WebhookPayload,
)

logger = structlog.get_logger(__name__)


class GitHubClient:
    """
    GitHub API client with support for both App and token authentication.
    
    This client handles:
    - Fetching pull request data and diffs
    - Posting review comments
    - Setting review status
    - Verifying webhook signatures
    """

    def __init__(
        self,
        token: Optional[str] = None,
        app_id: Optional[int] = None,
        private_key_path: Optional[Path] = None,
    ):
        """
        Initialize the GitHub client.

        Args:
            token: Personal access token (takes precedence if provided)
            app_id: GitHub App ID
            private_key_path: Path to GitHub App private key
        """
        self._github: Optional[Github] = None
        self._integration: Optional[GithubIntegration] = None
        self._installation_tokens: dict[int, tuple[str, datetime]] = {}

        if token:
            # Use personal access token
            self._github = Github(auth=Auth.Token(token))
            logger.info("Initialized GitHub client with personal access token")
        elif app_id and private_key_path and private_key_path.exists():
            # Use GitHub App authentication
            private_key = private_key_path.read_text()
            auth = Auth.AppAuth(app_id, private_key)
            self._integration = GithubIntegration(auth=auth)
            logger.info("Initialized GitHub client with App authentication")
        else:
            # Try settings
            if settings.github_token:
                self._github = Github(
                    auth=Auth.Token(settings.github_token.get_secret_value())
                )
            elif (
                settings.github_app_id
                and settings.github_private_key_path.exists()
            ):
                private_key = settings.github_private_key_path.read_text()
                auth = Auth.AppAuth(settings.github_app_id, private_key)
                self._integration = GithubIntegration(auth=auth)
            else:
                raise ValueError(
                    "No GitHub authentication configured. "
                    "Provide either a token or App credentials."
                )

    def _get_github_for_installation(self, installation_id: int) -> Github:
        """Get a Github instance authenticated for a specific installation."""
        if self._github:
            return self._github

        if not self._integration:
            raise ValueError("No GitHub App integration configured")

        # Check if we have a valid cached token
        if installation_id in self._installation_tokens:
            token, expires_at = self._installation_tokens[installation_id]
            if datetime.utcnow() < expires_at:
                return Github(auth=Auth.Token(token))

        # Get new installation token
        installation = self._integration.get_installation(installation_id)
        access_token = self._integration.get_access_token(installation.id)
        
        # Cache the token
        self._installation_tokens[installation_id] = (
            access_token.token,
            access_token.expires_at,
        )

        return Github(auth=Auth.Token(access_token.token))

    def _get_github(self, repo_full_name: Optional[str] = None) -> Github:
        """Get a Github instance, using installation auth if needed."""
        if self._github:
            return self._github

        if not self._integration:
            raise ValueError("No GitHub authentication configured")

        # For App auth, we need an installation ID
        # Try to get it from the repository
        if repo_full_name:
            owner = repo_full_name.split("/")[0]
            installation = self._integration.get_installation(owner)
            return self._get_github_for_installation(installation.id)

        raise ValueError(
            "Repository name required for GitHub App authentication"
        )

    @staticmethod
    def verify_webhook_signature(
        payload: bytes,
        signature: str,
        secret: Optional[str] = None,
    ) -> bool:
        """
        Verify GitHub webhook signature.

        Args:
            payload: Raw request body
            signature: X-Hub-Signature-256 header value
            secret: Webhook secret (defaults to settings)

        Returns:
            True if signature is valid
        """
        if not secret:
            secret = settings.github_webhook_secret.get_secret_value()
        
        if not secret:
            logger.warning("No webhook secret configured, skipping verification")
            return True

        if not signature.startswith("sha256="):
            return False

        expected_sig = signature[7:]  # Remove "sha256=" prefix
        computed_sig = hmac.new(
            secret.encode(),
            payload,
            hashlib.sha256,
        ).hexdigest()

        return hmac.compare_digest(expected_sig, computed_sig)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def get_pull_request(
        self,
        repo_full_name: str,
        pr_number: int,
    ) -> PullRequest:
        """
        Fetch pull request data.

        Args:
            repo_full_name: Repository in 'owner/repo' format
            pr_number: Pull request number

        Returns:
            PullRequest model with full PR data
        """
        logger.info(
            "Fetching pull request",
            repo=repo_full_name,
            pr_number=pr_number,
        )

        gh = self._get_github(repo_full_name)
        repo = gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        return self._convert_pull_request(pr, repo)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def get_pull_request_files(
        self,
        repo_full_name: str,
        pr_number: int,
    ) -> list[FileChange]:
        """
        Get list of changed files in a pull request.

        Args:
            repo_full_name: Repository in 'owner/repo' format
            pr_number: Pull request number

        Returns:
            List of FileChange models
        """
        logger.info(
            "Fetching PR files",
            repo=repo_full_name,
            pr_number=pr_number,
        )

        gh = self._get_github(repo_full_name)
        repo = gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        files = []
        for file in pr.get_files():
            files.append(
                FileChange(
                    filename=file.filename,
                    status=FileStatus(file.status),
                    additions=file.additions,
                    deletions=file.deletions,
                    changes=file.changes,
                    patch=file.patch,
                    previous_filename=file.previous_filename,
                    contents_url=file.contents_url,
                    raw_url=file.raw_url,
                    blob_url=file.blob_url,
                )
            )

        logger.info(
            "Fetched PR files",
            repo=repo_full_name,
            pr_number=pr_number,
            file_count=len(files),
        )

        return files

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def get_file_content(
        self,
        repo_full_name: str,
        file_path: str,
        ref: str = "HEAD",
    ) -> Optional[str]:
        """
        Get file content from a repository.

        Args:
            repo_full_name: Repository in 'owner/repo' format
            file_path: Path to file in repository
            ref: Git reference (branch, tag, or SHA)

        Returns:
            File content as string, or None if not found
        """
        try:
            gh = self._get_github(repo_full_name)
            repo = gh.get_repo(repo_full_name)
            content = repo.get_contents(file_path, ref=ref)
            
            if isinstance(content, list):
                # It's a directory
                return None
            
            return content.decoded_content.decode("utf-8")
        except Exception as e:
            logger.warning(
                "Failed to get file content",
                repo=repo_full_name,
                file_path=file_path,
                error=str(e),
            )
            return None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def post_review(
        self,
        repo_full_name: str,
        pr_number: int,
        review: ReviewSubmission,
        commit_sha: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Post a review to a pull request.

        Args:
            repo_full_name: Repository in 'owner/repo' format
            pr_number: Pull request number
            review: ReviewSubmission with body, event, and comments
            commit_sha: Specific commit to review (optional)

        Returns:
            GitHub API response
        """
        logger.info(
            "Posting review",
            repo=repo_full_name,
            pr_number=pr_number,
            event=review.event,
            comment_count=len(review.comments),
        )

        gh = self._get_github(repo_full_name)
        repo = gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        # Convert comments to GitHub format
        comments = []
        for comment in review.comments:
            comment_dict = {"body": comment.body}
            if comment.path:
                comment_dict["path"] = comment.path
            if comment.line:
                comment_dict["line"] = comment.line
            if comment.side:
                comment_dict["side"] = comment.side
            if comment.start_line:
                comment_dict["start_line"] = comment.start_line
            if comment.start_side:
                comment_dict["start_side"] = comment.start_side
            comments.append(comment_dict)

        # Create the review
        gh_review = pr.create_review(
            commit=pr.get_commits().reversed[0] if not commit_sha else None,
            body=review.body,
            event=review.event.value,
            comments=comments if comments else None,
        )

        logger.info(
            "Review posted successfully",
            repo=repo_full_name,
            pr_number=pr_number,
            review_id=gh_review.id,
        )

        return {
            "id": gh_review.id,
            "state": gh_review.state,
            "html_url": gh_review.html_url,
        }

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
    )
    async def post_comment(
        self,
        repo_full_name: str,
        pr_number: int,
        body: str,
    ) -> dict[str, Any]:
        """
        Post a simple comment on a pull request.

        Args:
            repo_full_name: Repository in 'owner/repo' format
            pr_number: Pull request number
            body: Comment body in markdown

        Returns:
            GitHub API response
        """
        logger.info(
            "Posting comment",
            repo=repo_full_name,
            pr_number=pr_number,
        )

        gh = self._get_github(repo_full_name)
        repo = gh.get_repo(repo_full_name)
        pr = repo.get_pull(pr_number)

        comment = pr.create_issue_comment(body)

        return {
            "id": comment.id,
            "html_url": comment.html_url,
        }

    def _convert_pull_request(
        self,
        pr: GHPullRequest,
        repo: GHRepository,
    ) -> PullRequest:
        """Convert PyGithub PullRequest to our model."""
        return PullRequest(
            id=pr.id,
            number=pr.number,
            title=pr.title,
            body=pr.body,
            state=pr.state,
            html_url=pr.html_url,
            diff_url=pr.diff_url,
            patch_url=pr.patch_url,
            user=User(
                login=pr.user.login,
                id=pr.user.id,
                avatar_url=pr.user.avatar_url,
                html_url=pr.user.html_url,
                type=pr.user.type,
            ),
            head={
                "ref": pr.head.ref,
                "sha": pr.head.sha,
                "repo": pr.head.repo.full_name if pr.head.repo else None,
            },
            base={
                "ref": pr.base.ref,
                "sha": pr.base.sha,
                "repo": pr.base.repo.full_name if pr.base.repo else None,
            },
            created_at=pr.created_at,
            updated_at=pr.updated_at,
            merged_at=pr.merged_at,
            draft=pr.draft,
            mergeable=pr.mergeable,
            changed_files=pr.changed_files,
            additions=pr.additions,
            deletions=pr.deletions,
        )


# Singleton instance
_github_client: Optional[GitHubClient] = None


def get_github_client() -> GitHubClient:
    """Get or create the GitHub client singleton."""
    global _github_client
    if _github_client is None:
        _github_client = GitHubClient()
    return _github_client
