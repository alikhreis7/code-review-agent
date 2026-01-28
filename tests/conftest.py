"""
Pytest configuration and fixtures for the Code Review Agent tests.
"""

import os
from typing import Any, Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

# Set test environment variables before importing app
os.environ["APP_ENV"] = "development"
os.environ["OPENAI_API_KEY"] = "sk-test-key"
os.environ["GITHUB_WEBHOOK_SECRET"] = "test-secret"


@pytest.fixture
def mock_settings():
    """Provide mock settings for tests."""
    with patch("src.config.settings") as mock:
        mock.app_env = "development"
        mock.openai_api_key.get_secret_value.return_value = "sk-test-key"
        mock.github_webhook_secret.get_secret_value.return_value = "test-secret"
        mock.github_token = None
        mock.github_app_id = 12345
        mock.openai_model = "gpt-4o"
        mock.openai_temperature = 0.1
        mock.openai_max_tokens = 4096
        mock.enable_security_agent = True
        mock.enable_style_agent = True
        mock.enable_bug_agent = True
        mock.enable_performance_agent = True
        mock.enable_docs_agent = True
        mock.enable_test_agent = True
        mock.min_confidence_threshold = 0.7
        mock.max_files_per_pr = 100
        mock.block_on_critical = True
        mock.block_on_high = False
        mock.auto_approve_max_issues = 0
        mock.get_enabled_agents.return_value = [
            "security", "style", "bug", "performance", "docs", "test"
        ]
        yield mock


@pytest.fixture
def test_client():
    """Provide a test client for the FastAPI app."""
    from src.main import app
    return TestClient(app)


@pytest.fixture
def sample_file_change() -> dict[str, Any]:
    """Provide a sample file change for testing."""
    return {
        "filename": "src/utils.py",
        "status": "modified",
        "additions": 10,
        "deletions": 5,
        "changes": 15,
        "patch": """@@ -1,10 +1,15 @@
+import os
+
 def get_user_data(user_id):
-    query = f"SELECT * FROM users WHERE id = {user_id}"
+    query = "SELECT * FROM users WHERE id = %s"
     return execute_query(query, (user_id,))
+
+def process_data(data):
+    result = eval(data)  # Security issue
+    return result
""",
    }


@pytest.fixture
def sample_pr_payload() -> dict[str, Any]:
    """Provide a sample PR webhook payload for testing."""
    return {
        "action": "opened",
        "number": 123,
        "pull_request": {
            "id": 1,
            "number": 123,
            "title": "Add new feature",
            "body": "This PR adds a new feature",
            "state": "open",
            "html_url": "https://github.com/owner/repo/pull/123",
            "diff_url": "https://github.com/owner/repo/pull/123.diff",
            "patch_url": "https://github.com/owner/repo/pull/123.patch",
            "user": {
                "login": "developer",
                "id": 12345,
                "type": "User",
            },
            "head": {
                "ref": "feature-branch",
                "sha": "abc123",
            },
            "base": {
                "ref": "main",
                "sha": "def456",
            },
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T10:00:00Z",
            "draft": False,
            "changed_files": 3,
            "additions": 50,
            "deletions": 10,
        },
        "repository": {
            "id": 1,
            "name": "repo",
            "full_name": "owner/repo",
            "private": False,
            "html_url": "https://github.com/owner/repo",
            "default_branch": "main",
        },
        "sender": {
            "login": "developer",
            "id": 12345,
            "type": "User",
        },
    }


@pytest.fixture
def sample_security_finding() -> dict[str, Any]:
    """Provide a sample security finding for testing."""
    return {
        "severity": "critical",
        "category": "SQL Injection",
        "file_path": "src/utils.py",
        "line_number": 5,
        "code_snippet": 'query = f"SELECT * FROM users WHERE id = {user_id}"',
        "description": "User input directly interpolated into SQL query",
        "fix_suggestion": 'Use parameterized queries: query = "SELECT * FROM users WHERE id = %s"',
        "cwe_id": "CWE-89",
        "confidence": 0.95,
    }


@pytest.fixture
def mock_github_client():
    """Provide a mock GitHub client."""
    with patch("src.tools.github.GitHubClient") as mock:
        client = MagicMock()
        client.get_pull_request = AsyncMock()
        client.get_pull_request_files = AsyncMock()
        client.post_review = AsyncMock()
        client.post_comment = AsyncMock()
        mock.return_value = client
        yield client


@pytest.fixture
def mock_llm():
    """Provide a mock LLM for agent tests."""
    with patch("langchain_openai.ChatOpenAI") as mock:
        llm = MagicMock()
        llm.ainvoke = AsyncMock()
        mock.return_value = llm
        yield llm
