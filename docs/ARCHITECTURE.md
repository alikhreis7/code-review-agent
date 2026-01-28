# Architecture Overview

This document describes the high-level architecture of the Code Review Agent system.

## System Components

### 1. API Layer (`src/api/`)

The API layer is built with FastAPI and provides:

- **Webhook Handler** (`webhooks.py`): Receives GitHub webhook events for pull requests
- **Reviews API** (`reviews.py`): Allows manual triggering and status checking of reviews
- **Health Endpoints** (`health.py`): Health checks for monitoring

### 2. Agent Layer (`src/agents/`)

The core intelligence of the system, consisting of specialized agents:

| Agent | Purpose | Tools Used |
|-------|---------|------------|
| **SecurityAgent** | Detect security vulnerabilities | Semgrep, Bandit, LLM |
| **StyleAgent** | Enforce coding standards | Ruff, ESLint, LLM |
| **BugAgent** | Find potential bugs | LLM analysis |
| **PerformanceAgent** | Identify performance issues | LLM analysis |
| **DocsAgent** | Check documentation quality | LLM analysis |
| **TestAgent** | Suggest missing tests | LLM analysis |
| **AggregatorAgent** | Combine and prioritize findings | LLM synthesis |
| **FormatterAgent** | Format output for GitHub | Template engine |

Each agent follows a common interface defined in `BaseAgent`:

```python
class BaseAgent(ABC):
    async def analyze(
        self,
        files: list[FileChange],
        context: dict[str, Any],
    ) -> AgentOutput:
        ...
```

### 3. Orchestration Layer (`src/orchestration/`)

Uses LangGraph to coordinate agent execution:

```
┌─────────────────────────────────────────────────────────────┐
│                    LangGraph Workflow                        │
│                                                              │
│   ┌──────────┐                                              │
│   │  Parse   │                                              │
│   │  Files   │                                              │
│   └────┬─────┘                                              │
│        │                                                     │
│        ▼                                                     │
│   ┌──────────────────────────────────────────────────────┐  │
│   │              PARALLEL AGENT EXECUTION                 │  │
│   │  Security │ Style │ Bug │ Perf │ Docs │ Test         │  │
│   └──────────────────────────┬───────────────────────────┘  │
│                              │                               │
│                              ▼                               │
│                    ┌──────────────────┐                     │
│                    │    Aggregate     │                     │
│                    └────────┬─────────┘                     │
│                             │                                │
│                             ▼                                │
│                    ┌──────────────────┐                     │
│                    │     Format       │                     │
│                    └──────────────────┘                     │
└─────────────────────────────────────────────────────────────┘
```

### 4. Tools Layer (`src/tools/`)

Wrappers for external tools and services:

- **GitHubClient**: GitHub API interactions (PR data, posting comments)
- **SemgrepRunner**: Security scanning with Semgrep
- **BanditRunner**: Python security analysis
- **RuffRunner**: Python linting
- **ESLintRunner**: JavaScript/TypeScript linting
- **DiffParser**: Parse unified diff format

### 5. Services Layer (`src/services/`)

High-level business logic:

- **GitHubService**: Orchestrates GitHub operations
- **ReviewService**: Manages the complete review lifecycle

### 6. Models Layer (`src/models/`)

Pydantic models for data validation:

- **GitHub Models**: PullRequest, FileChange, WebhookPayload
- **Finding Models**: SecurityFinding, StyleIssue, BugFinding, etc.
- **Review Models**: ReviewResult, AggregatedReview, ReviewState

## Data Flow

### 1. Webhook Flow

```
GitHub PR Event
      │
      ▼
Webhook Handler (verify signature)
      │
      ▼
Background Task (Celery)
      │
      ▼
ReviewService.review_pull_request()
      │
      ▼
GitHubService.get_pull_request_files()
      │
      ▼
ReviewGraph.run()
      │
      ▼
GitHubService.post_review()
```

### 2. Agent Execution Flow

```
ReviewGraph.run()
      │
      ├─► SecurityAgent.analyze() ─┐
      ├─► StyleAgent.analyze()    ─┼─► (parallel)
      ├─► BugAgent.analyze()      ─┤
      ├─► PerformanceAgent.analyze()─┤
      ├─► DocsAgent.analyze()     ─┤
      └─► TestAgent.analyze()     ─┘
                                   │
                                   ▼
                          AggregatorAgent.aggregate()
                                   │
                                   ▼
                          FormatterAgent.format()
                                   │
                                   ▼
                          GitHub Review Comment
```

## Security Considerations

### Authentication

- **GitHub App**: Recommended for production. Uses JWT tokens with installation access tokens.
- **Personal Access Token**: For development/testing only.

### Webhook Verification

All incoming webhooks are verified using HMAC-SHA256:

```python
def verify_signature(payload: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```

### API Key Security

- All secrets stored as environment variables
- Pydantic's `SecretStr` prevents accidental logging
- Docker secrets support for production

## Scalability

### Horizontal Scaling

- Stateless API servers can be scaled horizontally
- Celery workers can be scaled based on load
- Redis for distributed task queue

### Rate Limiting

- GitHub API rate limiting handled with exponential backoff
- Configurable concurrent review limits
- Per-repository throttling possible

## Observability

### Logging

- Structured JSON logging with `structlog`
- Correlation IDs for request tracing
- Log levels configurable per environment

### Tracing

- OpenTelemetry integration available
- Jaeger for distributed tracing
- Spans for each agent execution

### Metrics

- Review duration and success rate
- Findings by severity and category
- Agent execution times

## Extension Points

### Adding New Agents

1. Create a new agent class extending `BaseAgent`
2. Implement `analyze()` method
3. Define the system prompt
4. Register in `ReviewGraph`

### Adding New Tools

1. Create a tool wrapper in `src/tools/`
2. Implement async execution methods
3. Add to relevant agent

### Custom Finding Types

1. Define new Pydantic model in `src/models/findings.py`
2. Add to agent output schema
3. Update aggregator to handle new type
