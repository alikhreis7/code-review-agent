"""
Bandit runner for Python security analysis.

Bandit is a tool designed to find common security issues in Python code.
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


# Map Bandit severity/confidence to our severity levels
SEVERITY_MAP = {
    ("HIGH", "HIGH"): Severity.CRITICAL,
    ("HIGH", "MEDIUM"): Severity.HIGH,
    ("HIGH", "LOW"): Severity.HIGH,
    ("MEDIUM", "HIGH"): Severity.HIGH,
    ("MEDIUM", "MEDIUM"): Severity.MEDIUM,
    ("MEDIUM", "LOW"): Severity.MEDIUM,
    ("LOW", "HIGH"): Severity.MEDIUM,
    ("LOW", "MEDIUM"): Severity.LOW,
    ("LOW", "LOW"): Severity.LOW,
}


# CWE mappings for common Bandit tests
BANDIT_CWE_MAP = {
    "B101": "CWE-703",  # assert_used
    "B102": "CWE-78",   # exec_used
    "B103": "CWE-276",  # set_bad_file_permissions
    "B104": "CWE-200",  # hardcoded_bind_all_interfaces
    "B105": "CWE-259",  # hardcoded_password_string
    "B106": "CWE-259",  # hardcoded_password_funcarg
    "B107": "CWE-259",  # hardcoded_password_default
    "B108": "CWE-377",  # hardcoded_tmp_directory
    "B110": "CWE-703",  # try_except_pass
    "B112": "CWE-703",  # try_except_continue
    "B201": "CWE-94",   # flask_debug_true
    "B301": "CWE-502",  # pickle
    "B302": "CWE-502",  # marshal
    "B303": "CWE-327",  # md5, sha1
    "B304": "CWE-327",  # ciphers
    "B305": "CWE-327",  # cipher_modes
    "B306": "CWE-377",  # mktemp_q
    "B307": "CWE-78",   # eval
    "B308": "CWE-79",   # mark_safe
    "B310": "CWE-22",   # urllib_urlopen
    "B311": "CWE-330",  # random
    "B312": "CWE-295",  # telnetlib
    "B313": "CWE-611",  # xml_bad_cElementTree
    "B314": "CWE-611",  # xml_bad_ElementTree
    "B315": "CWE-611",  # xml_bad_expatreader
    "B316": "CWE-611",  # xml_bad_expatbuilder
    "B317": "CWE-611",  # xml_bad_sax
    "B318": "CWE-611",  # xml_bad_minidom
    "B319": "CWE-611",  # xml_bad_pulldom
    "B320": "CWE-611",  # xml_bad_etree
    "B321": "CWE-295",  # ftplib
    "B323": "CWE-295",  # unverified_context
    "B324": "CWE-327",  # hashlib_new_insecure_functions
    "B501": "CWE-295",  # request_with_no_cert_validation
    "B502": "CWE-327",  # ssl_with_bad_version
    "B503": "CWE-327",  # ssl_with_bad_defaults
    "B504": "CWE-327",  # ssl_with_no_version
    "B505": "CWE-327",  # weak_cryptographic_key
    "B506": "CWE-295",  # yaml_load
    "B507": "CWE-295",  # ssh_no_host_key_verification
    "B601": "CWE-78",   # paramiko_calls
    "B602": "CWE-78",   # subprocess_popen_with_shell_equals_true
    "B603": "CWE-78",   # subprocess_without_shell_equals_true
    "B604": "CWE-78",   # any_other_function_with_shell_equals_true
    "B605": "CWE-78",   # start_process_with_a_shell
    "B606": "CWE-78",   # start_process_with_no_shell
    "B607": "CWE-78",   # start_process_with_partial_path
    "B608": "CWE-89",   # hardcoded_sql_expressions
    "B609": "CWE-78",   # linux_commands_wildcard_injection
    "B610": "CWE-94",   # django_extra_used
    "B611": "CWE-94",   # django_rawsql_used
    "B701": "CWE-94",   # jinja2_autoescape_false
    "B702": "CWE-79",   # use_of_mako_templates
    "B703": "CWE-611",  # django_mark_safe
}


class BanditRunner:
    """
    Runner for Bandit Python security analysis.

    Scans Python code for common security issues like:
    - Hardcoded passwords
    - SQL injection
    - Command injection
    - Insecure cryptography
    - And more
    """

    def __init__(
        self,
        bandit_path: str = "bandit",
        severity: str = "low",
        confidence: str = "low",
        timeout: int = 120,
    ):
        """
        Initialize the Bandit runner.

        Args:
            bandit_path: Path to bandit executable
            severity: Minimum severity level (low, medium, high)
            confidence: Minimum confidence level (low, medium, high)
            timeout: Timeout in seconds
        """
        self.bandit_path = bandit_path or settings.bandit_path
        self.severity = severity
        self.confidence = confidence
        self.timeout = timeout

    async def scan_code(
        self,
        code: str,
        filename: str = "code.py",
    ) -> list[SecurityFinding]:
        """
        Scan Python code for security issues.

        Args:
            code: Python source code
            filename: Original filename (for reporting)

        Returns:
            List of security findings
        """
        # Create temporary file
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".py",
            delete=False,
        ) as f:
            f.write(code)
            temp_path = f.name

        try:
            return await self.scan_file(temp_path, original_path=filename)
        finally:
            Path(temp_path).unlink(missing_ok=True)

    async def scan_file(
        self,
        file_path: str,
        original_path: Optional[str] = None,
    ) -> list[SecurityFinding]:
        """
        Scan a Python file for security issues.

        Args:
            file_path: Path to the file
            original_path: Original file path (for reporting)

        Returns:
            List of security findings
        """
        logger.info("Running Bandit scan", file=file_path)

        cmd = [
            self.bandit_path,
            "-f", "json",
            "-ll",  # Low severity and above
            "-i",   # Include low confidence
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
            logger.error("Bandit scan timed out", file=file_path)
            return []
        except FileNotFoundError:
            logger.error("Bandit not found", path=self.bandit_path)
            return []
        except Exception as e:
            logger.error("Bandit scan failed", file=file_path, error=str(e))
            return []

    async def scan_directory(
        self,
        directory: str,
        exclude: Optional[list[str]] = None,
        recursive: bool = True,
    ) -> list[SecurityFinding]:
        """
        Scan a directory for Python security issues.

        Args:
            directory: Path to directory
            exclude: Patterns to exclude
            recursive: Scan recursively

        Returns:
            List of security findings
        """
        logger.info("Running Bandit directory scan", directory=directory)

        cmd = [
            self.bandit_path,
            "-f", "json",
            "-ll",
            "-i",
        ]

        if recursive:
            cmd.append("-r")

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

            stdout, _ = await asyncio.wait_for(
                process.communicate(),
                timeout=self.timeout,
            )

            return self._parse_output(stdout.decode("utf-8"), directory)

        except asyncio.TimeoutError:
            logger.error("Bandit scan timed out", directory=directory)
            return []
        except Exception as e:
            logger.error("Bandit scan failed", directory=directory, error=str(e))
            return []

    def _parse_output(
        self,
        output: str,
        base_path: str,
    ) -> list[SecurityFinding]:
        """Parse Bandit JSON output."""
        findings = []

        if not output.strip():
            return findings

        try:
            data = json.loads(output)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse Bandit output", error=str(e))
            return findings

        for result in data.get("results", []):
            finding = self._convert_result(result, base_path)
            if finding:
                findings.append(finding)

        logger.info("Bandit scan complete", finding_count=len(findings))
        return findings

    def _convert_result(
        self,
        result: dict[str, Any],
        base_path: str,
    ) -> Optional[SecurityFinding]:
        """Convert a Bandit result to a SecurityFinding."""
        try:
            # Determine severity
            sev = result.get("issue_severity", "MEDIUM").upper()
            conf = result.get("issue_confidence", "MEDIUM").upper()
            severity = SEVERITY_MAP.get((sev, conf), Severity.MEDIUM)

            # Get test ID and CWE
            test_id = result.get("test_id", "")
            cwe_id = BANDIT_CWE_MAP.get(test_id)

            # Get file path
            file_path = result.get("filename", "")
            if file_path.startswith(base_path):
                file_path = file_path[len(base_path):].lstrip("/")

            # Build fix suggestion
            fix = self._get_fix_suggestion(test_id, result.get("test_name", ""))

            return SecurityFinding(
                severity=severity,
                category=result.get("test_name", "Unknown"),
                file_path=file_path or result.get("filename", "unknown"),
                line_number=result.get("line_number", 1),
                code_snippet=result.get("code", ""),
                description=result.get("issue_text", "Security issue detected"),
                fix_suggestion=fix,
                cwe_id=cwe_id,
                confidence=0.9 if conf == "HIGH" else 0.7 if conf == "MEDIUM" else 0.5,
                references=[
                    f"https://bandit.readthedocs.io/en/latest/plugins/{test_id.lower()}.html"
                ],
            )
        except Exception as e:
            logger.warning("Failed to convert Bandit result", error=str(e))
            return None

    def _get_fix_suggestion(self, test_id: str, test_name: str) -> str:
        """Get fix suggestion for a Bandit finding."""
        suggestions = {
            "B101": "Remove assert statements in production code or use proper validation",
            "B102": "Avoid using exec(). Use safer alternatives like ast.literal_eval()",
            "B103": "Use more restrictive file permissions (e.g., 0o600 instead of 0o777)",
            "B104": "Bind to specific interface instead of 0.0.0.0",
            "B105": "Use environment variables or a secrets manager for passwords",
            "B106": "Use environment variables or a secrets manager for passwords",
            "B107": "Use environment variables or a secrets manager for default passwords",
            "B108": "Use tempfile module to create secure temporary files",
            "B110": "Handle exceptions properly instead of using bare except/pass",
            "B112": "Handle exceptions properly instead of using bare except/continue",
            "B301": "Use JSON or other safe serialization formats instead of pickle",
            "B303": "Use SHA-256 or stronger hash algorithms",
            "B307": "Avoid using eval(). Use ast.literal_eval() for simple cases",
            "B311": "Use secrets module for cryptographic randomness",
            "B501": "Enable certificate verification in requests",
            "B602": "Use shell=False and pass arguments as a list",
            "B608": "Use parameterized queries instead of string formatting",
        }
        return suggestions.get(
            test_id,
            f"Review and fix the {test_name} security issue",
        )


async def run_bandit(code: str, filename: str = "code.py") -> list[SecurityFinding]:
    """
    Run Bandit on Python code.

    Args:
        code: Python source code
        filename: Original filename

    Returns:
        List of security findings
    """
    runner = BanditRunner()
    return await runner.scan_code(code, filename)
