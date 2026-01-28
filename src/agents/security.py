"""
Security Agent for detecting security vulnerabilities.

Uses a combination of LLM analysis and static analysis tools
(Semgrep, Bandit) to identify security issues.
"""

import asyncio
import time
from typing import Any, Optional

import structlog

from src.agents.base import BaseAgent, ToolMixin
from src.config import settings
from src.models.findings import SecurityFinding, Severity
from src.models.github import FileChange
from src.models.review import SecurityAgentOutput
from src.tools.bandit import BanditRunner
from src.tools.semgrep import SemgrepRunner

logger = structlog.get_logger(__name__)


SECURITY_SYSTEM_PROMPT = """You are a senior security engineer specializing in application security and code review.
Your task is to analyze code changes for security vulnerabilities.

Focus on identifying:
1. **Injection vulnerabilities**: SQL injection, XSS, command injection, LDAP injection
2. **Authentication/Authorization flaws**: Broken authentication, improper access control
3. **Sensitive data exposure**: Hardcoded secrets, improper data handling, logging sensitive data
4. **Insecure cryptography**: Weak algorithms, improper key management
5. **Security misconfigurations**: Debug mode enabled, permissive CORS, missing security headers
6. **Insecure deserialization**: Pickle, YAML, JSON vulnerabilities
7. **Using components with known vulnerabilities**: Outdated dependencies
8. **Insufficient logging and monitoring**: Missing audit trails

For each finding, provide:
- The exact line number and code snippet
- A clear explanation of WHY this is a vulnerability
- The potential impact and attack scenario
- A specific fix with code example
- Severity based on exploitability and impact (critical, high, medium, low)
- CWE ID if applicable

Be precise and avoid false positives. Only report issues you are confident about.
Consider the context of the code when assessing severity."""


class SecurityAgent(BaseAgent[SecurityAgentOutput], ToolMixin):
    """
    Agent for detecting security vulnerabilities in code changes.

    Combines LLM-based analysis with static analysis tools for
    comprehensive security coverage.
    """

    name = "security"
    description = "Detects security vulnerabilities in code changes"
    output_schema = SecurityAgentOutput

    def __init__(
        self,
        model: Optional[str] = None,
        use_semgrep: bool = True,
        use_bandit: bool = True,
    ):
        """
        Initialize the Security Agent.

        Args:
            model: OpenAI model to use
            use_semgrep: Whether to run Semgrep
            use_bandit: Whether to run Bandit
        """
        super().__init__(model=model)
        self.use_semgrep = use_semgrep
        self.use_bandit = use_bandit

        # Initialize tool runners
        self.semgrep = SemgrepRunner() if use_semgrep else None
        self.bandit = BanditRunner() if use_bandit else None

    @property
    def system_prompt(self) -> str:
        return SECURITY_SYSTEM_PROMPT

    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> SecurityAgentOutput:
        """
        Analyze code changes for security vulnerabilities.

        Args:
            files: List of changed files
            context: Repository and PR context

        Returns:
            SecurityAgentOutput with findings
        """
        start_time = time.time()
        tools_executed = []
        all_findings: list[SecurityFinding] = []

        # Filter to relevant files
        code_files = self.filter_files_by_extension(
            files,
            {"py", "js", "ts", "jsx", "tsx", "java", "go", "rb", "php"},
        )

        if not code_files:
            logger.info("No code files to analyze for security")
            return SecurityAgentOutput(
                findings=[],
                tools_executed=[],
                scan_duration_ms=0,
            )

        # Run static analysis tools in parallel
        tool_findings = await self._run_static_analysis(code_files)
        all_findings.extend(tool_findings)
        
        if self.use_semgrep:
            tools_executed.append("semgrep")
        if self.use_bandit:
            tools_executed.append("bandit")

        # Run LLM analysis
        try:
            llm_findings = await self._run_llm_analysis(code_files, context)
            all_findings.extend(llm_findings)
            tools_executed.append("llm_analysis")
        except Exception as e:
            logger.error("LLM security analysis failed", error=str(e))

        # Deduplicate findings
        unique_findings = self._deduplicate_findings(all_findings)

        # Filter by confidence threshold
        confident_findings = [
            f for f in unique_findings
            if f.confidence >= settings.min_confidence_threshold
        ]

        duration_ms = (time.time() - start_time) * 1000

        logger.info(
            "Security analysis complete",
            total_findings=len(confident_findings),
            tools=tools_executed,
            duration_ms=duration_ms,
        )

        return SecurityAgentOutput(
            findings=confident_findings,
            tools_executed=tools_executed,
            scan_duration_ms=duration_ms,
        )

    async def _run_static_analysis(
        self,
        files: list[FileChange],
    ) -> list[SecurityFinding]:
        """Run static analysis tools on the changed files."""
        findings = []
        tasks = []

        # Get Python files for Bandit
        python_files = [f for f in files if f.extension == "py"]

        # Run Semgrep on all files
        if self.semgrep:
            for file in files:
                if file.patch:
                    # Extract the added code
                    added_lines = self._extract_added_code(file.patch)
                    if added_lines:
                        tasks.append(
                            self.semgrep.scan_code(added_lines, file.filename)
                        )

        # Run Bandit on Python files
        if self.bandit and python_files:
            for file in python_files:
                if file.patch:
                    added_lines = self._extract_added_code(file.patch)
                    if added_lines:
                        tasks.append(
                            self.bandit.scan_code(added_lines, file.filename)
                        )

        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for result in results:
                if isinstance(result, list):
                    findings.extend(result)
                elif isinstance(result, Exception):
                    logger.warning("Static analysis task failed", error=str(result))

        return findings

    async def _run_llm_analysis(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> list[SecurityFinding]:
        """Run LLM-based security analysis."""
        # Format files for prompt
        files_content = self.format_files_for_prompt(files)

        # Build context string
        context_str = f"""
Repository: {context.get('repo', 'unknown')}
Primary Language: {context.get('language', 'unknown')}
Framework: {context.get('framework', 'unknown')}
"""

        # Build prompt
        prompt = f"""Analyze the following code changes for security vulnerabilities.

{files_content}

Return your findings as a JSON object with this structure:
{{
    "findings": [
        {{
            "severity": "critical|high|medium|low",
            "category": "string (e.g., SQL Injection, XSS)",
            "file_path": "string",
            "line_number": number,
            "code_snippet": "string",
            "description": "string",
            "fix_suggestion": "string",
            "cwe_id": "string or null",
            "confidence": number between 0 and 1
        }}
    ],
    "tools_executed": ["llm_analysis"],
    "scan_duration_ms": 0
}}

Only report findings you are confident about. Include code examples in fix suggestions."""

        try:
            result = await self.invoke_llm(prompt, context_str)
            
            findings = []
            for f in result.get("findings", []):
                try:
                    finding = SecurityFinding(
                        severity=Severity(f.get("severity", "medium")),
                        category=f.get("category", "Unknown"),
                        file_path=f.get("file_path", ""),
                        line_number=f.get("line_number", 1),
                        code_snippet=f.get("code_snippet", ""),
                        description=f.get("description", ""),
                        fix_suggestion=f.get("fix_suggestion", ""),
                        cwe_id=f.get("cwe_id"),
                        confidence=f.get("confidence", 0.8),
                    )
                    findings.append(finding)
                except Exception as e:
                    logger.warning("Failed to parse finding", error=str(e))

            return findings

        except Exception as e:
            logger.error("LLM analysis failed", error=str(e))
            return []

    def _extract_added_code(self, patch: str) -> str:
        """Extract added lines from a patch."""
        lines = []
        for line in patch.split("\n"):
            if line.startswith("+") and not line.startswith("+++"):
                lines.append(line[1:])  # Remove the + prefix
        return "\n".join(lines)

    def _deduplicate_findings(
        self,
        findings: list[SecurityFinding],
    ) -> list[SecurityFinding]:
        """Remove duplicate findings based on file, line, and category."""
        seen = set()
        unique = []

        for finding in findings:
            key = (
                finding.file_path,
                finding.line_number,
                finding.category.lower(),
            )
            if key not in seen:
                seen.add(key)
                unique.append(finding)

        return unique
