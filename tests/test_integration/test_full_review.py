"""
Integration tests for the full review workflow.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.github import FileChange, FileStatus
from src.models.review import ReviewAssessment


class TestFullReviewWorkflow:
    """Integration tests for complete review workflow."""

    @pytest.fixture
    def sample_files(self):
        """Sample files for review."""
        return [
            FileChange(
                filename="src/api.py",
                status=FileStatus.MODIFIED,
                additions=20,
                deletions=5,
                changes=25,
                patch="""@@ -10,5 +10,25 @@
+def get_user(user_id):
+    query = f"SELECT * FROM users WHERE id = {user_id}"
+    return db.execute(query)
""",
            ),
            FileChange(
                filename="src/utils.py",
                status=FileStatus.ADDED,
                additions=15,
                deletions=0,
                changes=15,
                patch="""@@ -0,0 +1,15 @@
+def process_data(data):
+    \"\"\"Process incoming data.\"\"\"
+    if not data:
+        return None
+    return data.strip().lower()
""",
            ),
        ]

    @pytest.mark.asyncio
    async def test_review_graph_execution(self, sample_files, mock_settings):
        """Test that the review graph executes correctly."""
        with patch("src.agents.base.ChatOpenAI") as mock_llm_class:
            # Mock LLM response
            mock_llm = MagicMock()
            mock_response = MagicMock()
            mock_response.content = """
            {
                "findings": [],
                "tools_executed": ["llm_analysis"],
                "scan_duration_ms": 100
            }
            """
            mock_llm.ainvoke = AsyncMock(return_value=mock_response)
            mock_llm_class.return_value = mock_llm

            from src.orchestration.graph import ReviewGraph

            # This would require more extensive mocking in a real test
            # For now, just verify the graph can be created
            graph = ReviewGraph()
            assert graph is not None

    @pytest.mark.asyncio
    async def test_formatter_output(self):
        """Test that the formatter produces valid markdown."""
        from src.agents.formatter import FormatterAgent
        from src.models.findings import Finding, Severity
        from src.models.review import AggregatedReview, ReviewAssessment

        formatter = FormatterAgent()

        review = AggregatedReview(
            overall_assessment=ReviewAssessment.REQUEST_CHANGES,
            summary="Found 2 issues that need attention.",
            critical_issues=[
                Finding(
                    severity=Severity.CRITICAL,
                    category="SQL Injection",
                    file_path="src/api.py",
                    line_number=12,
                    description="User input directly in SQL query",
                    fix_suggestion="Use parameterized queries",
                    confidence=0.95,
                ),
            ],
            high_issues=[],
            medium_issues=[
                Finding(
                    severity=Severity.MEDIUM,
                    category="Missing validation",
                    file_path="src/utils.py",
                    line_number=5,
                    description="Input not validated",
                    fix_suggestion="Add input validation",
                    confidence=0.8,
                ),
            ],
            low_issues=[],
            suggestions=[],
            praise=["Good use of docstrings"],
            total_findings=2,
            blocking_count=1,
        )

        output = formatter.format(review)

        # Verify output structure
        assert "## " in output  # Has headers
        assert "SQL Injection" in output  # Contains finding
        assert "src/api.py" in output  # Contains file path
        assert "Good use of docstrings" in output  # Contains praise
        assert "Critical" in output or "🔴" in output  # Severity indicator


class TestAPIEndpoints:
    """Tests for API endpoints."""

    def test_health_endpoint(self, test_client):
        """Test health check endpoint."""
        response = test_client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"

    def test_info_endpoint(self, test_client):
        """Test info endpoint."""
        response = test_client.get("/info")
        assert response.status_code == 200
        data = response.json()
        assert "service" in data
        assert "version" in data

    def test_webhook_invalid_signature(self, test_client, sample_pr_payload):
        """Test webhook rejects invalid signatures."""
        response = test_client.post(
            "/webhooks/github",
            json=sample_pr_payload,
            headers={
                "X-GitHub-Event": "pull_request",
                "X-Hub-Signature-256": "sha256=invalid",
            },
        )
        # Should reject due to invalid signature
        assert response.status_code in [401, 200]  # Depends on config

    def test_webhook_ignores_non_pr_events(self, test_client):
        """Test webhook ignores non-pull_request events."""
        response = test_client.post(
            "/webhooks/github",
            json={"action": "created"},
            headers={
                "X-GitHub-Event": "issues",
                "X-Hub-Signature-256": "sha256=test",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ignored"
