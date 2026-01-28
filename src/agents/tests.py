"""
Test Coverage Agent for analyzing test coverage and suggesting tests.

Analyzes code changes to identify untested code paths and suggest
appropriate test cases.
"""

import time
from typing import Any, Literal, Optional

import structlog

from src.agents.base import BaseAgent
from src.models.findings import TestSuggestion
from src.models.github import FileChange
from src.models.review import TestAgentOutput

logger = structlog.get_logger(__name__)


TEST_SYSTEM_PROMPT = """You are a senior QA engineer and testing expert.
Your task is to analyze code changes and suggest appropriate test cases.

Focus on:
1. **Unit tests**: Test individual functions/methods in isolation
2. **Integration tests**: Test component interactions
3. **Edge cases**: Boundary conditions, empty inputs, null values
4. **Error cases**: Exception handling, invalid inputs
5. **Happy path**: Normal expected behavior
6. **Regression tests**: Tests for bug fixes

For each suggestion, provide:
- The function/code that needs testing
- Type of test (unit, integration, edge_case)
- Clear description of what to test
- Complete, runnable test code example
- Priority based on code criticality

Generate test code following these conventions:

Python (pytest):
```python
import pytest
from module import function_to_test

def test_function_name_scenario():
    # Arrange
    input_data = ...
    
    # Act
    result = function_to_test(input_data)
    
    # Assert
    assert result == expected
```

JavaScript/TypeScript (Jest):
```javascript
describe('FunctionName', () => {
  it('should do something when given input', () => {
    // Arrange
    const input = ...;
    
    // Act
    const result = functionToTest(input);
    
    // Assert
    expect(result).toBe(expected);
  });
});
```

Focus on tests that would catch real bugs and increase confidence in the code."""


class TestAgent(BaseAgent[TestAgentOutput]):
    """
    Agent for analyzing test coverage and suggesting tests.

    Identifies untested code paths and generates test suggestions
    with sample test code.
    """

    name = "test"
    description = "Analyzes test coverage and suggests test cases"
    output_schema = TestAgentOutput

    def __init__(self, model: Optional[str] = None):
        """
        Initialize the Test Coverage Agent.

        Args:
            model: OpenAI model to use
        """
        super().__init__(model=model)

    @property
    def system_prompt(self) -> str:
        return TEST_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> TestAgentOutput:
        """
        Analyze code changes for test coverage.

        Args:
            files: List of changed files
            context: Repository and PR context

        Returns:
            TestAgentOutput with suggestions
        """
        start_time = time.time()

        # Filter to code files (excluding test files)
        code_files = [
            f for f in files
            if f.extension in {"py", "js", "ts", "jsx", "tsx", "java", "go", "rb"}
            and not self._is_test_file(f.filename)
        ]

        if not code_files:
            logger.info("No non-test code files to analyze")
            return TestAgentOutput(
                suggestions=[],
                coverage_delta=0.0,
            )

        # Also get test files for context
        test_files = [
            f for f in files
            if self._is_test_file(f.filename)
        ]

        try:
            suggestions, coverage_delta = await self._analyze_coverage(
                code_files, test_files, context
            )
        except Exception as e:
            logger.error("Test analysis failed", error=str(e))
            return TestAgentOutput(
                suggestions=[],
                coverage_delta=0.0,
                error=str(e),
            )

        duration_ms = (time.time() - start_time) * 1000

        logger.info(
            "Test analysis complete",
            suggestions=len(suggestions),
            coverage_delta=coverage_delta,
            duration_ms=duration_ms,
        )

        return TestAgentOutput(
            suggestions=suggestions,
            coverage_delta=coverage_delta,
        )

    def _is_test_file(self, filename: str) -> bool:
        """Check if a file is a test file."""
        test_patterns = [
            "test_", "_test.", ".test.", ".spec.",
            "tests/", "test/", "__tests__/",
        ]
        filename_lower = filename.lower()
        return any(pattern in filename_lower for pattern in test_patterns)

    async def _analyze_coverage(
        self,
        code_files: list[FileChange],
        test_files: list[FileChange],
        context: dict[str, Any],
    ) -> tuple[list[TestSuggestion], float]:
        """Run LLM-based test coverage analysis."""
        # Format code files
        code_content = self.format_files_for_prompt(code_files)

        # Format test files (if any)
        test_content = ""
        if test_files:
            test_content = "\n\n## Existing Test Files:\n"
            test_content += self.format_files_for_prompt(test_files)

        prompt = f"""Analyze the following code changes and suggest test cases.

## Code Changes:
{code_content}
{test_content}

Return your findings as a JSON object with this structure:
{{
    "suggestions": [
        {{
            "file_path": "string (the source file, not test file)",
            "function_name": "string",
            "test_type": "unit|integration|edge_case",
            "description": "what this test should verify",
            "sample_test": "complete runnable test code",
            "priority": "high|medium|low",
            "uncovered_paths": ["list of code paths not covered"]
        }}
    ],
    "coverage_delta": number (estimated coverage improvement 0-100)
}}

Guidelines:
1. Prioritize critical business logic and error handling
2. Generate complete, runnable test code
3. Cover edge cases (null, empty, boundary values)
4. For bug fixes, add regression tests
5. Consider existing tests (don't duplicate)

Priority levels:
- high: Critical paths, security-related, error handling
- medium: Business logic, data transformation
- low: Simple getters/setters, trivial functions

Generate tests that would catch real bugs."""

        try:
            result = await self.invoke_llm(prompt)

            suggestions = []
            for s in result.get("suggestions", []):
                try:
                    suggestion = TestSuggestion(
                        file_path=s.get("file_path", ""),
                        function_name=s.get("function_name", ""),
                        test_type=s.get("test_type", "unit"),
                        description=s.get("description", ""),
                        sample_test=s.get("sample_test", ""),
                        priority=s.get("priority", "medium"),
                        uncovered_paths=s.get("uncovered_paths", []),
                    )
                    suggestions.append(suggestion)
                except Exception as e:
                    logger.warning("Failed to parse test suggestion", error=str(e))

            coverage_delta = result.get("coverage_delta", 0.0)

            return suggestions, coverage_delta

        except Exception as e:
            logger.error("Test analysis LLM call failed", error=str(e))
            return [], 0.0
