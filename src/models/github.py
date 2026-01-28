"""
GitHub data models.

These models represent GitHub entities like pull requests, repositories,
and webhook payloads.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, HttpUrl


class User(BaseModel):
    """GitHub user model."""

    login: str = Field(description="GitHub username")
    id: int = Field(description="GitHub user ID")
    avatar_url: Optional[HttpUrl] = Field(default=None, description="Avatar URL")
    html_url: Optional[HttpUrl] = Field(default=None, description="Profile URL")
    type: str = Field(default="User", description="User type (User or Bot)")


class Repository(BaseModel):
    """GitHub repository model."""

    id: int = Field(description="Repository ID")
    name: str = Field(description="Repository name")
    full_name: str = Field(description="Full repository name (owner/repo)")
    private: bool = Field(default=False, description="Whether repo is private")
    html_url: HttpUrl = Field(description="Repository URL")
    description: Optional[str] = Field(default=None, description="Repository description")
    default_branch: str = Field(default="main", description="Default branch name")
    language: Optional[str] = Field(default=None, description="Primary language")

    @property
    def owner(self) -> str:
        """Get repository owner from full name."""
        return self.full_name.split("/")[0]


class FileStatus(str, Enum):
    """File change status in a pull request."""

    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    RENAMED = "renamed"
    COPIED = "copied"
    CHANGED = "changed"
    UNCHANGED = "unchanged"


class FileChange(BaseModel):
    """Represents a changed file in a pull request."""

    filename: str = Field(description="File path relative to repo root")
    status: FileStatus = Field(description="Type of change")
    additions: int = Field(default=0, ge=0, description="Lines added")
    deletions: int = Field(default=0, ge=0, description="Lines deleted")
    changes: int = Field(default=0, ge=0, description="Total lines changed")
    patch: Optional[str] = Field(default=None, description="Unified diff patch")
    previous_filename: Optional[str] = Field(
        default=None,
        description="Previous filename if renamed",
    )
    contents_url: Optional[HttpUrl] = Field(
        default=None,
        description="URL to fetch file contents",
    )
    raw_url: Optional[HttpUrl] = Field(
        default=None,
        description="URL to raw file contents",
    )
    blob_url: Optional[HttpUrl] = Field(
        default=None,
        description="URL to file blob",
    )

    @property
    def extension(self) -> str:
        """Get file extension."""
        if "." in self.filename:
            return self.filename.rsplit(".", 1)[-1].lower()
        return ""

    @property
    def is_code_file(self) -> bool:
        """Check if this is a code file we should analyze."""
        code_extensions = {
            "py", "js", "ts", "jsx", "tsx", "java", "go", "rb", "rs",
            "c", "cpp", "h", "hpp", "cs", "php", "swift", "kt", "scala",
        }
        return self.extension in code_extensions


class PullRequestState(str, Enum):
    """Pull request state."""

    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


class PullRequest(BaseModel):
    """GitHub pull request model."""

    id: int = Field(description="Pull request ID")
    number: int = Field(description="Pull request number")
    title: str = Field(description="Pull request title")
    body: Optional[str] = Field(default=None, description="Pull request description")
    state: PullRequestState = Field(default=PullRequestState.OPEN)
    html_url: HttpUrl = Field(description="Pull request URL")
    diff_url: HttpUrl = Field(description="URL to get diff")
    patch_url: HttpUrl = Field(description="URL to get patch")
    user: User = Field(description="User who created the PR")
    head: dict[str, Any] = Field(description="Head branch info")
    base: dict[str, Any] = Field(description="Base branch info")
    created_at: datetime = Field(description="Creation timestamp")
    updated_at: datetime = Field(description="Last update timestamp")
    merged_at: Optional[datetime] = Field(default=None, description="Merge timestamp")
    draft: bool = Field(default=False, description="Whether PR is a draft")
    mergeable: Optional[bool] = Field(default=None, description="Whether PR is mergeable")
    changed_files: int = Field(default=0, ge=0, description="Number of changed files")
    additions: int = Field(default=0, ge=0, description="Total lines added")
    deletions: int = Field(default=0, ge=0, description="Total lines deleted")

    @property
    def head_sha(self) -> str:
        """Get head commit SHA."""
        return self.head.get("sha", "")

    @property
    def head_branch(self) -> str:
        """Get head branch name."""
        return self.head.get("ref", "")

    @property
    def base_branch(self) -> str:
        """Get base branch name."""
        return self.base.get("ref", "")


class WebhookAction(str, Enum):
    """Pull request webhook actions we handle."""

    OPENED = "opened"
    SYNCHRONIZE = "synchronize"
    REOPENED = "reopened"
    EDITED = "edited"
    CLOSED = "closed"


class WebhookPayload(BaseModel):
    """GitHub webhook payload for pull request events."""

    action: WebhookAction = Field(description="Webhook action type")
    number: int = Field(description="Pull request number")
    pull_request: PullRequest = Field(description="Pull request data")
    repository: Repository = Field(description="Repository data")
    sender: User = Field(description="User who triggered the event")
    installation: Optional[dict[str, Any]] = Field(
        default=None,
        description="GitHub App installation info",
    )

    @property
    def should_review(self) -> bool:
        """Check if this webhook should trigger a review."""
        return self.action in {
            WebhookAction.OPENED,
            WebhookAction.SYNCHRONIZE,
            WebhookAction.REOPENED,
        }


class ReviewComment(BaseModel):
    """GitHub review comment model."""

    body: str = Field(description="Comment body in markdown")
    path: Optional[str] = Field(default=None, description="File path for inline comment")
    line: Optional[int] = Field(default=None, description="Line number for inline comment")
    side: Optional[str] = Field(default="RIGHT", description="Side of the diff")
    start_line: Optional[int] = Field(
        default=None,
        description="Start line for multi-line comment",
    )
    start_side: Optional[str] = Field(
        default=None,
        description="Start side for multi-line comment",
    )


class ReviewEvent(str, Enum):
    """GitHub review event types."""

    APPROVE = "APPROVE"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    COMMENT = "COMMENT"


class ReviewSubmission(BaseModel):
    """Model for submitting a review to GitHub."""

    body: str = Field(description="Review summary in markdown")
    event: ReviewEvent = Field(description="Review decision")
    comments: list[ReviewComment] = Field(
        default_factory=list,
        description="Inline comments",
    )
