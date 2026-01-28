# Configuration Reference

This document describes all configuration options for the Code Review Agent system.

## Environment Variables

### Application Settings

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `APP_ENV` | string | `development` | Environment: `development`, `staging`, `production` |
| `APP_DEBUG` | bool | `false` | Enable debug mode (exposes docs, verbose errors) |
| `APP_HOST` | string | `0.0.0.0` | Host to bind the application |
| `APP_PORT` | int | `8000` | Port to bind the application |
| `LOG_LEVEL` | string | `INFO` | Logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR` |

### GitHub Configuration

| Variable | Type | Required | Description |
|----------|------|----------|-------------|
| `GITHUB_APP_ID` | int | Yes* | GitHub App ID |
| `GITHUB_PRIVATE_KEY_PATH` | path | Yes* | Path to GitHub App private key file |
| `GITHUB_WEBHOOK_SECRET` | string | Yes | Secret for webhook signature verification |
| `GITHUB_TOKEN` | string | Alt* | Personal Access Token (alternative to App auth) |

*Either GitHub App credentials OR a Personal Access Token is required.

### OpenAI Configuration

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `OPENAI_API_KEY` | string | Required | OpenAI API key |
| `OPENAI_MODEL` | string | `gpt-4o` | Model to use for analysis |
| `OPENAI_TEMPERATURE` | float | `0.1` | Temperature for LLM responses (0.0-2.0) |
| `OPENAI_MAX_TOKENS` | int | `4096` | Maximum tokens for LLM responses |

### Redis Configuration

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `REDIS_URL` | string | `redis://localhost:6379/0` | Redis connection URL |

### Agent Feature Flags

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `ENABLE_SECURITY_AGENT` | bool | `true` | Enable security vulnerability scanning |
| `ENABLE_STYLE_AGENT` | bool | `true` | Enable style/linting checks |
| `ENABLE_BUG_AGENT` | bool | `true` | Enable bug detection |
| `ENABLE_PERFORMANCE_AGENT` | bool | `true` | Enable performance analysis |
| `ENABLE_DOCS_AGENT` | bool | `true` | Enable documentation checks |
| `ENABLE_TEST_AGENT` | bool | `true` | Enable test coverage suggestions |

### Review Thresholds

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `AUTO_APPROVE_MAX_ISSUES` | int | `0` | Max issues before blocking auto-approve |
| `BLOCK_ON_CRITICAL` | bool | `true` | Block PR merge on critical issues |
| `BLOCK_ON_HIGH` | bool | `false` | Block PR merge on high severity issues |
| `MIN_CONFIDENCE_THRESHOLD` | float | `0.7` | Minimum confidence to report findings (0.0-1.0) |
| `MAX_FILES_PER_PR` | int | `100` | Maximum files to analyze per PR |

### Rate Limiting

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `MAX_CONCURRENT_REVIEWS` | int | `5` | Maximum concurrent review jobs |
| `GITHUB_RATE_LIMIT` | int | `30` | Max GitHub API calls per minute |

### Observability

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `OTEL_ENDPOINT` | string | `http://localhost:4317` | OpenTelemetry collector endpoint |
| `OTEL_SERVICE_NAME` | string | `code-review-agent` | Service name for tracing |
| `ENABLE_TRACING` | bool | `false` | Enable distributed tracing |

### Tool Paths

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `SEMGREP_PATH` | string | `semgrep` | Path to Semgrep executable |
| `BANDIT_PATH` | string | `bandit` | Path to Bandit executable |
| `RUFF_PATH` | string | `ruff` | Path to Ruff executable |
| `ESLINT_PATH` | string | `eslint` | Path to ESLint executable |

### Security

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `SECRET_KEY` | string | Required | Secret key for JWT/session tokens |
| `CORS_ORIGINS` | list | `["http://localhost:3000"]` | Allowed CORS origins |

## Configuration Examples

### Development Configuration

```bash
# .env for development
APP_ENV=development
APP_DEBUG=true
LOG_LEVEL=DEBUG

OPENAI_API_KEY=sk-dev-key
OPENAI_MODEL=gpt-4o

GITHUB_TOKEN=ghp_your_personal_token
GITHUB_WEBHOOK_SECRET=dev-secret

REDIS_URL=redis://localhost:6379/0

# Enable all agents
ENABLE_SECURITY_AGENT=true
ENABLE_STYLE_AGENT=true
ENABLE_BUG_AGENT=true
ENABLE_PERFORMANCE_AGENT=true
ENABLE_DOCS_AGENT=true
ENABLE_TEST_AGENT=true
```

### Production Configuration

```bash
# .env for production
APP_ENV=production
APP_DEBUG=false
LOG_LEVEL=INFO

OPENAI_API_KEY=sk-prod-key
OPENAI_MODEL=gpt-4o

GITHUB_APP_ID=123456
GITHUB_PRIVATE_KEY_PATH=/secrets/github-private-key.pem
GITHUB_WEBHOOK_SECRET=very-secure-secret

REDIS_URL=redis://redis-cluster:6379/0

# Strict thresholds for production
BLOCK_ON_CRITICAL=true
BLOCK_ON_HIGH=true
MIN_CONFIDENCE_THRESHOLD=0.8
MAX_FILES_PER_PR=50

# Enable tracing
ENABLE_TRACING=true
OTEL_ENDPOINT=http://jaeger:4317
```

### Minimal Configuration

```bash
# Minimum required for basic operation
OPENAI_API_KEY=sk-your-key
GITHUB_TOKEN=ghp_your_token
GITHUB_WEBHOOK_SECRET=your-secret
```

## Review Behavior Configuration

### Assessment Logic

The review assessment is determined by:

1. **APPROVE**: Given when:
   - No critical issues (if `BLOCK_ON_CRITICAL=true`)
   - No high issues (if `BLOCK_ON_HIGH=true`)
   - Total issues ≤ `AUTO_APPROVE_MAX_ISSUES`

2. **REQUEST_CHANGES**: Given when:
   - Critical issues found (if `BLOCK_ON_CRITICAL=true`)
   - High issues found (if `BLOCK_ON_HIGH=true`)

3. **COMMENT**: Given when:
   - Issues found but not blocking
   - Total issues > `AUTO_APPROVE_MAX_ISSUES`

### Confidence Filtering

Findings below `MIN_CONFIDENCE_THRESHOLD` are filtered out:

```python
# Example: With MIN_CONFIDENCE_THRESHOLD=0.7
# Finding with confidence 0.65 → Filtered out
# Finding with confidence 0.85 → Included in review
```

### File Limits

Large PRs are truncated to `MAX_FILES_PER_PR`:

```python
# Example: With MAX_FILES_PER_PR=100
# PR with 150 files → Only first 100 analyzed
# Warning logged about truncation
```

## Agent-Specific Configuration

### Security Agent

The security agent uses multiple tools:

```bash
# Disable specific tools
SEMGREP_ENABLED=false  # Not yet implemented, but planned
BANDIT_ENABLED=false   # Not yet implemented, but planned
```

### Style Agent

Configure linting rules through tool-specific configs:

- **Ruff**: Use `pyproject.toml` or `ruff.toml` in the target repository
- **ESLint**: Use `.eslintrc.js` or `eslint.config.js` in the target repository

## Advanced Configuration

### Custom Agent Prompts

Agent prompts can be customized by extending the agent classes:

```python
from src.agents.security import SecurityAgent

class CustomSecurityAgent(SecurityAgent):
    @property
    def system_prompt(self) -> str:
        return """Your custom prompt here..."""
```

### Adding Custom Severity Mappings

```python
# In your custom configuration module
CUSTOM_SEVERITY_MAP = {
    "your-rule-id": Severity.CRITICAL,
    "another-rule": Severity.HIGH,
}
```

## Troubleshooting Configuration

### Validate Configuration

```python
from src.config import settings

# Check loaded settings
print(settings.model_dump())

# Verify specific settings
assert settings.openai_api_key.get_secret_value() != ""
assert settings.github_webhook_secret.get_secret_value() != ""
```

### Common Configuration Errors

1. **"OpenAI API key not configured"**
   - Ensure `OPENAI_API_KEY` is set
   - Check for typos in the key

2. **"GitHub authentication not configured"**
   - Provide either `GITHUB_TOKEN` or `GITHUB_APP_ID` + `GITHUB_PRIVATE_KEY_PATH`

3. **"Invalid webhook signature"**
   - Ensure `GITHUB_WEBHOOK_SECRET` matches the GitHub App configuration

4. **"Connection refused" for Redis**
   - Verify Redis is running
   - Check `REDIS_URL` is correct
