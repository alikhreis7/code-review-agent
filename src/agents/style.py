"""
Style Agent for enforcing coding standards and best practices.

Uses linters (Ruff, ESLint) combined with LLM analysis to identify
style issues and suggest improvements.
"""

import asyncio
import time
from typing import Any, Optional

import structlog

from src.agents.base import BaseAgent, ToolMixin
from src.config import settings
from src.models.findings import StyleIssue, StyleSummary
from src.models.github import FileChange
from src.models.review import StyleAgentOutput
from src.tools.linters import ESLintRunner, RuffRunner

logger = structlog.get_logger(__name__)


STYLE_SYSTEM_PROMPT = """You are a senior software engineer specializing in code quality and best practices.
Your task is to review code changes for style issues, readability, and maintainability.

Focus on identifying:
1. **Naming conventions**: Variable, function, and class naming
2. **Code organization**: Function length, class structure, module organization
3. **Readability**: Complex expressions, unclear logic, missing context
4. **Consistency**: Inconsistent patterns, mixed conventions
5. **Best practices**: Language-specific idioms, anti-patterns
6. **Code duplication**: Repeated code that should be refactored
7. **Type safety**: Missing type hints (Python), proper typing (TypeScript)

For each issue, provide:
- The exact line number and code
- A clear explanation of why it's an issue
- The specific fix or improvement
- Severity (error, warning, info)
- Rule ID if applicable

Be constructive and focus on issues that improve code quality.
Consider team conventions and language idioms."""


class StyleAgent(BaseAgent[StyleAgentOutput], ToolMixin):
    """
    Agent for enforcing coding standards and best practices.

    Combines linter output with LLM analysis for comprehensive
    style checking.
    """

    name = "style"
    description = "Enforces coding standards and best practices"
    output_schema = StyleAgentOutput

    def __init__(
        self,
        model: Optional[str] = None,
        use_ruff: bool = True,
        use_eslint: bool = True,
    ):
        """
        Initialize the Style Agent.

        Args:
            model: OpenAI model to use
            use_ruff: Whether to run Ruff for Python
            use_eslint: Whether to run ESLint for JS/TS
        """
        super().__init__(model=model)
        self.use_ruff = use_ruff
        self.use_eslint = use_eslint

        self.ruff = RuffRunner() if use_ruff else None
        self.eslint = ESLintRunner() if use_eslint else None

    @property
    def system_prompt(self) -> str:
        return STYLE_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> StyleAgentOutput:
        """
        Analyze code changes for style issues.

        Args:
            files: List of changed files
            context: Repository and PR context

        Returns:
            StyleAgentOutput with issues and summary
        """
        start_time = time.time()
        tools_executed = []
        all_issues: list[StyleIssue] = []
        summary = StyleSummary()

        # Separate files by language
        python_files = self.filter_files_by_extension(files, {"py"})
        js_files = self.filter_files_by_extension(
            files, {"js", "jsx", "ts", "tsx"}
        )

        # Run linters in parallel
        tasks = []

        if self.ruff and python_files:
            tasks.append(self._run_ruff(python_files))
            tools_executed.append("ruff")

        if self.eslint and js_files:
            tasks.append(self._run_eslint(js_files))
            tools_executed.append("eslint")

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, tuple):
                    issues, partial_summary = result
                    all_issues.extend(issues)
                    summary.total_issues += partial_summary.total_issues
                    summary.errors += partial_summary.errors
                    summary.warnings += partial_summary.warnings
                    summary.info += partial_summary.info
                    summary.fixable += partial_summary.fixable

        # Run LLM analysis for additional insights
        code_files = self.filter_files_by_extension(
            files,
            {"py", "js", "ts", "jsx", "tsx", "java", "go", "rb"},
        )

        if code_files:
            try:
                llm_issues = await self._run_llm_analysis(code_files, context)
                all_issues.extend(llm_issues)
                tools_executed.append("llm_analysis")
            except Exception as e:
                logger.error("LLM style analysis failed", error=str(e))

        # Update summary
        summary.total_issues = len(all_issues)
        summary.errors = sum(1 for i in all_issues if i.severity == "error")
        summary.warnings = sum(1 for i in all_issues if i.severity == "warning")
        summary.info = sum(1 for i in all_issues if i.severity == "info")
        summary.fixable = sum(1 for i in all_issues if i.fix_available)

        duration_ms = (time.time() - start_time) * 1000

        logger.info(
            "Style analysis complete",
            total_issues=len(all_issues),
            tools=tools_executed,
            duration_ms=duration_ms,
        )

        return StyleAgentOutput(
            issues=all_issues,
            summary=summary,
            tools_executed=tools_executed,
        )

    async def _run_ruff(
        self,
        files: list[FileChange],
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """Run Ruff on Python files."""
        all_issues = []
        combined_summary = StyleSummary()

        for file in files:
            if file.patch:
                code = self._extract_added_code(file.patch)
                if code.strip():
                    try:
                        issues, summary = await self.ruff.check_code(
                            code, file.filename
                        )
                        # Update file paths
                        for issue in issues:
                            issue.file_path = file.filename
                        all_issues.extend(issues)
                        combined_summary.total_issues += summary.total_issues
                        combined_summary.errors += summary.errors
                        combined_summary.warnings += summary.warnings
                        combined_summary.info += summary.info
                        combined_summary.fixable += summary.fixable
                    except Exception as e:
                        logger.warning(
                            "Ruff check failed",
                            file=file.filename,
                            error=str(e),
                        )

        return all_issues, combined_summary

    async def _run_eslint(
        self,
        files: list[FileChange],
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """Run ESLint on JavaScript/TypeScript files."""
        all_issues = []
        combined_summary = StyleSummary()

        for file in files:
            if file.patch:
                code = self._extract_added_code(file.patch)
                if code.strip():
                    try:
                        issues, summary = await self.eslint.check_code(
                            code, file.filename
                        )
                        for issue in issues:
                            issue.file_path = file.filename
                        all_issues.extend(issues)
                        combined_summary.total_issues += summary.total_issues
                        combined_summary.errors += summary.errors
                        combined_summary.warnings += summary.warnings
                        combined_summary.info += summary.info
                        combined_summary.fixable += summary.fixable
                    except Exception as e:
                        logger.warning(
                            "ESLint check failed",
                            file=file.filename,
                            error=str(e),
                        )

        return all_issues, combined_summary

    async def _run_llm_analysis(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> list[StyleIssue]:
        """Run LLM-based style analysis."""
        files_content = self.format_files_for_prompt(files)

        prompt = f"""Analyze the following code changes for style issues and best practices.

{files_content}

Return your findings as a JSON object with this structure:
{{
    "issues": [
        {{
            "severity": "error|warning|info",
            "rule_id": "string (e.g., naming-convention, code-duplication)",
            "file_path": "string",
            "line_number": number,
            "message": "string explaining the issue",
            "fix_available": boolean,
            "auto_fix": "string with fixed code or null"
        }}
    ],
    "summary": {{
        "total_issues": number,
        "errors": number,
        "warnings": number,
        "info": number,
        "fixable": number
    }},
    "tools_executed": ["llm_analysis"]
}}

Focus on:
- Naming conventions and clarity
- Code organization and structure
- Readability improvements
- Language-specific best practices
- Consistency issues

Only report meaningful issues that would improve code quality."""

        try:
            result = await self.invoke_llm(prompt)

            issues = []
            for i in result.get("issues", []):
                try:
                    issue = StyleIssue(
                        severity=i.get("severity", "warning"),
                        rule_id=i.get("rule_id", "llm-suggestion"),
                        file_path=i.get("file_path", ""),
                        line_number=i.get("line_number", 1),
                        message=i.get("message", ""),
                        fix_available=i.get("fix_available", False),
                        auto_fix=i.get("auto_fix"),
                    )
                    issues.append(issue)
                except Exception as e:
                    logger.warning("Failed to parse style issue", error=str(e))

            return issues

        except Exception as e:
            logger.error("LLM style analysis failed", error=str(e))
            return []

    def _extract_added_code(self, patch: str) -> str:
        """Extract added lines from a patch."""
        lines = []
        for line in patch.split("\n"):
            if line.startswith("+") and not line.startswith("+++"):
                lines.append(line[1:])
        return "\n".join(lines)
