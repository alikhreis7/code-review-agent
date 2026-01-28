"""
Base agent class for all code review agents.

Provides common functionality for LLM interaction, tool execution,
and output parsing.
"""

import time
from abc import ABC, abstractmethod
from typing import Any, Generic, Optional, TypeVar

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import JsonOutputParser
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from src.config import settings
from src.models.github import FileChange

logger = structlog.get_logger(__name__)

# Type variable for agent output
T = TypeVar("T", bound=BaseModel)


class BaseAgent(ABC, Generic[T]):
    """
    Abstract base class for all code review agents.

    Provides:
    - LLM client initialization
    - Structured output parsing
    - Tool execution framework
    - Logging and metrics
    """

    # Agent metadata (override in subclasses)
    name: str = "base"
    description: str = "Base agent"
    output_schema: type[T]  # Pydantic model for output

    def __init__(
        self,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ):
        """
        Initialize the agent.

        Args:
            model: OpenAI model to use (defaults to settings)
            temperature: LLM temperature (defaults to settings)
            max_tokens: Max tokens for response (defaults to settings)
        """
        self.model = model or settings.openai_model
        self.temperature = temperature if temperature is not None else settings.openai_temperature
        self.max_tokens = max_tokens or settings.openai_max_tokens

        # Initialize LLM client
        self.llm = ChatOpenAI(
            model=self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            api_key=settings.openai_api_key.get_secret_value(),
        )

        # Output parser for structured responses
        self.output_parser = JsonOutputParser(pydantic_object=self.output_schema)

        logger.info(
            "Initialized agent",
            agent=self.name,
            model=self.model,
        )

    @property
    @abstractmethod
    def system_prompt(self) -> str:
        """
        Get the system prompt for this agent.

        Override in subclasses to define agent behavior.
        """
        pass

    @abstractmethod
    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> T:
        """
        Analyze code changes and return findings.

        Args:
            files: List of changed files with diffs
            context: Additional context (repo info, language, etc.)

        Returns:
            Agent-specific output model
        """
        pass

    async def invoke_llm(
        self,
        user_prompt: str,
        additional_context: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Invoke the LLM with the given prompt.

        Args:
            user_prompt: The main user prompt
            additional_context: Optional additional context to include

        Returns:
            Parsed JSON response from the LLM
        """
        start_time = time.time()

        # Build messages
        messages = [
            SystemMessage(content=self.system_prompt),
        ]

        if additional_context:
            messages.append(
                HumanMessage(content=f"Context:\n{additional_context}")
            )

        # Add format instructions
        format_instructions = self.output_parser.get_format_instructions()
        full_prompt = f"{user_prompt}\n\n{format_instructions}"
        messages.append(HumanMessage(content=full_prompt))

        try:
            # Invoke LLM
            response = await self.llm.ainvoke(messages)
            
            # Parse response
            result = self.output_parser.parse(response.content)

            duration_ms = (time.time() - start_time) * 1000
            logger.info(
                "LLM invocation complete",
                agent=self.name,
                duration_ms=duration_ms,
            )

            return result

        except Exception as e:
            logger.error(
                "LLM invocation failed",
                agent=self.name,
                error=str(e),
            )
            raise

    def format_files_for_prompt(
        self,
        files: list[FileChange],
        include_full_diff: bool = True,
        max_diff_lines: int = 500,
    ) -> str:
        """
        Format file changes for inclusion in a prompt.

        Args:
            files: List of file changes
            include_full_diff: Whether to include full diff or just summary
            max_diff_lines: Maximum diff lines per file

        Returns:
            Formatted string for prompt
        """
        parts = []

        for file in files:
            file_info = f"## File: {file.filename}\n"
            file_info += f"Status: {file.status.value}\n"
            file_info += f"Changes: +{file.additions} -{file.deletions}\n"

            if include_full_diff and file.patch:
                # Truncate if too long
                patch_lines = file.patch.split("\n")
                if len(patch_lines) > max_diff_lines:
                    truncated = "\n".join(patch_lines[:max_diff_lines])
                    file_info += f"\n```diff\n{truncated}\n... (truncated)\n```\n"
                else:
                    file_info += f"\n```diff\n{file.patch}\n```\n"

            parts.append(file_info)

        return "\n".join(parts)

    def filter_files_by_extension(
        self,
        files: list[FileChange],
        extensions: set[str],
    ) -> list[FileChange]:
        """
        Filter files by extension.

        Args:
            files: List of file changes
            extensions: Set of extensions to include

        Returns:
            Filtered list of files
        """
        return [f for f in files if f.extension in extensions]

    def get_metrics(self) -> dict[str, Any]:
        """
        Get agent metrics for monitoring.

        Override in subclasses for additional metrics.
        """
        return {
            "agent": self.name,
            "model": self.model,
            "temperature": self.temperature,
        }


class ToolMixin:
    """
    Mixin for agents that use external tools.

    Provides common tool execution patterns.
    """

    async def run_tool_safely(
        self,
        tool_func,
        *args,
        tool_name: str = "unknown",
        **kwargs,
    ) -> tuple[Any, bool]:
        """
        Run a tool function safely with error handling.

        Args:
            tool_func: Async function to call
            *args: Positional arguments
            tool_name: Name for logging
            **kwargs: Keyword arguments

        Returns:
            Tuple of (result, success)
        """
        try:
            result = await tool_func(*args, **kwargs)
            logger.debug(
                "Tool executed successfully",
                tool=tool_name,
            )
            return result, True
        except Exception as e:
            logger.warning(
                "Tool execution failed",
                tool=tool_name,
                error=str(e),
            )
            return None, False

    async def run_tools_parallel(
        self,
        tools: list[tuple[str, Any, tuple, dict]],
    ) -> dict[str, Any]:
        """
        Run multiple tools in parallel.

        Args:
            tools: List of (name, func, args, kwargs) tuples

        Returns:
            Dict mapping tool name to result
        """
        import asyncio

        async def run_one(name: str, func, args: tuple, kwargs: dict):
            result, success = await self.run_tool_safely(
                func, *args, tool_name=name, **kwargs
            )
            return name, result, success

        tasks = [
            run_one(name, func, args, kwargs)
            for name, func, args, kwargs in tools
        ]

        results = await asyncio.gather(*tasks)

        return {
            name: result
            for name, result, success in results
            if success
        }
