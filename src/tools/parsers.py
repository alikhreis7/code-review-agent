"""
Diff and code parsers for analyzing pull request changes.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

import structlog

from src.models.github import FileChange, FileStatus

logger = structlog.get_logger(__name__)


@dataclass
class DiffHunk:
    """Represents a single hunk in a diff."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str
    lines: list[str] = field(default_factory=list)
    context: Optional[str] = None  # Function/class context from @@ line

    @property
    def added_lines(self) -> list[tuple[int, str]]:
        """Get lines that were added (with their new line numbers)."""
        added = []
        line_num = self.new_start
        for line in self.lines:
            if line.startswith("+") and not line.startswith("+++"):
                added.append((line_num, line[1:]))
                line_num += 1
            elif line.startswith("-") and not line.startswith("---"):
                pass  # Deleted line, don't increment
            else:
                line_num += 1
        return added

    @property
    def removed_lines(self) -> list[tuple[int, str]]:
        """Get lines that were removed (with their old line numbers)."""
        removed = []
        line_num = self.old_start
        for line in self.lines:
            if line.startswith("-") and not line.startswith("---"):
                removed.append((line_num, line[1:]))
                line_num += 1
            elif line.startswith("+") and not line.startswith("+++"):
                pass  # Added line, don't increment
            else:
                line_num += 1
        return removed


@dataclass
class ParsedDiff:
    """Parsed representation of a unified diff."""

    old_file: str
    new_file: str
    hunks: list[DiffHunk] = field(default_factory=list)
    is_new_file: bool = False
    is_deleted_file: bool = False
    is_renamed: bool = False
    is_binary: bool = False

    @property
    def all_added_lines(self) -> list[tuple[int, str]]:
        """Get all added lines across all hunks."""
        lines = []
        for hunk in self.hunks:
            lines.extend(hunk.added_lines)
        return lines

    @property
    def all_removed_lines(self) -> list[tuple[int, str]]:
        """Get all removed lines across all hunks."""
        lines = []
        for hunk in self.hunks:
            lines.extend(hunk.removed_lines)
        return lines

    @property
    def added_code(self) -> str:
        """Get all added code as a single string."""
        return "\n".join(line for _, line in self.all_added_lines)


class DiffParser:
    """
    Parser for unified diff format.

    Parses GitHub-style diffs and extracts structured information
    about changed lines, hunks, and file metadata.
    """

    # Regex patterns
    HUNK_HEADER_RE = re.compile(
        r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$"
    )
    FILE_HEADER_RE = re.compile(r"^diff --git a/(.*) b/(.*)$")
    OLD_FILE_RE = re.compile(r"^--- (?:a/)?(.*)$")
    NEW_FILE_RE = re.compile(r"^\+\+\+ (?:b/)?(.*)$")

    def parse(self, diff_text: str) -> list[ParsedDiff]:
        """
        Parse a unified diff into structured format.

        Args:
            diff_text: Complete diff text (may contain multiple files)

        Returns:
            List of ParsedDiff objects, one per file
        """
        if not diff_text:
            return []

        diffs = []
        current_diff: Optional[ParsedDiff] = None
        current_hunk: Optional[DiffHunk] = None

        lines = diff_text.split("\n")
        i = 0

        while i < len(lines):
            line = lines[i]

            # Check for new file diff
            file_match = self.FILE_HEADER_RE.match(line)
            if file_match:
                # Save previous diff
                if current_diff and current_hunk:
                    current_diff.hunks.append(current_hunk)
                if current_diff:
                    diffs.append(current_diff)

                current_diff = ParsedDiff(
                    old_file=file_match.group(1),
                    new_file=file_match.group(2),
                )
                current_hunk = None
                i += 1
                continue

            # Check for old file path
            old_match = self.OLD_FILE_RE.match(line)
            if old_match and current_diff:
                path = old_match.group(1)
                if path == "/dev/null":
                    current_diff.is_new_file = True
                else:
                    current_diff.old_file = path
                i += 1
                continue

            # Check for new file path
            new_match = self.NEW_FILE_RE.match(line)
            if new_match and current_diff:
                path = new_match.group(1)
                if path == "/dev/null":
                    current_diff.is_deleted_file = True
                else:
                    current_diff.new_file = path
                i += 1
                continue

            # Check for binary file
            if line.startswith("Binary files"):
                if current_diff:
                    current_diff.is_binary = True
                i += 1
                continue

            # Check for hunk header
            hunk_match = self.HUNK_HEADER_RE.match(line)
            if hunk_match:
                # Save previous hunk
                if current_hunk and current_diff:
                    current_diff.hunks.append(current_hunk)

                current_hunk = DiffHunk(
                    old_start=int(hunk_match.group(1)),
                    old_count=int(hunk_match.group(2) or 1),
                    new_start=int(hunk_match.group(3)),
                    new_count=int(hunk_match.group(4) or 1),
                    header=line,
                    context=hunk_match.group(5).strip() or None,
                )
                i += 1
                continue

            # Add line to current hunk
            if current_hunk is not None:
                current_hunk.lines.append(line)

            i += 1

        # Don't forget the last hunk and diff
        if current_hunk and current_diff:
            current_diff.hunks.append(current_hunk)
        if current_diff:
            diffs.append(current_diff)

        logger.debug("Parsed diff", file_count=len(diffs))
        return diffs

    def parse_patch(self, patch: str) -> Optional[ParsedDiff]:
        """
        Parse a single file's patch (as returned by GitHub API).

        Args:
            patch: Patch text for a single file

        Returns:
            ParsedDiff object or None if parsing fails
        """
        if not patch:
            return None

        diff = ParsedDiff(old_file="", new_file="")
        current_hunk: Optional[DiffHunk] = None

        for line in patch.split("\n"):
            hunk_match = self.HUNK_HEADER_RE.match(line)
            if hunk_match:
                if current_hunk:
                    diff.hunks.append(current_hunk)

                current_hunk = DiffHunk(
                    old_start=int(hunk_match.group(1)),
                    old_count=int(hunk_match.group(2) or 1),
                    new_start=int(hunk_match.group(3)),
                    new_count=int(hunk_match.group(4) or 1),
                    header=line,
                    context=hunk_match.group(5).strip() or None,
                )
            elif current_hunk is not None:
                current_hunk.lines.append(line)

        if current_hunk:
            diff.hunks.append(current_hunk)

        return diff if diff.hunks else None

    def extract_changed_code(
        self,
        file_changes: list[FileChange],
        include_context: bool = True,
    ) -> dict[str, dict]:
        """
        Extract changed code from file changes.

        Args:
            file_changes: List of FileChange objects from GitHub
            include_context: Include context lines around changes

        Returns:
            Dict mapping filename to {added_lines, removed_lines, full_content}
        """
        results = {}

        for file in file_changes:
            if not file.patch:
                continue

            parsed = self.parse_patch(file.patch)
            if not parsed:
                continue

            results[file.filename] = {
                "added_lines": parsed.all_added_lines,
                "removed_lines": parsed.all_removed_lines,
                "added_code": parsed.added_code,
                "hunks": [
                    {
                        "start": h.new_start,
                        "end": h.new_start + h.new_count - 1,
                        "context": h.context,
                        "lines": h.lines if include_context else None,
                    }
                    for h in parsed.hunks
                ],
                "status": file.status.value,
            }

        return results

    def get_line_mapping(
        self,
        patch: str,
    ) -> dict[int, int]:
        """
        Get mapping from new line numbers to old line numbers.

        Useful for mapping findings back to the original code.

        Args:
            patch: Patch text

        Returns:
            Dict mapping new line numbers to old line numbers
        """
        mapping = {}
        parsed = self.parse_patch(patch)
        
        if not parsed:
            return mapping

        for hunk in parsed.hunks:
            old_line = hunk.old_start
            new_line = hunk.new_start

            for line in hunk.lines:
                if line.startswith("+") and not line.startswith("+++"):
                    # Added line - no mapping to old
                    new_line += 1
                elif line.startswith("-") and not line.startswith("---"):
                    # Removed line - no mapping
                    old_line += 1
                else:
                    # Context line - maps 1:1
                    mapping[new_line] = old_line
                    old_line += 1
                    new_line += 1

        return mapping


def filter_code_files(
    files: list[FileChange],
    extensions: Optional[set[str]] = None,
) -> list[FileChange]:
    """
    Filter file changes to only include code files.

    Args:
        files: List of file changes
        extensions: Set of extensions to include (None = default set)

    Returns:
        Filtered list of code files
    """
    if extensions is None:
        extensions = {
            "py", "js", "ts", "jsx", "tsx", "java", "go", "rb", "rs",
            "c", "cpp", "h", "hpp", "cs", "php", "swift", "kt", "scala",
            "vue", "svelte", "sh", "bash", "yaml", "yml", "json", "xml",
        }

    return [
        f for f in files
        if f.extension in extensions
        and f.status != FileStatus.REMOVED
    ]


def group_files_by_language(
    files: list[FileChange],
) -> dict[str, list[FileChange]]:
    """
    Group file changes by programming language.

    Args:
        files: List of file changes

    Returns:
        Dict mapping language to list of files
    """
    language_map = {
        "py": "python",
        "js": "javascript",
        "jsx": "javascript",
        "ts": "typescript",
        "tsx": "typescript",
        "java": "java",
        "go": "go",
        "rb": "ruby",
        "rs": "rust",
        "c": "c",
        "cpp": "cpp",
        "h": "c",
        "hpp": "cpp",
        "cs": "csharp",
        "php": "php",
        "swift": "swift",
        "kt": "kotlin",
        "scala": "scala",
        "vue": "vue",
        "svelte": "svelte",
    }

    groups: dict[str, list[FileChange]] = {}
    
    for file in files:
        lang = language_map.get(file.extension, "other")
        if lang not in groups:
            groups[lang] = []
        groups[lang].append(file)

    return groups
