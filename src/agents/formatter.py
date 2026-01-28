"""
Formatter Agent for creating GitHub-flavored markdown output.

Transforms aggregated review findings into well-formatted GitHub
comments with collapsible sections, code suggestions, and emojis.
"""

from typing import Optional

import structlog

from src.models.findings import Finding, Severity
from src.models.review import AggregatedReview, AgentOutput, ReviewAssessment

logger = structlog.get_logger(__name__)


# Severity emojis
SEVERITY_EMOJI = {
    Severity.CRITICAL: "🔴",
    Severity.HIGH: "🟠",
    Severity.MEDIUM: "🟡",
    Severity.LOW: "🔵",
    Severity.INFO: "ℹ️",
}

# Assessment emojis
ASSESSMENT_EMOJI = {
    ReviewAssessment.APPROVE: "✅",
    ReviewAssessment.REQUEST_CHANGES: "❌",
    ReviewAssessment.COMMENT: "💬",
}


class FormatterAgent:
    """
    Agent for formatting review output as GitHub markdown.

    Creates well-structured, readable comments with:
    - Summary section with metrics
    - Collapsible sections by severity
    - Inline code suggestions
    - Emoji indicators
    """

    name = "formatter"
    description = "Formats review output for GitHub"

    def format(
        self,
        review: AggregatedReview,
        agent_outputs: Optional[AgentOutput] = None,
    ) -> str:
        """
        Format the aggregated review as GitHub markdown.

        Args:
            review: Aggregated review findings
            agent_outputs: Optional raw agent outputs for additional details

        Returns:
            GitHub-flavored markdown string
        """
        sections = []

        # Header
        sections.append(self._format_header(review))

        # Summary
        sections.append(self._format_summary(review))

        # Findings by severity
        if review.critical_issues:
            sections.append(
                self._format_severity_section(
                    "Critical Issues", Severity.CRITICAL, review.critical_issues
                )
            )

        if review.high_issues:
            sections.append(
                self._format_severity_section(
                    "High Priority Issues", Severity.HIGH, review.high_issues
                )
            )

        if review.medium_issues:
            sections.append(
                self._format_severity_section(
                    "Medium Priority Issues", Severity.MEDIUM, review.medium_issues
                )
            )

        if review.low_issues:
            sections.append(
                self._format_severity_section(
                    "Low Priority Issues", Severity.LOW, review.low_issues
                )
            )

        # Praise section
        if review.praise:
            sections.append(self._format_praise(review.praise))

        # Footer
        sections.append(self._format_footer())

        return "\n\n".join(sections)

    def _format_header(self, review: AggregatedReview) -> str:
        """Format the review header."""
        emoji = ASSESSMENT_EMOJI.get(review.overall_assessment, "🤖")
        return f"## {emoji} Automated Code Review"

    def _format_summary(self, review: AggregatedReview) -> str:
        """Format the summary section."""
        lines = ["### Summary", ""]
        lines.append(review.summary)
        lines.append("")

        # Metrics table
        lines.append("| Severity | Count |")
        lines.append("|----------|-------|")

        if review.critical_issues:
            lines.append(f"| 🔴 Critical | {len(review.critical_issues)} |")
        if review.high_issues:
            lines.append(f"| 🟠 High | {len(review.high_issues)} |")
        if review.medium_issues:
            lines.append(f"| 🟡 Medium | {len(review.medium_issues)} |")
        if review.low_issues:
            lines.append(f"| 🔵 Low | {len(review.low_issues)} |")

        if review.total_findings == 0:
            lines.append("| ✨ | No issues found! |")

        lines.append(f"| **Total** | **{review.total_findings}** |")

        return "\n".join(lines)

    def _format_severity_section(
        self,
        title: str,
        severity: Severity,
        findings: list[Finding],
    ) -> str:
        """Format a section for a specific severity level."""
        emoji = SEVERITY_EMOJI.get(severity, "•")
        lines = [f"### {emoji} {title}"]

        for i, finding in enumerate(findings, 1):
            lines.append("")
            lines.append(
                self._format_finding(finding, severity, index=i)
            )

        return "\n".join(lines)

    def _format_finding(
        self,
        finding: Finding,
        severity: Severity,
        index: int,
    ) -> str:
        """Format a single finding as a collapsible section."""
        emoji = SEVERITY_EMOJI.get(severity, "•")

        # Create collapsible section
        lines = [
            f"<details>",
            f"<summary>{emoji} <strong>{finding.category}</strong> in <code>{finding.file_path}</code></summary>",
            "",
            f"**Location:** `{finding.file_path}:{finding.line_number}`",
            "",
            "**Issue:**",
            finding.description,
            "",
        ]

        # Add fix suggestion
        if finding.fix_suggestion:
            lines.extend([
                "**Suggested Fix:**",
                "",
            ])

            # Check if fix contains code
            if "```" in finding.fix_suggestion:
                lines.append(finding.fix_suggestion)
            else:
                # Wrap in code block if it looks like code
                if any(c in finding.fix_suggestion for c in ["()", "=", "{", "def ", "function "]):
                    lines.append("```")
                    lines.append(finding.fix_suggestion)
                    lines.append("```")
                else:
                    lines.append(finding.fix_suggestion)

        lines.extend([
            "",
            "</details>",
        ])

        return "\n".join(lines)

    def _format_praise(self, praise_items: list[str]) -> str:
        """Format the praise section."""
        lines = ["### ✅ What's Good", ""]

        for item in praise_items:
            lines.append(f"- {item}")

        return "\n".join(lines)

    def _format_footer(self) -> str:
        """Format the footer."""
        return (
            "---\n"
            "*This review was generated automatically by Code Review Agent. "
            "Please verify all suggestions before applying.*"
        )

    def format_inline_comment(
        self,
        finding: Finding,
        include_suggestion: bool = True,
    ) -> str:
        """
        Format a finding as an inline comment.

        Args:
            finding: The finding to format
            include_suggestion: Whether to include GitHub suggestion syntax

        Returns:
            Markdown string for inline comment
        """
        emoji = SEVERITY_EMOJI.get(finding.severity, "•")

        lines = [
            f"{emoji} **{finding.category}**",
            "",
            finding.description,
        ]

        if include_suggestion and finding.fix_suggestion:
            # Use GitHub's suggestion syntax if the fix looks like code
            if self._looks_like_code(finding.fix_suggestion):
                lines.extend([
                    "",
                    "```suggestion",
                    finding.fix_suggestion,
                    "```",
                ])
            else:
                lines.extend([
                    "",
                    f"**Suggestion:** {finding.fix_suggestion}",
                ])

        return "\n".join(lines)

    def _looks_like_code(self, text: str) -> bool:
        """Check if text looks like code."""
        code_indicators = [
            "def ", "function ", "class ", "const ", "let ", "var ",
            "import ", "from ", "return ", "if ", "for ", "while ",
            "()", "[]", "{}", "=>", "->", "::", "==", "!=",
        ]
        return any(indicator in text for indicator in code_indicators)

    def format_summary_comment(
        self,
        review: AggregatedReview,
        repo: str,
        pr_number: int,
    ) -> str:
        """
        Format a summary comment for the PR.

        Args:
            review: Aggregated review
            repo: Repository name
            pr_number: Pull request number

        Returns:
            Markdown summary comment
        """
        emoji = ASSESSMENT_EMOJI.get(review.overall_assessment, "🤖")
        status = review.overall_assessment.value.replace("_", " ").title()

        lines = [
            f"## {emoji} Code Review: {status}",
            "",
            review.summary,
            "",
            f"**Total Issues:** {review.total_findings}",
        ]

        if review.blocking_count > 0:
            lines.append(
                f"**Blocking Issues:** {review.blocking_count} "
                "(must be resolved before merge)"
            )

        if review.praise:
            lines.extend([
                "",
                "**Highlights:**",
            ])
            for p in review.praise[:3]:  # Top 3 praise items
                lines.append(f"- {p}")

        return "\n".join(lines)
