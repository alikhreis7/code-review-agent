"""
Semgrep runner for security analysis.

Semgrep is a fast, open-source static analysis tool for finding bugs
and security issues in code.
"""

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Any, Optional

import structlog

from src.config import settings
from src.models.findings import SecurityFinding, Severity

logger = structlog.get_logger(__name__)


# Map Semgrep severity to our severity levels
SEVERITY_MAP = {
    "ERROR": Severity.CRITICAL,
    "WARNING": Severity.HIGH,
    "INFO": Severity.MEDIUM,
}


class SemgrepRunner:
    """
    Runner for Semgrep security analysis.

    Supports running with custom rules or Semgrep's registry rules.
    """

    def __init__(
        self,
        semgrep_path: str = "semgrep",
        config: str = "auto",
        timeout: int = 300,
    ):
        """
        Initialize the Semgrep runner.

        Args:
            semgrep_path: Path to semgrep executable
            config: Semgrep config (auto, p/security-audit, etc.)
            timeout: Timeout in seconds for semgrep execution
        """
        self.semgrep_path = semgrep_path or settings.semgrep_path
        self.config = config
        self.timeout = timeout

    async def scan_code(
        self,
        code: str,
        filename: str,
        language: Optional[str] = None,
    ) -> list[SecurityFinding]:
        """
        Scan a code snippet for security issues.

        Args:
            code: Source code to scan
            filename: Original filename (used for language detection)
            language: Override language detection

        Returns:
            List of security findings
        """
        # Create temporary file with the code
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=Path(filename).suffix,
            delete=False,
        ) as f:
            f.write(code)
            temp_path = f.name

        try:
            return await self.scan_file(temp_path, original_path=filename)
        finally:
            # Clean up temp file
            Path(temp_path).unlink(missing_ok=True)

    async def scan_file(
        self,
        file_path: str,
        original_path: Optional[str] = None,
    ) -> list[SecurityFinding]:
        """
        Scan a file for security issues.

        Args:
            file_path: Path to the file to scan
            original_path: Original file path (for reporting)

        Returns:
            List of security findings
        """
        logger.info("Running Semgrep scan", file=file_path)

        cmd = [
            self.semgrep_path,
            "--json",
            "--config", self.config,
            "--quiet",
            file_path,
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=self.timeout,
            )

            if stderr:
                logger.warning(
                    "Semgrep stderr output",
                    stderr=stderr.decode("utf-8", errors="replace"),
                )

            return self._parse_output(
                stdout.decode("utf-8"),
                original_path or file_path,
            )

        except asyncio.TimeoutError:
            logger.error("Semgrep scan timed out", file=file_path)
            return []
        except FileNotFoundError:
            logger.error(
                "Semgrep not found",
                path=self.semgrep_path,
            )
            return []
        except Exception as e:
            logger.error(
                "Semgrep scan failed",
                file=file_path,
                error=str(e),
            )
            return []

    async def scan_directory(
        self,
        directory: str,
        exclude: Optional[list[str]] = None,
    ) -> list[SecurityFinding]:
        """
        Scan a directory for security issues.

        Args:
            directory: Path to the directory to scan
            exclude: Patterns to exclude

        Returns:
            List of security findings
        """
        logger.info("Running Semgrep directory scan", directory=directory)

        cmd = [
            self.semgrep_path,
            "--json",
            "--config", self.config,
            "--quiet",
        ]

        if exclude:
            for pattern in exclude:
                cmd.extend(["--exclude", pattern])

        cmd.append(directory)

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=self.timeout,
            )

            return self._parse_output(stdout.decode("utf-8"), directory)

        except asyncio.TimeoutError:
            logger.error("Semgrep scan timed out", directory=directory)
            return []
        except Exception as e:
            logger.error(
                "Semgrep scan failed",
                directory=directory,
                error=str(e),
            )
            return []

    def _parse_output(
        self,
        output: str,
        base_path: str,
    ) -> list[SecurityFinding]:
        """Parse Semgrep JSON output into findings."""
        findings = []

        if not output.strip():
            return findings

        try:
            data = json.loads(output)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse Semgrep output", error=str(e))
            return findings

        for result in data.get("results", []):
            finding = self._convert_result(result, base_path)
            if finding:
                findings.append(finding)

        logger.info(
            "Semgrep scan complete",
            finding_count=len(findings),
        )

        return findings

    def _convert_result(
        self,
        result: dict[str, Any],
        base_path: str,
    ) -> Optional[SecurityFinding]:
        """Convert a Semgrep result to a SecurityFinding."""
        try:
            extra = result.get("extra", {})
            metadata = extra.get("metadata", {})

            # Determine severity
            severity_str = extra.get("severity", "INFO").upper()
            severity = SEVERITY_MAP.get(severity_str, Severity.MEDIUM)

            # Get CWE if available
            cwe_ids = metadata.get("cwe", [])
            cwe_id = cwe_ids[0] if cwe_ids else None

            # Get OWASP category if available
            owasp = metadata.get("owasp", [])
            owasp_category = owasp[0] if owasp else None

            # Get file path relative to base
            file_path = result.get("path", "")
            if file_path.startswith(base_path):
                file_path = file_path[len(base_path):].lstrip("/")

            return SecurityFinding(
                severity=severity,
                category=metadata.get("category", result.get("check_id", "Unknown")),
                file_path=file_path or result.get("path", "unknown"),
                line_number=result.get("start", {}).get("line", 1),
                code_snippet=extra.get("lines", ""),
                description=extra.get("message", "Security issue detected"),
                fix_suggestion=extra.get("fix", "Review and fix the security issue"),
                cwe_id=cwe_id,
                owasp_category=owasp_category,
                confidence=metadata.get("confidence", 0.8),
                references=metadata.get("references", []),
            )
        except Exception as e:
            logger.warning(
                "Failed to convert Semgrep result",
                error=str(e),
            )
            return None


# Convenience function for one-off scans
async def run_semgrep(
    code: str,
    filename: str,
    config: str = "auto",
) -> list[SecurityFinding]:
    """
    Run Semgrep on a code snippet.

    Args:
        code: Source code to scan
        filename: Original filename
        config: Semgrep config

    Returns:
        List of security findings
    """
    runner = SemgrepRunner(config=config)
    return await runner.scan_code(code, filename)
