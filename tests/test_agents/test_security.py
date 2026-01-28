"""
Tests for the Security Agent.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.agents.security import SecurityAgent
from src.models.github import FileChange, FileStatus


@pytest.fixture
def security_agent():
    """Create a security agent for testing."""
    with patch("src.agents.base.ChatOpenAI"):
        agent = SecurityAgent(use_semgrep=False, use_bandit=False)
        yield agent


@pytest.fixture
def sample_python_file():
    """Sample Python file with security issues."""
    return FileChange(
        filename="app/views.py",
        status=FileStatus.MODIFIED,
        additions=20,
        deletions=5,
        changes=25,
        patch="""@@ -10,5 +10,25 @@
+import os
+import subprocess
+
+def get_user(user_id):
+    # SQL Injection vulnerability
+    query = f"SELECT * FROM users WHERE id = {user_id}"
+    return db.execute(query)
+
+def run_command(cmd):
+    # Command injection vulnerability
+    subprocess.call(cmd, shell=True)
+
+def get_password():
+    # Hardcoded password
+    password = "super_secret_123"
+    return password
""",
    )


class TestSecurityAgent:
    """Tests for SecurityAgent."""

    @pytest.mark.asyncio
    async def test_analyze_returns_output(
        self,
        security_agent,
        sample_python_file,
    ):
        """Test that analyze returns proper output structure."""
        # Mock LLM response
        mock_response = MagicMock()
        mock_response.content = """
        {
            "findings": [
                {
                    "severity": "critical",
                    "category": "SQL Injection",
                    "file_path": "app/views.py",
                    "line_number": 15,
                    "code_snippet": "query = f\\"SELECT * FROM users WHERE id = {user_id}\\"",
                    "description": "User input directly interpolated into SQL query",
                    "fix_suggestion": "Use parameterized queries",
                    "cwe_id": "CWE-89",
                    "confidence": 0.95
                }
            ],
            "tools_executed": ["llm_analysis"],
            "scan_duration_ms": 100
        }
        """
        security_agent.llm.ainvoke = AsyncMock(return_value=mock_response)

        # Run analysis
        result = await security_agent.analyze(
            files=[sample_python_file],
            context={"repo": "test/repo", "language": "python"},
        )

        # Verify output
        assert result is not None
        assert hasattr(result, "findings")
        assert hasattr(result, "tools_executed")
        assert hasattr(result, "scan_duration_ms")

    @pytest.mark.asyncio
    async def test_filters_non_code_files(self, security_agent):
        """Test that non-code files are filtered out."""
        readme = FileChange(
            filename="README.md",
            status=FileStatus.MODIFIED,
            additions=5,
            deletions=0,
            changes=5,
            patch="+# New content",
        )

        result = await security_agent.analyze(
            files=[readme],
            context={"repo": "test/repo"},
        )

        # Should return empty findings for non-code files
        assert result.findings == []

    def test_extract_added_code(self, security_agent):
        """Test extraction of added code from patches."""
        patch = """@@ -1,3 +1,5 @@
 existing line
+added line 1
+added line 2
 another existing
-removed line
"""
        result = security_agent._extract_added_code(patch)
        assert "added line 1" in result
        assert "added line 2" in result
        assert "removed line" not in result
        assert "existing line" not in result
