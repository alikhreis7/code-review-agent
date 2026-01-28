"""
Documentation Agent for checking documentation quality.

Analyzes code for missing or outdated documentation, including
docstrings, comments, and README updates.
"""

import time
from typing import Any, Optional

import structlog

from src.agents.base import BaseAgent
from src.models.findings import DocCoverage, DocIssue
from src.models.github import FileChange
from src.models.review import DocsAgentOutput

logger = structlog.get_logger(__name__)


DOCS_SYSTEM_PROMPT = """You are a technical writer and documentation expert.
Your task is to review code changes for documentation quality and completeness.

Focus on identifying:
1. **Missing docstrings**: Functions, classes, and modules without documentation
2. **Incomplete docstrings**: Missing parameters, return values, or exceptions
3. **Outdated comments**: Comments that don't match the code
4. **Complex code without explanation**: Non-obvious logic lacking comments
5. **Public API documentation**: Public interfaces need clear documentation
6. **Type hints**: Missing type annotations (Python)
7. **README updates**: New features/changes that need README updates
8. **Example code**: Complex APIs that could use examples
9. **Deprecation notices**: Deprecated code without migration guidance

For each issue, provide:
- The exact line number and code
- What documentation is missing or incorrect
- Suggested documentation content
- Severity (warning for public APIs, info for internal code)

Generate high-quality documentation suggestions following language conventions:
- Python: Google/NumPy docstring style
- JavaScript/TypeScript: JSDoc format
- Other languages: Standard conventions

Be constructive and provide complete documentation suggestions."""


class DocsAgent(BaseAgent[DocsAgentOutput]):
    """
    Agent for checking documentation quality.

    Analyzes code for missing, incomplete, or outdated documentation
    and suggests improvements.
    """

    name = "docs"
    description = "Checks documentation quality and suggests improvements"
    output_schema = DocsAgentOutput

    def __init__(self, model: Optional[str] = None):
        """
        Initialize the Documentation Agent.

        Args:
            model: OpenAI model to use
        """
        super().__init__(model=model)

    @property
    def system_prompt(self) -> str:
        return DOCS_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> DocsAgentOutput:
        """
        Analyze code changes for documentation issues.

        Args:
            files: List of changed files
            context: Repository and PR context

        Returns:
            DocsAgentOutput with issues and coverage
        """
        start_time = time.time()

        # Filter to code files
        code_files = self.filter_files_by_extension(
            files,
            {"py", "js", "ts", "jsx", "tsx", "java", "go", "rb", "rs"},
        )

        if not code_files:
            logger.info("No code files to analyze for documentation")
            return DocsAgentOutput(
                issues=[],
                coverage=DocCoverage(),
            )

        try:
            issues, coverage = await self._analyze_docs(code_files, context)
        except Exception as e:
            logger.error("Documentation analysis failed", error=str(e))
            return DocsAgentOutput(
                issues=[],
                coverage=DocCoverage(),
                error=str(e),
            )

        duration_ms = (time.time() - start_time) * 1000

        logger.info(
            "Documentation analysis complete",
            total_issues=len(issues),
            coverage_pct=coverage.coverage_percentage,
            duration_ms=duration_ms,
        )

        return DocsAgentOutput(
            issues=issues,
            coverage=coverage,
        )

    async def _analyze_docs(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> tuple[list[DocIssue], DocCoverage]:
        """Run LLM-based documentation analysis."""
        files_content = self.format_files_for_prompt(files)

        prompt = f"""Analyze the following code changes for documentation quality.

{files_content}

Return your findings as a JSON object with this structure:
{{
    "issues": [
        {{
            "severity": "warning|info",
            "category": "string (e.g., Missing Docstring, Outdated Comment)",
            "file_path": "string",
            "line_number": number,
            "description": "string explaining what's missing",
            "function_name": "optional function/class name",
            "suggested_doc": "complete suggested documentation"
        }}
    ],
    "coverage": {{
        "total_functions": number,
        "documented_functions": number,
        "coverage_percentage": number
    }}
}}

Documentation guidelines:
- Public functions/classes: MUST have documentation (severity: warning)
- Private/internal: SHOULD have documentation (severity: info)
- Complex logic: SHOULD have inline comments

Generate complete, high-quality documentation suggestions following these conventions:

For Python (Google style):
```python
def function_name(param1: str, param2: int) -> bool:
    \"\"\"Short description.

    Longer description if needed.

    Args:
        param1: Description of param1.
        param2: Description of param2.

    Returns:
        Description of return value.

    Raises:
        ValueError: When something is wrong.
    \"\"\"
```

For JavaScript/TypeScript (JSDoc):
```javascript
/**
 * Short description.
 * @param {{string}} param1 - Description
 * @returns {{boolean}} Description
 */
```

Focus on public APIs and complex logic."""

        try:
            result = await self.invoke_llm(prompt)

            issues = []
            for i in result.get("issues", []):
                try:
                    issue = DocIssue(
                        severity=i.get("severity", "info"),
                        category=i.get("category", "Documentation"),
                        file_path=i.get("file_path", ""),
                        line_number=i.get("line_number", 1),
                        description=i.get("description", ""),
                        function_name=i.get("function_name"),
                        suggested_doc=i.get("suggested_doc"),
                    )
                    issues.append(issue)
                except Exception as e:
                    logger.warning("Failed to parse doc issue", error=str(e))

            coverage_data = result.get("coverage", {})
            coverage = DocCoverage(
                total_functions=coverage_data.get("total_functions", 0),
                documented_functions=coverage_data.get("documented_functions", 0),
                coverage_percentage=coverage_data.get("coverage_percentage", 0.0),
            )

            return issues, coverage

        except Exception as e:
            logger.error("Documentation analysis LLM call failed", error=str(e))
            return [], DocCoverage()
