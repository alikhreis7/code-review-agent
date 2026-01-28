"""
GitHub service for high-level GitHub operations.

Provides a clean interface for interacting with GitHub repositories
and pull requests.
"""

from typing import Any, Optional

import structlog

from src.config import settings
from src.models.github import (
    FileChange,
    PullRequest,
    ReviewComment,
    ReviewEvent,
    ReviewSubmission,
)
from src.tools.github import GitHubClient, get_github_client

logger = structlog.get_logger(__name__)


class GitHubService:
    """
    High-level service for GitHub operations.

    Wraps the GitHubClient with additional business logic and
    error handling.
    """

    def __init__(self, client: Optional[GitHubClient] = None):
        """
        Initialize the GitHub service.

        Args:
            client: Optional pre-configured GitHub client
        """
        self._client = client

    @property
    def client(self) -> GitHubClient:
        """Get the GitHub client, creating if needed."""
        if self._client is None:
            self._client = get_github_client()
        return self._client

    async def get_pull_request(
        self,
        repo: str,
        pr_number: int,
    ) -> PullRequest:
        """
        Get pull request details.

        Args:
            repo: Repository in 'owner/repo' format
            pr_number: Pull request number

        Returns:
            PullRequest model
        """
        logger.info(
            "Fetching pull request",
            repo=repo,
            pr_number=pr_number,
        )
        return await self.client.get_pull_request(repo, pr_number)

    async def get_pull_request_files(
        self,
        repo: str,
        pr_number: int,
        max_files: Optional[int] = None,
    ) -> list[FileChange]:
        """
        Get files changed in a pull request.

        Args:
            repo: Repository in 'owner/repo' format
            pr_number: Pull request number
            max_files: Maximum files to return (None = no limit)

        Returns:
            List of FileChange models
        """
        files = await self.client.get_pull_request_files(repo, pr_number)

        if max_files and len(files) > max_files:
            logger.warning(
                "PR has too many files, truncating",
                repo=repo,
                pr_number=pr_number,
                total_files=len(files),
                max_files=max_files,
            )
            files = files[:max_files]

        return files

    async def get_file_content(
        self,
        repo: str,
        file_path: str,
        ref: str = "HEAD",
    ) -> Optional[str]:
        """
        Get file content from a repository.

        Args:
            repo: Repository in 'owner/repo' format
            file_path: Path to file
            ref: Git reference

        Returns:
            File content or None if not found
        """
        return await self.client.get_file_content(repo, file_path, ref)

    async def post_review(
        self,
        repo: str,
        pr_number: int,
        body: str,
        event: ReviewEvent = ReviewEvent.COMMENT,
        inline_comments: Optional[list[dict[str, Any]]] = None,
        commit_sha: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Post a review to a pull request.

        Args:
            repo: Repository in 'owner/repo' format
            pr_number: Pull request number
            body: Review body in markdown
            event: Review event (APPROVE, REQUEST_CHANGES, COMMENT)
            inline_comments: Optional list of inline comments
            commit_sha: Specific commit to review

        Returns:
            GitHub API response
        """
        # Convert inline comments to ReviewComment objects
        comments = []
        if inline_comments:
            for c in inline_comments:
                comments.append(
                    ReviewComment(
                        body=c.get("body", ""),
                        path=c.get("path"),
                        line=c.get("line"),
                        side=c.get("side", "RIGHT"),
                        start_line=c.get("start_line"),
                        start_side=c.get("start_side"),
                    )
                )

        review = ReviewSubmission(
            body=body,
            event=event,
            comments=comments,
        )

        logger.info(
            "Posting review",
            repo=repo,
            pr_number=pr_number,
            event=event.value,
            inline_comments=len(comments),
        )

        return await self.client.post_review(
            repo, pr_number, review, commit_sha
        )

    async def post_comment(
        self,
        repo: str,
        pr_number: int,
        body: str,
    ) -> dict[str, Any]:
        """
        Post a simple comment on a pull request.

        Args:
            repo: Repository in 'owner/repo' format
            pr_number: Pull request number
            body: Comment body

        Returns:
            GitHub API response
        """
        logger.info(
            "Posting comment",
            repo=repo,
            pr_number=pr_number,
        )
        return await self.client.post_comment(repo, pr_number, body)

    async def get_repository_context(
        self,
        repo: str,
        pr_number: int,
    ) -> dict[str, Any]:
        """
        Get context information for a repository and PR.

        Gathers useful context for the review agents.

        Args:
            repo: Repository in 'owner/repo' format
            pr_number: Pull request number

        Returns:
            Context dictionary
        """
        pr = await self.get_pull_request(repo, pr_number)
        files = await self.get_pull_request_files(repo, pr_number)

        # Determine primary language from file extensions
        extensions = {}
        for f in files:
            ext = f.extension
            if ext:
                extensions[ext] = extensions.get(ext, 0) + 1

        primary_language = "unknown"
        if extensions:
            primary_language = max(extensions, key=extensions.get)
            language_map = {
                "py": "python",
                "js": "javascript",
                "ts": "typescript",
                "java": "java",
                "go": "go",
                "rb": "ruby",
                "rs": "rust",
            }
            primary_language = language_map.get(primary_language, primary_language)

        # Try to detect framework from common files
        framework = await self._detect_framework(repo, pr.head_sha)

        return {
            "repo": repo,
            "pr_number": pr_number,
            "pr_title": pr.title,
            "pr_body": pr.body,
            "author": pr.user.login,
            "base_branch": pr.base_branch,
            "head_branch": pr.head_branch,
            "language": primary_language,
            "framework": framework,
            "files_changed": len(files),
            "lines_changed": pr.additions + pr.deletions,
        }

    async def _detect_framework(
        self,
        repo: str,
        ref: str,
    ) -> str:
        """Detect the framework used in the repository."""
        # Check for common framework indicators
        framework_files = {
            "requirements.txt": "python",
            "pyproject.toml": "python",
            "package.json": "javascript",
            "Cargo.toml": "rust",
            "go.mod": "go",
            "pom.xml": "java",
            "build.gradle": "java",
        }

        for file, _ in framework_files.items():
            content = await self.get_file_content(repo, file, ref)
            if content:
                # Check for specific frameworks
                if file == "requirements.txt" or file == "pyproject.toml":
                    if "django" in content.lower():
                        return "django"
                    if "flask" in content.lower():
                        return "flask"
                    if "fastapi" in content.lower():
                        return "fastapi"
                elif file == "package.json":
                    if "react" in content.lower():
                        return "react"
                    if "vue" in content.lower():
                        return "vue"
                    if "angular" in content.lower():
                        return "angular"
                    if "next" in content.lower():
                        return "nextjs"
                    if "express" in content.lower():
                        return "express"

        return "unknown"


# Singleton instance
_github_service: Optional[GitHubService] = None


def get_github_service() -> GitHubService:
    """Get or create the GitHub service singleton."""
    global _github_service
    if _github_service is None:
        _github_service = GitHubService()
    return _github_service
