# 🤖 Code Review Agent

<div align="center">

![Code Review Agent Dashboard](assets/dashboard.png)

**AI-Powered Pull Request Analysis System**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.109+-green.svg)](https://fastapi.tiangolo.com/)
[![LangChain](https://img.shields.io/badge/LangChain-0.1+-orange.svg)](https://langchain.com/)
[![OpenAI GPT-4](https://img.shields.io/badge/OpenAI-GPT--4o-purple.svg)](https://openai.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

[Features](#-features) • [Architecture](#-architecture) • [Quick Start](#-quick-start) • [Configuration](#-configuration) • [API](#-api-reference)

</div>

---

## 🎯 Overview

**Code Review Agent** is a sophisticated multi-agent GenAI system that automatically reviews pull requests for security vulnerabilities, code quality issues, and best practice violations. It leverages the power of **GPT-4o** and **LangGraph** to run multiple specialized AI agents in parallel, providing comprehensive code analysis in seconds.

The system posts structured, actionable feedback as GitHub comments with severity ratings, fix suggestions, and code examples—helping teams catch issues before they reach production.

### 💡 Why Code Review Agent?

- **Reduces code review bottlenecks by 40-60%** - Automate the tedious parts of code review
- **Catches security issues before human review** - AI-powered vulnerability detection
- **Enforces consistent coding standards** - Automated style and best practice checks
- **Provides learning feedback** - Educational suggestions help developers improve

---

## ✨ Features

### 🔒 Multi-Agent Analysis System

The system deploys **6 specialized AI agents** that run in parallel:

| Agent | Purpose | What It Detects |
|-------|---------|-----------------|
| **🛡️ Security Agent** | Vulnerability Detection | SQL injection, XSS, command injection, hardcoded secrets, insecure crypto |
| **🎨 Style Agent** | Code Quality | Naming conventions, code organization, linting issues, best practices |
| **🐛 Bug Agent** | Bug Detection | Null references, off-by-one errors, race conditions, logic errors |
| **⚡ Performance Agent** | Performance Analysis | N+1 queries, O(n²) loops, memory leaks, blocking calls |
| **📚 Docs Agent** | Documentation Review | Missing docstrings, outdated comments, incomplete docs |
| **🧪 Test Agent** | Test Coverage | Missing tests, untested code paths, edge cases |

### 🎨 Modern Web Dashboard

- **Glassmorphism UI** with animated gradient backgrounds
- **Real-time status updates** during analysis
- **Interactive findings explorer** with expandable details
- **Severity-based organization** (Critical, High, Medium, Low)
- **One-click analysis** for any GitHub PR

### 🔗 GitHub Integration

- **Webhook support** for automatic PR reviews
- **Manual trigger API** for on-demand analysis
- **Inline comments** on specific lines of code
- **Review status** (Approve, Request Changes, Comment)

### 🛠️ External Tool Integration

- **Semgrep** - SAST for security scanning
- **Bandit** - Python-specific security analysis
- **Ruff** - Ultra-fast Python linting
- **ESLint** - JavaScript/TypeScript linting

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              GITHUB                                          │
│  ┌──────────┐                                         ┌──────────────────┐  │
│  │   PR     │ ─── webhook ───►                   ◄─── │  Review Comment  │  │
│  │ Created  │                                         │     Posted       │  │
│  └──────────┘                                         └──────────────────┘  │
└───────┬─────────────────────────────────────────────────────▲───────────────┘
        │                                                     │
        ▼                                                     │
┌─────────────────────────────────────────────────────────────┴───────────────┐
│                        CODE REVIEW AGENT SYSTEM                              │
│                                                                              │
│  ┌─────────────┐     ┌─────────────────────────────────────────────────┐   │
│  │   FastAPI   │────►│              ORCHESTRATOR (LangGraph)            │   │
│  │   Webhook   │     │                                                  │   │
│  └─────────────┘     │  ┌─────────────────────────────────────────┐   │   │
│                      │  │         PARALLEL REVIEW AGENTS          │   │   │
│                      │  │                                         │   │   │
│                      │  │ ┌──────────┐ ┌──────────┐ ┌──────────┐ │   │   │
│                      │  │ │ Security │ │  Style   │ │   Bug    │ │   │   │
│                      │  │ │  Agent   │ │  Agent   │ │  Agent   │ │   │   │
│                      │  │ └──────────┘ └──────────┘ └──────────┘ │   │   │
│                      │  │ ┌──────────┐ ┌──────────┐ ┌──────────┐ │   │   │
│                      │  │ │   Perf   │ │   Docs   │ │   Test   │ │   │   │
│                      │  │ │  Agent   │ │  Agent   │ │  Agent   │ │   │   │
│                      │  │ └──────────┘ └──────────┘ └──────────┘ │   │   │
│                      │  └─────────────────────────────────────────┘   │   │
│                      │                      │                          │   │
│                      │                      ▼                          │   │
│                      │  ┌─────────────────────────────────────────┐   │   │
│                      │  │           AGGREGATOR AGENT              │   │   │
│                      │  │   • Deduplicates findings               │   │   │
│                      │  │   • Prioritizes by severity             │   │   │
│                      │  │   • Generates summary                   │   │   │
│                      │  └─────────────────────────────────────────┘   │   │
│                      │                      │                          │   │
│                      │                      ▼                          │   │
│                      │  ┌─────────────────────────────────────────┐   │   │
│                      │  │           FORMATTER AGENT               │   │   │
│                      │  │   • GitHub-flavored markdown            │   │   │
│                      │  │   • Severity badges & emojis            │   │   │
│                      │  │   • Code suggestions                    │   │   │
│                      │  └─────────────────────────────────────────┘   │   │
│                      └─────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────────┘
```

### Technology Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| **Language** | Python 3.11+ | Async support, type hints |
| **Agent Orchestration** | LangGraph | Parallel execution, state management |
| **LLM Framework** | LangChain | Tool abstractions, prompt management |
| **LLM Provider** | OpenAI GPT-4o | Code understanding, analysis |
| **Data Validation** | Pydantic 2.x | Structured outputs, type safety |
| **Web Framework** | FastAPI | Async webhooks, REST API |
| **Task Queue** | Celery + Redis | Background processing |

---

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- OpenAI API key
- GitHub App (for webhook integration) or Personal Access Token

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/code-review-agent.git
cd code-review-agent

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env
```

### Configuration

Edit `.env` with your credentials:

```bash
# Required
OPENAI_API_KEY=sk-your-api-key-here

# GitHub Authentication (choose one)
# Option 1: GitHub App (recommended)
GITHUB_APP_ID=your-app-id
GITHUB_PRIVATE_KEY_PATH=./secrets/github-private-key.pem
GITHUB_WEBHOOK_SECRET=your-webhook-secret

# Option 2: Personal Access Token
GITHUB_TOKEN=ghp_your_token_here
```

### Running the Application

```bash
# Start the server
uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload

# Or use the Makefile
make dev
```

Open http://localhost:8000 in your browser to access the dashboard.

### Using Docker

```bash
# Build and start all services
docker-compose up -d

# View logs
docker-compose logs -f api
```

---

## 📖 How It Works

### 1. Trigger a Review

Reviews can be triggered in two ways:

**Via GitHub Webhook** (Automatic)
- When a PR is opened, updated, or reopened
- GitHub sends a webhook to `/webhooks/github`
- The system automatically starts the analysis

**Via Web Dashboard** (Manual)
- Enter the repository name (e.g., `facebook/react`)
- Enter the PR number
- Click "Start Analysis"

### 2. Parallel Agent Execution

The LangGraph orchestrator runs all 6 agents simultaneously:

1. **Parse Files** - Extract changed files and diffs from the PR
2. **Run Agents** - Each agent analyzes the code in parallel:
   - Security Agent runs Semgrep + Bandit + LLM analysis
   - Style Agent runs Ruff/ESLint + LLM analysis
   - Other agents perform LLM-based analysis
3. **Aggregate Results** - Combine, deduplicate, and prioritize findings
4. **Format Output** - Generate GitHub-flavored markdown

### 3. Review Output

The system produces:

- **Summary** with issue counts by severity
- **Detailed findings** with:
  - File location and line number
  - Clear description of the issue
  - Suggested fix with code examples
  - Confidence score
- **Positive feedback** highlighting good practices
- **Assessment** (Approve / Request Changes / Comment)

---

## 📡 API Reference

### Webhook Endpoint

```http
POST /webhooks/github
```

Receives GitHub pull request events.

### Manual Review

```http
POST /api/v1/reviews
Content-Type: application/json

{
  "repo": "owner/repo",
  "pr_number": 123,
  "options": {
    "agents": ["security", "style", "bug"],
    "severity_threshold": "medium"
  }
}
```

### Review Status

```http
GET /api/v1/reviews/{review_id}
```

### Review Details

```http
GET /api/v1/reviews/{review_id}/details
```

### Health Check

```http
GET /health
```

---

## ⚙️ Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `OPENAI_API_KEY` | OpenAI API key | Required |
| `OPENAI_MODEL` | Model to use | `gpt-4o` |
| `GITHUB_APP_ID` | GitHub App ID | - |
| `GITHUB_WEBHOOK_SECRET` | Webhook signature secret | - |
| `ENABLE_SECURITY_AGENT` | Enable security scanning | `true` |
| `ENABLE_STYLE_AGENT` | Enable style checking | `true` |
| `ENABLE_BUG_AGENT` | Enable bug detection | `true` |
| `ENABLE_PERFORMANCE_AGENT` | Enable performance analysis | `true` |
| `ENABLE_DOCS_AGENT` | Enable documentation review | `true` |
| `ENABLE_TEST_AGENT` | Enable test suggestions | `true` |
| `BLOCK_ON_CRITICAL` | Block PR on critical issues | `true` |
| `BLOCK_ON_HIGH` | Block PR on high issues | `false` |
| `MAX_FILES_PER_PR` | Max files to analyze | `100` |

---

## 📁 Project Structure

```
code-review-agent/
├── src/
│   ├── api/                 # FastAPI endpoints
│   │   ├── webhooks.py      # GitHub webhook handlers
│   │   ├── reviews.py       # Review API endpoints
│   │   └── health.py        # Health checks
│   ├── agents/              # AI Review Agents
│   │   ├── base.py          # Base agent class
│   │   ├── security.py      # Security vulnerability detection
│   │   ├── style.py         # Code style analysis
│   │   ├── bugs.py          # Bug detection
│   │   ├── performance.py   # Performance analysis
│   │   ├── docs.py          # Documentation review
│   │   ├── tests.py         # Test coverage analysis
│   │   ├── aggregator.py    # Finding aggregation
│   │   └── formatter.py     # GitHub markdown formatting
│   ├── orchestration/       # LangGraph workflow
│   │   └── graph.py         # Review orchestration
│   ├── tools/               # External tool wrappers
│   │   ├── github.py        # GitHub API client
│   │   ├── semgrep.py       # Semgrep runner
│   │   ├── bandit.py        # Bandit runner
│   │   ├── linters.py       # Ruff/ESLint runners
│   │   └── parsers.py       # Diff parsers
│   ├── models/              # Pydantic schemas
│   │   ├── github.py        # GitHub data models
│   │   ├── findings.py      # Finding schemas
│   │   └── review.py        # Review schemas
│   ├── services/            # Business logic
│   │   ├── github_service.py
│   │   └── review_service.py
│   ├── config.py            # Settings management
│   └── main.py              # FastAPI application
├── static/                  # Web dashboard
│   └── index.html           # Single-page app
├── tests/                   # Test suite
├── docs/                    # Documentation
├── docker-compose.yml       # Docker deployment
├── Dockerfile
├── Makefile
├── pyproject.toml
└── requirements.txt
```

---

## 🧪 Testing

```bash
# Run all tests
make test

# Run with coverage
pytest --cov=src --cov-report=html

# Run specific test file
pytest tests/test_agents/test_security.py -v
```

---

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- [LangChain](https://github.com/langchain-ai/langchain) - LLM application framework
- [LangGraph](https://github.com/langchain-ai/langgraph) - Agent orchestration
- [OpenAI](https://openai.com/) - GPT-4o model
- [Semgrep](https://semgrep.dev/) - Security scanning
- [Ruff](https://github.com/astral-sh/ruff) - Python linting

---

<div align="center">

**Built with ❤️ using AI**

[⬆ Back to Top](#-code-review-agent)

</div>
