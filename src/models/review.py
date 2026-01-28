"""
Review models for the Code Review Agent system.

These models represent the review process, including requests, results,
and aggregated outputs from all agents.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Literal, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from src.models.findings import (
    BugFinding,
    DocCoverage,
    DocIssue,
    Finding,
    PerformanceFinding,
    PerformanceMetrics,
    SecurityFinding,
    StyleIssue,
    StyleSummary,
    TestSuggestion,
)


class ReviewStatus(str, Enum):
    """Status of a review job."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ReviewAssessment(str, Enum):
    """Overall assessment for a PR review."""

    APPROVE = "approve"
    REQUEST_CHANGES = "request_changes"
    COMMENT = "comment"


# =============================================================================
# Agent Output Models
# =============================================================================


class SecurityAgentOutput(BaseModel):
    """Output from the Security Agent."""

    findings: list[SecurityFinding] = Field(default_factory=list)
    tools_executed: list[str] = Field(default_factory=list)
    scan_duration_ms: float = Field(default=0.0, ge=0)
    error: Optional[str] = Field(default=None)


class StyleAgentOutput(BaseModel):
    """Output from the Style Agent."""

    issues: list[StyleIssue] = Field(default_factory=list)
    summary: StyleSummary = Field(default_factory=StyleSummary)
    tools_executed: list[str] = Field(default_factory=list)
    error: Optional[str] = Field(default=None)


class BugAgentOutput(BaseModel):
    """Output from the Bug Detection Agent."""

    findings: list[BugFinding] = Field(default_factory=list)
    patterns_analyzed: list[str] = Field(default_factory=list)
    error: Optional[str] = Field(default=None)


class PerformanceAgentOutput(BaseModel):
    """Output from the Performance Agent."""

    findings: list[PerformanceFinding] = Field(default_factory=list)
    metrics: PerformanceMetrics = Field(default_factory=PerformanceMetrics)
    error: Optional[str] = Field(default=None)


class DocsAgentOutput(BaseModel):
    """Output from the Documentation Agent."""

    issues: list[DocIssue] = Field(default_factory=list)
    coverage: DocCoverage = Field(default_factory=DocCoverage)
    error: Optional[str] = Field(default=None)


class TestAgentOutput(BaseModel):
    """Output from the Test Coverage Agent."""

    suggestions: list[TestSuggestion] = Field(default_factory=list)
    coverage_delta: float = Field(
        default=0.0,
        description="Estimated coverage change",
    )
    error: Optional[str] = Field(default=None)


class AgentOutput(BaseModel):
    """Combined output from all agents."""

    security: Optional[SecurityAgentOutput] = None
    style: Optional[StyleAgentOutput] = None
    bugs: Optional[BugAgentOutput] = None
    performance: Optional[PerformanceAgentOutput] = None
    docs: Optional[DocsAgentOutput] = None
    tests: Optional[TestAgentOutput] = None


# =============================================================================
# Aggregated Review Models
# =============================================================================


class AggregatedReview(BaseModel):
    """Aggregated review from all agents."""

    overall_assessment: ReviewAssessment = Field(
        description="Final review decision"
    )
    summary: str = Field(description="2-3 sentence summary of the review")
    critical_issues: list[Finding] = Field(
        default_factory=list,
        description="Critical severity issues",
    )
    high_issues: list[Finding] = Field(
        default_factory=list,
        description="High severity issues",
    )
    medium_issues: list[Finding] = Field(
        default_factory=list,
        description="Medium severity issues",
    )
    low_issues: list[Finding] = Field(
        default_factory=list,
        description="Low severity issues",
    )
    suggestions: list[Finding] = Field(
        default_factory=list,
        description="Improvement suggestions",
    )
    praise: list[str] = Field(
        default_factory=list,
        description="Positive aspects of the PR",
    )
    total_findings: int = Field(default=0, description="Total number of findings")
    blocking_count: int = Field(
        default=0,
        description="Number of blocking issues (critical + high)",
    )

    @property
    def has_blocking_issues(self) -> bool:
        """Check if there are any blocking issues."""
        return self.blocking_count > 0


# =============================================================================
# Review Request/Response Models
# =============================================================================


class ReviewOptions(BaseModel):
    """Options for customizing a review."""

    agents: Optional[list[str]] = Field(
        default=None,
        description="Specific agents to run (None = all enabled)",
    )
    severity_threshold: Literal["critical", "high", "medium", "low"] = Field(
        default="low",
        description="Minimum severity to report",
    )
    include_suggestions: bool = Field(
        default=True,
        description="Include improvement suggestions",
    )
    auto_fix: bool = Field(
        default=False,
        description="Apply auto-fixes where possible",
    )


class ReviewRequest(BaseModel):
    """Request to trigger a manual review."""

    repo: str = Field(description="Repository in 'owner/repo' format")
    pr_number: int = Field(ge=1, description="Pull request number")
    options: ReviewOptions = Field(default_factory=ReviewOptions)


class ReviewResult(BaseModel):
    """Complete result of a code review."""

    id: UUID = Field(default_factory=uuid4, description="Unique review ID")
    status: ReviewStatus = Field(default=ReviewStatus.PENDING)
    repo: str = Field(description="Repository name")
    pr_number: int = Field(description="Pull request number")
    commit_sha: str = Field(description="Commit SHA that was reviewed")
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = Field(default=None)
    duration_ms: Optional[float] = Field(default=None)
    agent_outputs: AgentOutput = Field(default_factory=AgentOutput)
    aggregated_review: Optional[AggregatedReview] = Field(default=None)
    formatted_comment: Optional[str] = Field(
        default=None,
        description="GitHub-formatted markdown comment",
    )
    error: Optional[str] = Field(default=None, description="Error message if failed")
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Additional metadata",
    )

    def complete(self, success: bool = True, error: Optional[str] = None) -> None:
        """Mark the review as completed."""
        self.completed_at = datetime.utcnow()
        self.duration_ms = (
            (self.completed_at - self.started_at).total_seconds() * 1000
        )
        self.status = ReviewStatus.COMPLETED if success else ReviewStatus.FAILED
        if error:
            self.error = error


# =============================================================================
# State Models for LangGraph
# =============================================================================


class ReviewState(BaseModel):
    """State object for LangGraph workflow."""

    # Input data
    repo: str
    pr_number: int
    commit_sha: str
    files: list[dict[str, Any]] = Field(default_factory=list)
    context: dict[str, Any] = Field(default_factory=dict)

    # Processing state
    current_step: str = Field(default="init")
    agents_completed: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    # Agent outputs
    security_output: Optional[SecurityAgentOutput] = None
    style_output: Optional[StyleAgentOutput] = None
    bug_output: Optional[BugAgentOutput] = None
    performance_output: Optional[PerformanceAgentOutput] = None
    docs_output: Optional[DocsAgentOutput] = None
    test_output: Optional[TestAgentOutput] = None

    # Final outputs
    aggregated_review: Optional[AggregatedReview] = None
    formatted_comment: Optional[str] = None

    class Config:
        arbitrary_types_allowed = True
