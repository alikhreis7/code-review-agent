"""
Performance Agent for identifying performance issues and optimization opportunities.

Analyzes code for algorithmic complexity, database queries, memory usage,
and other performance-related concerns.
"""

import time
from typing import Any, Optional

import structlog

from src.agents.base import BaseAgent
from src.config import settings
from src.models.findings import PerformanceFinding, PerformanceMetrics, Severity
from src.models.github import FileChange
from src.models.review import PerformanceAgentOutput

logger = structlog.get_logger(__name__)


PERFORMANCE_SYSTEM_PROMPT = """You are a senior performance engineer specializing in code optimization.
Your task is to identify performance issues and optimization opportunities in code changes.

Focus on identifying:
1. **Algorithmic complexity**: O(n²) loops, inefficient sorting, excessive recursion
2. **Database issues**: N+1 queries, missing indexes, large result sets, unnecessary joins
3. **Memory issues**: Memory leaks, large object allocation, excessive copying
4. **I/O bottlenecks**: Blocking calls, missing caching, repeated file/network operations
5. **Async/concurrency**: Blocking in async code, missing parallelization opportunities
6. **Data structure choices**: Wrong collection types, inefficient lookups
7. **String operations**: Excessive concatenation, regex in loops
8. **Caching opportunities**: Repeated expensive computations, missing memoization
9. **Lazy loading**: Eager loading when lazy would be better (and vice versa)
10. **Resource pooling**: Missing connection pooling, object pooling

For each finding, provide:
- The exact line number and code
- Current complexity/performance characteristics
- The performance impact (e.g., "O(n²) becomes noticeable at 1000+ items")
- Optimized code with explanation
- Estimated improvement

Be specific about performance characteristics and impacts."""


class PerformanceAgent(BaseAgent[PerformanceAgentOutput]):
    """
    Agent for identifying performance issues and optimizations.

    Analyzes code for algorithmic complexity, database patterns,
    memory usage, and other performance concerns.
    """

    name = "performance"
    description = "Identifies performance issues and optimization opportunities"
    output_schema = PerformanceAgentOutput

    def __init__(self, model: Optional[str] = None):
        """
        Initialize the Performance Agent.

        Args:
            model: OpenAI model to use
        """
        super().__init__(model=model)

    @property
    def system_prompt(self) -> str:
        return PERFORMANCE_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> PerformanceAgentOutput:
        """
        Analyze code changes for performance issues.

        Args:
            files: List of changed files
            context: Repository and PR context

        Returns:
            PerformanceAgentOutput with findings
        """
        start_time = time.time()

        # Filter to code files
        code_files = self.filter_files_by_extension(
            files,
            {"py", "js", "ts", "jsx", "tsx", "java", "go", "rb", "rs", "cpp", "c"},
        )

        if not code_files:
            logger.info("No code files to analyze for performance")
            return PerformanceAgentOutput(
                findings=[],
                metrics=PerformanceMetrics(),
            )

        try:
            findings = await self._analyze_performance(code_files, context)
        except Exception as e:
            logger.error("Performance analysis failed", error=str(e))
            return PerformanceAgentOutput(
                findings=[],
                metrics=PerformanceMetrics(files_analyzed=len(code_files)),
                error=str(e),
            )

        # Filter by confidence
        confident_findings = [
            f for f in findings
            if f.confidence >= settings.min_confidence_threshold
        ]

        duration_ms = (time.time() - start_time) * 1000

        metrics = PerformanceMetrics(
            files_analyzed=len(code_files),
            hotspots_found=len(confident_findings),
            estimated_improvement=self._estimate_improvement(confident_findings),
        )

        logger.info(
            "Performance analysis complete",
            total_findings=len(confident_findings),
            duration_ms=duration_ms,
        )

        return PerformanceAgentOutput(
            findings=confident_findings,
            metrics=metrics,
        )

    async def _analyze_performance(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> list[PerformanceFinding]:
        """Run LLM-based performance analysis."""
        files_content = self.format_files_for_prompt(files)

        context_str = f"""
Repository: {context.get('repo', 'unknown')}
Primary Language: {context.get('language', 'unknown')}
Framework: {context.get('framework', 'unknown')}
Expected Scale: {context.get('scale', 'unknown')}
"""

        prompt = f"""Analyze the following code changes for performance issues and optimization opportunities.

{files_content}

Return your findings as a JSON object with this structure:
{{
    "findings": [
        {{
            "severity": "critical|high|medium|low",
            "category": "string (e.g., N+1 Query, O(n²) Loop)",
            "file_path": "string",
            "line_number": number,
            "description": "string explaining the issue",
            "current_code": "the problematic code",
            "optimized_code": "the optimized version",
            "estimated_impact": "string (e.g., 10x slower for large inputs)",
            "complexity": "string (e.g., O(n²) → O(n log n))",
            "benchmark_suggestion": "optional benchmark to verify",
            "fix_suggestion": "string explaining the fix",
            "confidence": number between 0 and 1
        }}
    ],
    "metrics": {{
        "files_analyzed": number,
        "hotspots_found": number,
        "estimated_improvement": "string or null"
    }}
}}

For each finding:
1. Clearly explain the current complexity/performance
2. Provide working optimized code
3. Estimate the impact at different scales
4. Consider the realistic context (don't over-optimize premature)

Focus on issues that would have real-world impact."""

        try:
            result = await self.invoke_llm(prompt, context_str)

            findings = []
            for f in result.get("findings", []):
                try:
                    finding = PerformanceFinding(
                        severity=Severity(f.get("severity", "medium")),
                        category=f.get("category", "Performance"),
                        file_path=f.get("file_path", ""),
                        line_number=f.get("line_number", 1),
                        description=f.get("description", ""),
                        current_code=f.get("current_code", ""),
                        optimized_code=f.get("optimized_code", ""),
                        estimated_impact=f.get("estimated_impact", ""),
                        complexity=f.get("complexity"),
                        benchmark_suggestion=f.get("benchmark_suggestion"),
                        fix_suggestion=f.get("fix_suggestion", ""),
                        confidence=f.get("confidence", 0.8),
                    )
                    findings.append(finding)
                except Exception as e:
                    logger.warning(
                        "Failed to parse performance finding",
                        error=str(e),
                    )

            return findings

        except Exception as e:
            logger.error("Performance analysis LLM call failed", error=str(e))
            return []

    def _estimate_improvement(
        self,
        findings: list[PerformanceFinding],
    ) -> Optional[str]:
        """Estimate overall improvement from findings."""
        if not findings:
            return None

        critical = sum(1 for f in findings if f.severity == Severity.CRITICAL)
        high = sum(1 for f in findings if f.severity == Severity.HIGH)

        if critical > 0:
            return f"Significant improvement possible ({critical} critical issues)"
        elif high > 0:
            return f"Moderate improvement possible ({high} high-priority issues)"
        else:
            return "Minor optimizations available"
