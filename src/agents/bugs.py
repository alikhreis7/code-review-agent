"""
Bug Detection Agent for identifying potential bugs and logic errors.

Uses LLM analysis to identify common bug patterns, edge cases,
and potential runtime errors.
"""

import time
from typing import Any, Optional

import structlog

from src.agents.base import BaseAgent
from src.config import settings
from src.models.findings import BugFinding, Severity
from src.models.github import FileChange
from src.models.review import BugAgentOutput

logger = structlog.get_logger(__name__)


BUG_SYSTEM_PROMPT = """You are a senior software engineer specializing in bug detection and code analysis.
Your task is to identify potential bugs, logic errors, and edge cases in code changes.

Focus on identifying:
1. **Null/undefined handling**: Missing null checks, potential NullPointerException
2. **Off-by-one errors**: Array bounds, loop conditions, range issues
3. **Race conditions**: Concurrent access issues, shared state problems
4. **Error handling**: Unhandled exceptions, improper error propagation
5. **Type errors**: Type mismatches, implicit conversions, wrong types
6. **Logic errors**: Incorrect conditions, wrong operators, inverted logic
7. **Resource leaks**: Unclosed files, connections, memory leaks
8. **Edge cases**: Empty inputs, boundary conditions, special values
9. **API misuse**: Incorrect function usage, wrong parameters
10. **State management**: Incorrect state transitions, stale data

For each finding, provide:
- The exact line number and problematic code
- A clear explanation of WHY this is a bug
- Evidence supporting your conclusion
- The specific scenario where this would fail
- A fix with code example
- Severity based on likelihood and impact

Be precise and explain your reasoning. Only report bugs you are confident about."""


class BugAgent(BaseAgent[BugAgentOutput]):
    """
    Agent for detecting potential bugs and logic errors.

    Analyzes code for common bug patterns, edge cases, and
    potential runtime errors using LLM-based analysis.
    """

    name = "bug"
    description = "Identifies potential bugs and logic errors"
    output_schema = BugAgentOutput

    def __init__(self, model: Optional[str] = None):
        """
        Initialize the Bug Detection Agent.

        Args:
            model: OpenAI model to use
        """
        super().__init__(model=model)

    @property
    def system_prompt(self) -> str:
        return BUG_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> BugAgentOutput:
        """
        Analyze code changes for potential bugs.

        Args:
            files: List of changed files
            context: Repository and PR context

        Returns:
            BugAgentOutput with findings
        """
        start_time = time.time()

        # Filter to code files
        code_files = self.filter_files_by_extension(
            files,
            {"py", "js", "ts", "jsx", "tsx", "java", "go", "rb", "rs", "cpp", "c"},
        )

        if not code_files:
            logger.info("No code files to analyze for bugs")
            return BugAgentOutput(
                findings=[],
                patterns_analyzed=[],
            )

        # Analyze patterns
        patterns_analyzed = [
            "null_checks",
            "bounds_checking",
            "error_handling",
            "type_safety",
            "logic_errors",
            "resource_management",
            "edge_cases",
            "concurrency",
        ]

        try:
            findings = await self._analyze_for_bugs(code_files, context)
        except Exception as e:
            logger.error("Bug analysis failed", error=str(e))
            return BugAgentOutput(
                findings=[],
                patterns_analyzed=patterns_analyzed,
                error=str(e),
            )

        # Filter by confidence
        confident_findings = [
            f for f in findings
            if f.confidence >= settings.min_confidence_threshold
        ]

        duration_ms = (time.time() - start_time) * 1000

        logger.info(
            "Bug analysis complete",
            total_findings=len(confident_findings),
            duration_ms=duration_ms,
        )

        return BugAgentOutput(
            findings=confident_findings,
            patterns_analyzed=patterns_analyzed,
        )

    async def _analyze_for_bugs(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> list[BugFinding]:
        """Run LLM-based bug analysis."""
        files_content = self.format_files_for_prompt(files)

        context_str = f"""
Repository: {context.get('repo', 'unknown')}
Primary Language: {context.get('language', 'unknown')}
"""

        prompt = f"""Analyze the following code changes for potential bugs and logic errors.

{files_content}

Return your findings as a JSON object with this structure:
{{
    "findings": [
        {{
            "severity": "critical|high|medium|low",
            "category": "string (e.g., Null Reference, Off-by-One)",
            "file_path": "string",
            "line_number": number,
            "description": "string explaining the bug",
            "evidence": "string explaining why this is a bug",
            "affected_code": "the problematic code snippet",
            "fix_suggestion": "string with fix and code example",
            "bug_type": "string (specific bug type)",
            "test_case": "optional test case to verify the bug",
            "confidence": number between 0 and 1
        }}
    ],
    "patterns_analyzed": ["null_checks", "bounds_checking", ...]
}}

For each potential bug:
1. Explain the exact scenario where it would fail
2. Provide concrete evidence (e.g., "if input is empty, line 45 will throw")
3. Suggest a test case that would catch the bug
4. Rate your confidence based on how certain you are

Only report bugs you are confident about. Avoid false positives."""

        try:
            result = await self.invoke_llm(prompt, context_str)

            findings = []
            for f in result.get("findings", []):
                try:
                    finding = BugFinding(
                        severity=Severity(f.get("severity", "medium")),
                        category=f.get("category", "Unknown"),
                        file_path=f.get("file_path", ""),
                        line_number=f.get("line_number", 1),
                        description=f.get("description", ""),
                        evidence=f.get("evidence", ""),
                        affected_code=f.get("affected_code", ""),
                        fix_suggestion=f.get("fix_suggestion", ""),
                        bug_type=f.get("bug_type", f.get("category", "Unknown")),
                        test_case=f.get("test_case"),
                        confidence=f.get("confidence", 0.8),
                    )
                    findings.append(finding)
                except Exception as e:
                    logger.warning("Failed to parse bug finding", error=str(e))

            return findings

        except Exception as e:
            logger.error("Bug detection LLM call failed", error=str(e))
            return []
