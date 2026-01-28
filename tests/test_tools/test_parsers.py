"""
Tests for diff parsers.
"""

import pytest

from src.tools.parsers import DiffParser, filter_code_files, group_files_by_language
from src.models.github import FileChange, FileStatus


class TestDiffParser:
    """Tests for DiffParser."""

    @pytest.fixture
    def parser(self):
        """Create a DiffParser instance."""
        return DiffParser()

    def test_parse_simple_patch(self, parser):
        """Test parsing a simple patch."""
        patch = """@@ -1,3 +1,4 @@
 line 1
+new line
 line 2
 line 3
"""
        result = parser.parse_patch(patch)

        assert result is not None
        assert len(result.hunks) == 1
        assert result.hunks[0].new_start == 1
        assert result.hunks[0].new_count == 4

    def test_parse_multiple_hunks(self, parser):
        """Test parsing a patch with multiple hunks."""
        patch = """@@ -1,3 +1,4 @@
 line 1
+new line
 line 2
 line 3
@@ -10,3 +11,4 @@
 line 10
+another new line
 line 11
 line 12
"""
        result = parser.parse_patch(patch)

        assert result is not None
        assert len(result.hunks) == 2

    def test_get_added_lines(self, parser):
        """Test extraction of added lines."""
        patch = """@@ -1,3 +1,5 @@
 existing
+added 1
+added 2
 existing 2
"""
        result = parser.parse_patch(patch)
        added = result.all_added_lines

        assert len(added) == 2
        assert added[0][1] == "added 1"
        assert added[1][1] == "added 2"

    def test_get_removed_lines(self, parser):
        """Test extraction of removed lines."""
        patch = """@@ -1,5 +1,3 @@
 existing
-removed 1
-removed 2
 existing 2
"""
        result = parser.parse_patch(patch)
        removed = result.all_removed_lines

        assert len(removed) == 2
        assert removed[0][1] == "removed 1"
        assert removed[1][1] == "removed 2"

    def test_hunk_context(self, parser):
        """Test extraction of function context from hunk header."""
        patch = """@@ -10,5 +10,6 @@ def my_function():
 existing
+added
 existing
"""
        result = parser.parse_patch(patch)

        assert result.hunks[0].context == "def my_function():"


class TestFileFilters:
    """Tests for file filtering functions."""

    def test_filter_code_files(self):
        """Test filtering to only code files."""
        files = [
            FileChange(filename="src/main.py", status=FileStatus.MODIFIED,
                      additions=10, deletions=5, changes=15),
            FileChange(filename="README.md", status=FileStatus.MODIFIED,
                      additions=5, deletions=0, changes=5),
            FileChange(filename="src/app.js", status=FileStatus.ADDED,
                      additions=50, deletions=0, changes=50),
            FileChange(filename="config.json", status=FileStatus.MODIFIED,
                      additions=1, deletions=1, changes=2),
        ]

        code_files = filter_code_files(files)

        assert len(code_files) == 2
        assert all(f.extension in {"py", "js"} for f in code_files)

    def test_filter_excludes_removed_files(self):
        """Test that removed files are excluded."""
        files = [
            FileChange(filename="deleted.py", status=FileStatus.REMOVED,
                      additions=0, deletions=100, changes=100),
        ]

        code_files = filter_code_files(files)
        assert len(code_files) == 0

    def test_group_files_by_language(self):
        """Test grouping files by language."""
        files = [
            FileChange(filename="src/main.py", status=FileStatus.MODIFIED,
                      additions=10, deletions=5, changes=15),
            FileChange(filename="src/utils.py", status=FileStatus.MODIFIED,
                      additions=5, deletions=0, changes=5),
            FileChange(filename="src/app.js", status=FileStatus.ADDED,
                      additions=50, deletions=0, changes=50),
            FileChange(filename="src/app.ts", status=FileStatus.MODIFIED,
                      additions=30, deletions=10, changes=40),
        ]

        groups = group_files_by_language(files)

        assert "python" in groups
        assert "javascript" in groups
        assert "typescript" in groups
        assert len(groups["python"]) == 2
        assert len(groups["javascript"]) == 1
        assert len(groups["typescript"]) == 1
