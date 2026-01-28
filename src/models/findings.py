"""
Finding models for code review results.

These models represent the various types of issues and suggestions
that can be identified by the review agents.
"""

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    """Severity levels for findings."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Finding(BaseModel):
    """Base model for all types of findings."""

    severity: Severity
    category: str = Field(description="Category of the finding (e.g., 'SQL Injection')")
    file_path: str = Field(description="Path to the file containing the issue")
    line_number: int = Field(ge=1, description="Line number where the issue occurs")
    description: str = Field(description="Human-readable description of the issue")
    fix_suggestion: str = Field(description="Suggested fix for the issue")
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        default=0.8,
        description="Confidence score for this finding",
    )

    class Config:
        use_enum_values = True


class SecurityFinding(Finding):
    """Security vulnerability finding from the Security Agent."""

    code_snippet: str = Field(description="Code snippet containing the vulnerability")
    cwe_id: Optional[str] = Field(
        default=None,
        description="Common Weakness Enumeration ID",
    )
    owasp_category: Optional[str] = Field(
        default=None,
        description="OWASP Top 10 category if applicable",
    )
    cvss_score: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description="CVSS score if available",
    )
    references: list[str] = Field(
        default_factory=list,
        description="Reference URLs for more information",
    )


class StyleIssue(BaseModel):
    """Style/linting issue from the Style Agent."""

    severity: Literal["error", "warning", "info"] = Field(
        description="Issue severity level"
    )
    rule_id: str = Field(description="Linting rule ID (e.g., 'E501', 'no-unused-vars')")
    file_path: str = Field(description="Path to the file")
    line_number: int = Field(ge=1, description="Line number")
    column: Optional[int] = Field(default=None, description="Column number")
    message: str = Field(description="Issue description")
    fix_available: bool = Field(
        default=False,
        description="Whether an auto-fix is available",
    )
    auto_fix: Optional[str] = Field(
        default=None,
        description="The auto-fixed code if available",
    )
    rule_url: Optional[str] = Field(
        default=None,
        description="URL to rule documentation",
    )


class BugFinding(Finding):
    """Potential bug finding from the Bug Detection Agent."""

    evidence: str = Field(description="Evidence explaining why this is likely a bug")
    bug_type: str = Field(
        description="Type of bug (e.g., 'Null Reference', 'Race Condition')"
    )
    affected_code: str = Field(description="Code snippet with the potential bug")
    test_case: Optional[str] = Field(
        default=None,
        description="Suggested test case to verify the bug",
    )


class PerformanceFinding(Finding):
    """Performance issue from the Performance Agent."""

    current_code: str = Field(description="Current code with performance issue")
    optimized_code: str = Field(description="Suggested optimized code")
    estimated_impact: str = Field(
        description="Estimated performance impact (e.g., '10x slower for large inputs')"
    )
    complexity: Optional[str] = Field(
        default=None,
        description="Time/space complexity (e.g., 'O(n²)')",
    )
    benchmark_suggestion: Optional[str] = Field(
        default=None,
        description="Suggested benchmark to verify improvement",
    )


class DocIssue(BaseModel):
    """Documentation issue from the Documentation Agent."""

    severity: Literal["warning", "info"] = Field(description="Issue severity")
    category: str = Field(
        description="Category (e.g., 'Missing Docstring', 'Outdated Comment')"
    )
    file_path: str = Field(description="Path to the file")
    line_number: int = Field(ge=1, description="Line number")
    description: str = Field(description="Issue description")
    suggested_doc: Optional[str] = Field(
        default=None,
        description="Suggested documentation content",
    )
    function_name: Optional[str] = Field(
        default=None,
        description="Name of the function/class missing documentation",
    )


class TestSuggestion(BaseModel):
    """Test suggestion from the Test Coverage Agent."""

    file_path: str = Field(description="Path to the file needing tests")
    function_name: str = Field(description="Name of the function to test")
    test_type: Literal["unit", "integration", "edge_case"] = Field(
        description="Type of test suggested"
    )
    description: str = Field(description="Description of what to test")
    sample_test: str = Field(description="Generated sample test code")
    priority: Literal["high", "medium", "low"] = Field(
        description="Priority of writing this test"
    )
    uncovered_paths: list[str] = Field(
        default_factory=list,
        description="Code paths not covered by existing tests",
    )


class StyleSummary(BaseModel):
    """Summary of style issues."""

    total_issues: int = Field(default=0, description="Total number of issues")
    errors: int = Field(default=0, description="Number of errors")
    warnings: int = Field(default=0, description="Number of warnings")
    info: int = Field(default=0, description="Number of info messages")
    fixable: int = Field(default=0, description="Number of auto-fixable issues")


class DocCoverage(BaseModel):
    """Documentation coverage metrics."""

    total_functions: int = Field(default=0, description="Total functions analyzed")
    documented_functions: int = Field(default=0, description="Functions with docs")
    coverage_percentage: float = Field(
        default=0.0,
        ge=0.0,
        le=100.0,
        description="Documentation coverage percentage",
    )


class PerformanceMetrics(BaseModel):
    """Performance analysis metrics."""

    files_analyzed: int = Field(default=0, description="Number of files analyzed")
    hotspots_found: int = Field(default=0, description="Number of hotspots identified")
    estimated_improvement: Optional[str] = Field(
        default=None,
        description="Estimated performance improvement if fixes applied",
    )
