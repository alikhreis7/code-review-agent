"""
Linter runners for code style analysis.

Supports Ruff (Python) and ESLint (JavaScript/TypeScript).
"""

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Optional

import structlog

from src.config import settings
from src.models.findings import StyleIssue, StyleSummary

logger = structlog.get_logger(__name__)


class RuffRunner:
    """
    Runner for Ruff Python linter.

    Ruff is an extremely fast Python linter and formatter.
    """

    def __init__(
        self,
        ruff_path: str = "ruff",
        timeout: int = 60,
    ):
        """
        Initialize the Ruff runner.

        Args:
            ruff_path: Path to ruff executable
            timeout: Timeout in seconds
        """
        self.ruff_path = ruff_path or settings.ruff_path
        self.timeout = timeout

    async def check_code(
        self,
        code: str,
        filename: str = "code.py",
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """
        Check Python code for style issues.

        Args:
            code: Python source code
            filename: Original filename

        Returns:
            Tuple of (issues list, summary)
        """
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
        ) as f:
            f.write(code)
            temp_path = f.name

        try:
            return await self.check_file(temp_path, original_path=filename)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    async def check_file(
        self,
        file_path: str,
        original_path: Optional[str] = None,
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """
        Check a Python file for style issues.

        Args:
            file_path: Path to the file
            original_path: Original file path for reporting

        Returns:
            Tuple of (issues list, summary)
        """
        logger.info("Running Ruff check", file=file_path)

        cmd = [
            self.ruff_path,
            "check",
            "--output-format", "json",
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

            return self._parse_output(
                stdout.decode("utf-8"),
                original_path or file_path,
            )

        except asyncio.TimeoutError:
            logger.error("Ruff check timed out", file=file_path)
            return [], StyleSummary()
        except FileNotFoundError:
            logger.error("Ruff not found", path=self.ruff_path)
            return [], StyleSummary()
        except Exception as e:
            logger.error("Ruff check failed", file=file_path, error=str(e))
            return [], StyleSummary()

    async def format_code(self, code: str) -> tuple[str, bool]:
        """
        Format Python code using Ruff.

        Args:
            code: Python source code

        Returns:
            Tuple of (formatted code, whether changes were made)
        """
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
        ) as f:
            f.write(code)
            temp_path = f.name

        try:
            cmd = [
                self.ruff_path,
                "format",
                "--quiet",
                temp_path,
            ]

            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            await asyncio.wait_for(
                process.communicate(),
                timeout=self.timeout,
            )

            formatted = Path(temp_path).read_text()
            changed = formatted != code
            return formatted, changed

        finally:
            Path(temp_path).unlink(missing_ok=True)

    def _parse_output(
        self,
        output: str,
        base_path: str,
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """Parse Ruff JSON output."""
        issues = []
        summary = StyleSummary()

        if not output.strip():
            return issues, summary

        try:
            results = json.loads(output)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse Ruff output", error=str(e))
            return issues, summary

        for result in results:
            issue = self._convert_result(result, base_path)
            if issue:
                issues.append(issue)

                # Update summary
                summary.total_issues += 1
                if issue.severity == "error":
                    summary.errors += 1
                elif issue.severity == "warning":
                    summary.warnings += 1
                else:
                    summary.info += 1
                if issue.fix_available:
                    summary.fixable += 1

        logger.info("Ruff check complete", issue_count=len(issues))
        return issues, summary

    def _convert_result(self, result: dict, base_path: str) -> Optional[StyleIssue]:
        """Convert a Ruff result to a StyleIssue."""
        try:
            # Determine severity based on rule
            code = result.get("code", "")
            severity = "error" if code.startswith(("E", "F")) else "warning"
            if code.startswith(("I", "D", "N")):
                severity = "info"

            # Get fix if available
            fix = result.get("fix")
            fix_available = fix is not None
            auto_fix = None
            if fix and "edits" in fix:
                # Ruff provides edits, not the full fix
                auto_fix = f"Apply automatic fix for {code}"

            # Get file path
            file_path = result.get("filename", "")
            if file_path.startswith(base_path):
                file_path = file_path[len(base_path):].lstrip("/")

            return StyleIssue(
                severity=severity,
                rule_id=code,
                file_path=file_path or result.get("filename", "unknown"),
                line_number=result.get("location", {}).get("row", 1),
                column=result.get("location", {}).get("column"),
                message=result.get("message", "Style issue"),
                fix_available=fix_available,
                auto_fix=auto_fix,
                rule_url=f"https://docs.astral.sh/ruff/rules/{code}",
            )
        except Exception as e:
            logger.warning("Failed to convert Ruff result", error=str(e))
            return None


class ESLintRunner:
    """
    Runner for ESLint JavaScript/TypeScript linter.
    """

    def __init__(
        self,
        eslint_path: str = "eslint",
        timeout: int = 120,
    ):
        """
        Initialize the ESLint runner.

        Args:
            eslint_path: Path to eslint executable
            timeout: Timeout in seconds
        """
        self.eslint_path = eslint_path or settings.eslint_path
        self.timeout = timeout

    async def check_code(
        self,
        code: str,
        filename: str = "code.js",
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """
        Check JavaScript/TypeScript code for style issues.

        Args:
            code: Source code
            filename: Original filename

        Returns:
            Tuple of (issues list, summary)
        """
        # Determine extension from filename
        ext = Path(filename).suffix or ".js"
        
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=ext,
            delete=False,
        ) as f:
            f.write(code)
            temp_path = f.name

        try:
            return await self.check_file(temp_path, original_path=filename)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    async def check_file(
        self,
        file_path: str,
        original_path: Optional[str] = None,
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """
        Check a JS/TS file for style issues.

        Args:
            file_path: Path to the file
            original_path: Original file path for reporting

        Returns:
            Tuple of (issues list, summary)
        """
        logger.info("Running ESLint check", file=file_path)

        cmd = [
            self.eslint_path,
            "--format", "json",
            "--no-error-on-unmatched-pattern",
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

            return self._parse_output(
                stdout.decode("utf-8"),
                original_path or file_path,
            )

        except asyncio.TimeoutError:
            logger.error("ESLint check timed out", file=file_path)
            return [], StyleSummary()
        except FileNotFoundError:
            logger.error("ESLint not found", path=self.eslint_path)
            return [], StyleSummary()
        except Exception as e:
            logger.error("ESLint check failed", file=file_path, error=str(e))
            return [], StyleSummary()

    def _parse_output(
        self,
        output: str,
        base_path: str,
    ) -> tuple[list[StyleIssue], StyleSummary]:
        """Parse ESLint JSON output."""
        issues = []
        summary = StyleSummary()

        if not output.strip():
            return issues, summary

        try:
            results = json.loads(output)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse ESLint output", error=str(e))
            return issues, summary

        for file_result in results:
            file_path = file_result.get("filePath", "")
            if file_path.startswith(base_path):
                file_path = file_path[len(base_path):].lstrip("/")

            for message in file_result.get("messages", []):
                issue = self._convert_message(message, file_path)
                if issue:
                    issues.append(issue)

                    summary.total_issues += 1
                    if issue.severity == "error":
                        summary.errors += 1
                    elif issue.severity == "warning":
                        summary.warnings += 1
                    else:
                        summary.info += 1
                    if issue.fix_available:
                        summary.fixable += 1

        logger.info("ESLint check complete", issue_count=len(issues))
        return issues, summary

    def _convert_message(
        self,
        message: dict,
        file_path: str,
    ) -> Optional[StyleIssue]:
        """Convert an ESLint message to a StyleIssue."""
        try:
            # ESLint severity: 1 = warning, 2 = error
            sev = message.get("severity", 1)
            severity = "error" if sev == 2 else "warning"

            rule_id = message.get("ruleId", "unknown")
            fix = message.get("fix")

            return StyleIssue(
                severity=severity,
                rule_id=rule_id or "parse-error",
                file_path=file_path,
                line_number=message.get("line", 1),
                column=message.get("column"),
                message=message.get("message", "Style issue"),
                fix_available=fix is not None,
                auto_fix=None,  # ESLint fix is complex
                rule_url=f"https://eslint.org/docs/rules/{rule_id}" if rule_id else None,
            )
        except Exception as e:
            logger.warning("Failed to convert ESLint message", error=str(e))
            return None


async def run_ruff(
    code: str,
    filename: str = "code.py",
) -> tuple[list[StyleIssue], StyleSummary]:
    """
    Run Ruff on Python code.

    Args:
        code: Python source code
        filename: Original filename

    Returns:
        Tuple of (issues, summary)
    """
    runner = RuffRunner()
    return await runner.check_code(code, filename)


async def run_eslint(
    code: str,
    filename: str = "code.js",
) -> tuple[list[StyleIssue], StyleSummary]:
    """
    Run ESLint on JavaScript/TypeScript code.

    Args:
        code: JS/TS source code
        filename: Original filename

    Returns:
        Tuple of (issues, summary)
    """
    runner = ESLintRunner()
    return await runner.check_code(code, filename)
