"""
LangGraph workflow for coordinating the code review process.

Implements a parallel execution graph where multiple review agents
run concurrently, followed by aggregation and formatting.
"""

import asyncio
from typing import Any, Literal, TypedDict

import structlog
from langgraph.graph import END, StateGraph

from src.agents import (
    AggregatorAgent,
    BugAgent,
    DocsAgent,
    FormatterAgent,
    PerformanceAgent,
    SecurityAgent,
    StyleAgent,
    TestAgent,
)
from src.config import settings
from src.models.github import FileChange
from src.models.review import (
    AgentOutput,
    AggregatedReview,
    BugAgentOutput,
    DocsAgentOutput,
    PerformanceAgentOutput,
    ReviewState,
    SecurityAgentOutput,
    StyleAgentOutput,
    TestAgentOutput,
)

logger = structlog.get_logger(__name__)


class GraphState(TypedDict):
    """State object passed through the LangGraph workflow."""

    # Input
    repo: str
    pr_number: int
    commit_sha: str
    files: list[dict[str, Any]]
    context: dict[str, Any]

    # Processing state
    current_step: str
    agents_completed: list[str]
    errors: list[str]

    # Agent outputs
    security_output: SecurityAgentOutput | None
    style_output: StyleAgentOutput | None
    bug_output: BugAgentOutput | None
    performance_output: PerformanceAgentOutput | None
    docs_output: DocsAgentOutput | None
    test_output: TestAgentOutput | None

    # Final outputs
    aggregated_review: AggregatedReview | None
    formatted_comment: str | None


class ReviewGraph:
    """
    LangGraph-based orchestrator for the code review workflow.

    Coordinates parallel execution of review agents and manages
    the overall review process.
    """

    def __init__(self):
        """Initialize the review graph and agents."""
        # Initialize agents based on settings
        self.security_agent = SecurityAgent() if settings.enable_security_agent else None
        self.style_agent = StyleAgent() if settings.enable_style_agent else None
        self.bug_agent = BugAgent() if settings.enable_bug_agent else None
        self.performance_agent = PerformanceAgent() if settings.enable_performance_agent else None
        self.docs_agent = DocsAgent() if settings.enable_docs_agent else None
        self.test_agent = TestAgent() if settings.enable_test_agent else None

        # Always need aggregator and formatter
        self.aggregator_agent = AggregatorAgent()
        self.formatter_agent = FormatterAgent()

        # Build the graph
        self.graph = self._build_graph()

        logger.info(
            "ReviewGraph initialized",
            enabled_agents=settings.get_enabled_agents(),
        )

    def _build_graph(self) -> StateGraph:
        """Build the LangGraph workflow."""
        # Create graph with state schema
        graph = StateGraph(GraphState)

        # Add nodes
        graph.add_node("parse_files", self._parse_files)
        graph.add_node("run_agents", self._run_agents_parallel)
        graph.add_node("aggregate", self._aggregate_results)
        graph.add_node("format", self._format_output)

        # Define edges
        graph.set_entry_point("parse_files")
        graph.add_edge("parse_files", "run_agents")
        graph.add_edge("run_agents", "aggregate")
        graph.add_edge("aggregate", "format")
        graph.add_edge("format", END)

        return graph.compile()

    async def _parse_files(self, state: GraphState) -> GraphState:
        """Parse and prepare files for analysis."""
        logger.info(
            "Parsing files",
            repo=state["repo"],
            pr_number=state["pr_number"],
            file_count=len(state["files"]),
        )

        state["current_step"] = "parse_files"

        # Convert file dicts to FileChange objects if needed
        # Files are already validated at this point

        return state

    async def _run_agents_parallel(self, state: GraphState) -> GraphState:
        """Run all enabled agents in parallel."""
        logger.info(
            "Running agents in parallel",
            enabled=settings.get_enabled_agents(),
        )

        state["current_step"] = "run_agents"

        # Convert file dicts to FileChange objects
        files = [FileChange(**f) for f in state["files"]]
        context = state["context"]

        # Create tasks for all enabled agents
        tasks = []

        if self.security_agent:
            tasks.append(("security", self._run_security(files, context)))
        if self.style_agent:
            tasks.append(("style", self._run_style(files, context)))
        if self.bug_agent:
            tasks.append(("bug", self._run_bug(files, context)))
        if self.performance_agent:
            tasks.append(("performance", self._run_performance(files, context)))
        if self.docs_agent:
            tasks.append(("docs", self._run_docs(files, context)))
        if self.test_agent:
            tasks.append(("test", self._run_test(files, context)))

        # Run all tasks in parallel
        if tasks:
            results = await asyncio.gather(
                *[task for _, task in tasks],
                return_exceptions=True,
            )

            # Process results
            for (agent_name, _), result in zip(tasks, results):
                if isinstance(result, Exception):
                    logger.error(
                        "Agent failed",
                        agent=agent_name,
                        error=str(result),
                    )
                    state["errors"].append(f"{agent_name}: {str(result)}")
                else:
                    # Store result in state
                    state[f"{agent_name}_output"] = result
                    state["agents_completed"].append(agent_name)

        logger.info(
            "Agents completed",
            completed=state["agents_completed"],
            errors=len(state["errors"]),
        )

        return state

    async def _run_security(
        self, files: list[FileChange], context: dict[str, Any]
    ) -> SecurityAgentOutput:
        """Run security agent."""
        return await self.security_agent.analyze(files, context)

    async def _run_style(
        self, files: list[FileChange], context: dict[str, Any]
    ) -> StyleAgentOutput:
        """Run style agent."""
        return await self.style_agent.analyze(files, context)

    async def _run_bug(
        self, files: list[FileChange], context: dict[str, Any]
    ) -> BugAgentOutput:
        """Run bug detection agent."""
        return await self.bug_agent.analyze(files, context)

    async def _run_performance(
        self, files: list[FileChange], context: dict[str, Any]
    ) -> PerformanceAgentOutput:
        """Run performance agent."""
        return await self.performance_agent.analyze(files, context)

    async def _run_docs(
        self, files: list[FileChange], context: dict[str, Any]
    ) -> DocsAgentOutput:
        """Run documentation agent."""
        return await self.docs_agent.analyze(files, context)

    async def _run_test(
        self, files: list[FileChange], context: dict[str, Any]
    ) -> TestAgentOutput:
        """Run test coverage agent."""
        return await self.test_agent.analyze(files, context)

    async def _aggregate_results(self, state: GraphState) -> GraphState:
        """Aggregate results from all agents."""
        logger.info("Aggregating results")

        state["current_step"] = "aggregate"

        # Build AgentOutput from state
        agent_outputs = AgentOutput(
            security=state.get("security_output"),
            style=state.get("style_output"),
            bugs=state.get("bug_output"),
            performance=state.get("performance_output"),
            docs=state.get("docs_output"),
            tests=state.get("test_output"),
        )

        # Run aggregation
        try:
            aggregated = await self.aggregator_agent.aggregate(
                agent_outputs,
                state["context"],
            )
            state["aggregated_review"] = aggregated
        except Exception as e:
            logger.error("Aggregation failed", error=str(e))
            state["errors"].append(f"aggregator: {str(e)}")

        return state

    async def _format_output(self, state: GraphState) -> GraphState:
        """Format the final output for GitHub."""
        logger.info("Formatting output")

        state["current_step"] = "format"

        if state.get("aggregated_review"):
            # Build AgentOutput for formatter
            agent_outputs = AgentOutput(
                security=state.get("security_output"),
                style=state.get("style_output"),
                bugs=state.get("bug_output"),
                performance=state.get("performance_output"),
                docs=state.get("docs_output"),
                tests=state.get("test_output"),
            )

            formatted = self.formatter_agent.format(
                state["aggregated_review"],
                agent_outputs,
            )
            state["formatted_comment"] = formatted

        return state

    async def run(
        self,
        repo: str,
        pr_number: int,
        commit_sha: str,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> GraphState:
        """
        Run the complete review workflow.

        Args:
            repo: Repository name (owner/repo)
            pr_number: Pull request number
            commit_sha: Commit SHA being reviewed
            files: List of changed files
            context: Additional context

        Returns:
            Final graph state with review results
        """
        # Convert files to dicts for state
        files_data = [f.model_dump() for f in files]

        # Initialize state
        initial_state: GraphState = {
            "repo": repo,
            "pr_number": pr_number,
            "commit_sha": commit_sha,
            "files": files_data,
            "context": context,
            "current_step": "init",
            "agents_completed": [],
            "errors": [],
            "security_output": None,
            "style_output": None,
            "bug_output": None,
            "performance_output": None,
            "docs_output": None,
            "test_output": None,
            "aggregated_review": None,
            "formatted_comment": None,
        }

        logger.info(
            "Starting review workflow",
            repo=repo,
            pr_number=pr_number,
            files=len(files),
        )

        # Run the graph
        final_state = await self.graph.ainvoke(initial_state)

        logger.info(
            "Review workflow completed",
            repo=repo,
            pr_number=pr_number,
            agents_completed=final_state["agents_completed"],
            errors=len(final_state["errors"]),
        )

        return final_state


# Module-level graph instance (lazy initialization)
_review_graph: ReviewGraph | None = None


def create_review_graph() -> ReviewGraph:
    """Create or get the review graph singleton."""
    global _review_graph
    if _review_graph is None:
        _review_graph = ReviewGraph()
    return _review_graph


async def run_review(
    repo: str,
    pr_number: int,
    commit_sha: str,
    files: list[FileChange],
    context: dict[str, Any] | None = None,
) -> GraphState:
    """
    Convenience function to run a review.

    Args:
        repo: Repository name
        pr_number: PR number
        commit_sha: Commit SHA
        files: Changed files
        context: Optional context

    Returns:
        Final graph state
    """
    graph = create_review_graph()
    return await graph.run(
        repo=repo,
        pr_number=pr_number,
        commit_sha=commit_sha,
        files=files,
        context=context or {},
    )
