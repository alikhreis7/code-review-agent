"""
Aggregator Agent for combining and prioritizing findings from all agents.

Deduplicates findings, prioritizes by severity, and generates
an overall assessment of the pull request.
"""

import time
from typing import Any, Optional

import structlog

from src.agents.base import BaseAgent
from src.config import settings
from src.models.findings import Finding, Severity
from src.models.review import (
    AggregatedReview,
    AgentOutput,
    BugAgentOutput,
    DocsAgentOutput,
    PerformanceAgentOutput,
    ReviewAssessment,
    SecurityAgentOutput,
    StyleAgentOutput,
    TestAgentOutput,
)

logger = structlog.get_logger(__name__)


AGGREGATOR_SYSTEM_PROMPT = """You are a senior engineering lead reviewing code review findings.
Your task is to synthesize findings from multiple specialized reviewers and create a cohesive review.

Your responsibilities:
1. **Deduplicate**: Remove duplicate findings that report the same issue
2. **Prioritize**: Rank findings by severity and impact
3. **Summarize**: Create a clear, actionable summary
4. **Assess**: Determine overall review decision (approve, request changes, comment)
5. **Praise**: Identify positive aspects of the PR

Assessment criteria:
- APPROVE: No critical/high issues, code is ready to merge
- REQUEST_CHANGES: Critical or high severity issues that must be fixed
- COMMENT: Medium/low issues or suggestions, but not blocking

Be fair and constructive. Focus on actionable feedback."""


class AggregatorAgent(BaseAgent[AggregatedReview]):
    """
    Agent for combining and prioritizing findings from all agents.

    Takes outputs from all specialized agents and produces a unified
    review with deduplicated, prioritized findings.
    """

    name = "aggregator"
    description = "Combines and prioritizes findings from all agents"
    output_schema = AggregatedReview

    def __init__(self, model: Optional[str] = None):
        """
        Initialize the Aggregator Agent.

        Args:
            model: OpenAI model to use
        """
        super().__init__(model=model)

    @property
    def system_prompt(self) -> str:
        return AGGREGATOR_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[Any],  # Not used, but required by base class
        context: dict[str, Any],
    ) -> AggregatedReview:
        """
        This method is not used for the aggregator.
        Use aggregate() instead.
        """
        raise NotImplementedError("Use aggregate() method instead")

    async def aggregate(
        self,
        agent_outputs: AgentOutput,
        context: dict[str, Any],
    ) -> AggregatedReview:
        """
        Aggregate findings from all agents.

        Args:
            agent_outputs: Combined output from all agents
            context: Repository and PR context

        Returns:
            AggregatedReview with prioritized findings
        """
        start_time = time.time()

        # Collect all findings
        all_findings = self._collect_findings(agent_outputs)

        # Deduplicate
        unique_findings = self._deduplicate_findings(all_findings)

        # Categorize by severity
        critical = [f for f in unique_findings if f.severity == Severity.CRITICAL]
        high = [f for f in unique_findings if f.severity == Severity.HIGH]
        medium = [f for f in unique_findings if f.severity == Severity.MEDIUM]
        low = [f for f in unique_findings if f.severity == Severity.LOW]

        # Calculate blocking count
        blocking_count = len(critical) + len(high)

        # Determine assessment
        assessment = self._determine_assessment(
            critical, high, medium, low, context
        )

        # Generate summary using LLM
        try:
            summary, praise = await self._generate_summary(
                agent_outputs, unique_findings, context
            )
        except Exception as e:
            logger.error("Summary generation failed", error=str(e))
            summary = self._generate_fallback_summary(
                len(critical), len(high), len(medium), len(low)
            )
            praise = []

        duration_ms = (time.time() - start_time) * 1000

        logger.info(
            "Aggregation complete",
            total_findings=len(unique_findings),
            blocking=blocking_count,
            assessment=assessment.value,
            duration_ms=duration_ms,
        )

        return AggregatedReview(
            overall_assessment=assessment,
            summary=summary,
            critical_issues=critical,
            high_issues=high,
            medium_issues=medium,
            low_issues=low,
            suggestions=[],  # Could separate info-level items
            praise=praise,
            total_findings=len(unique_findings),
            blocking_count=blocking_count,
        )

    def _collect_findings(self, outputs: AgentOutput) -> list[Finding]:
        """Collect all findings from agent outputs."""
        findings = []

        # Security findings
        if outputs.security and outputs.security.findings:
            for f in outputs.security.findings:
                findings.append(
                    Finding(
                        severity=f.severity,
                        category=f"Security: {f.category}",
                        file_path=f.file_path,
                        line_number=f.line_number,
                        description=f.description,
                        fix_suggestion=f.fix_suggestion,
                        confidence=f.confidence,
                    )
                )

        # Bug findings
        if outputs.bugs and outputs.bugs.findings:
            for f in outputs.bugs.findings:
                findings.append(
                    Finding(
                        severity=f.severity,
                        category=f"Bug: {f.category}",
                        file_path=f.file_path,
                        line_number=f.line_number,
                        description=f.description,
                        fix_suggestion=f.fix_suggestion,
                        confidence=f.confidence,
                    )
                )

        # Performance findings
        if outputs.performance and outputs.performance.findings:
            for f in outputs.performance.findings:
                findings.append(
                    Finding(
                        severity=f.severity,
                        category=f"Performance: {f.category}",
                        file_path=f.file_path,
                        line_number=f.line_number,
                        description=f.description,
                        fix_suggestion=f.fix_suggestion,
                        confidence=f.confidence,
                    )
                )

        # Style issues (convert severity)
        if outputs.style and outputs.style.issues:
            for i in outputs.style.issues:
                severity = Severity.MEDIUM
                if i.severity == "error":
                    severity = Severity.HIGH
                elif i.severity == "info":
                    severity = Severity.LOW

                findings.append(
                    Finding(
                        severity=severity,
                        category=f"Style: {i.rule_id}",
                        file_path=i.file_path,
                        line_number=i.line_number,
                        description=i.message,
                        fix_suggestion=i.auto_fix or "Fix the style issue",
                        confidence=0.9,
                    )
                )

        # Documentation issues (always low/info severity)
        if outputs.docs and outputs.docs.issues:
            for i in outputs.docs.issues:
                findings.append(
                    Finding(
                        severity=Severity.LOW,
                        category=f"Docs: {i.category}",
                        file_path=i.file_path,
                        line_number=i.line_number,
                        description=i.description,
                        fix_suggestion=i.suggested_doc or "Add documentation",
                        confidence=0.9,
                    )
                )

        return findings

    def _deduplicate_findings(self, findings: list[Finding]) -> list[Finding]:
        """Remove duplicate findings."""
        seen = set()
        unique = []

        for finding in findings:
            # Create a key based on file, line, and normalized description
            key = (
                finding.file_path,
                finding.line_number,
                finding.category.split(":")[0],  # Just the category type
            )

            if key not in seen:
                seen.add(key)
                unique.append(finding)

        return unique

    def _determine_assessment(
        self,
        critical: list[Finding],
        high: list[Finding],
        medium: list[Finding],
        low: list[Finding],
        context: dict[str, Any],
    ) -> ReviewAssessment:
        """Determine the overall review assessment."""
        # Check settings
        block_on_critical = settings.block_on_critical
        block_on_high = settings.block_on_high

        if critical and block_on_critical:
            return ReviewAssessment.REQUEST_CHANGES

        if high and block_on_high:
            return ReviewAssessment.REQUEST_CHANGES

        total_issues = len(critical) + len(high) + len(medium) + len(low)

        if total_issues > settings.auto_approve_max_issues:
            if critical or high:
                return ReviewAssessment.REQUEST_CHANGES
            return ReviewAssessment.COMMENT

        return ReviewAssessment.APPROVE

    async def _generate_summary(
        self,
        outputs: AgentOutput,
        findings: list[Finding],
        context: dict[str, Any],
    ) -> tuple[str, list[str]]:
        """Generate a summary and identify praise-worthy aspects."""
        # Build a condensed view of findings
        findings_summary = []
        for f in findings[:20]:  # Limit for prompt size
            findings_summary.append(
                f"- [{f.severity.value}] {f.category}: {f.description[:100]}"
            )

        prompt = f"""Based on these code review findings, generate:
1. A 2-3 sentence summary of the review
2. A list of positive aspects (good practices observed)

Findings:
{chr(10).join(findings_summary) if findings_summary else "No significant issues found."}

Context:
- Repository: {context.get('repo', 'unknown')}
- Files changed: {context.get('files_changed', 0)}
- Lines changed: {context.get('lines_changed', 0)}

Return as JSON:
{{
    "summary": "2-3 sentence summary",
    "praise": ["list", "of", "positive", "aspects"]
}}

Be constructive and balanced. If no issues, acknowledge the good work."""

        try:
            result = await self.invoke_llm(prompt)
            return result.get("summary", ""), result.get("praise", [])
        except Exception:
            return self._generate_fallback_summary(
                len([f for f in findings if f.severity == Severity.CRITICAL]),
                len([f for f in findings if f.severity == Severity.HIGH]),
                len([f for f in findings if f.severity == Severity.MEDIUM]),
                len([f for f in findings if f.severity == Severity.LOW]),
            ), []

    def _generate_fallback_summary(
        self,
        critical: int,
        high: int,
        medium: int,
        low: int,
    ) -> str:
        """Generate a simple summary without LLM."""
        total = critical + high + medium + low

        if total == 0:
            return "No significant issues found. The code looks good!"

        parts = []
        if critical:
            parts.append(f"{critical} critical")
        if high:
            parts.append(f"{high} high")
        if medium:
            parts.append(f"{medium} medium")
        if low:
            parts.append(f"{low} low")

        issues_str = ", ".join(parts)
        return f"Found {total} issues ({issues_str}). Please review and address the findings."
