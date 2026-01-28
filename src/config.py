"""
Configuration management for Code Review Agent.

Uses Pydantic Settings for type-safe configuration with environment variable support.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # =========================================================================
    # GitHub Configuration
    # =========================================================================
    github_app_id: int = Field(default=0, description="GitHub App ID")
    github_private_key_path: Path = Field(
        default=Path("/secrets/github-key.pem"),
        description="Path to GitHub App private key",
    )
    github_webhook_secret: SecretStr = Field(
        default=SecretStr(""),
        description="GitHub webhook secret for payload verification",
    )
    github_token: SecretStr | None = Field(
        default=None,
        description="GitHub Personal Access Token (alternative to App auth)",
    )

    # =========================================================================
    # OpenAI Configuration
    # =========================================================================
    openai_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="OpenAI API key",
    )
    openai_model: str = Field(
        default="gpt-4o",
        description="OpenAI model to use for agents",
    )
    openai_temperature: float = Field(
        default=0.1,
        ge=0.0,
        le=2.0,
        description="Temperature for LLM responses",
    )
    openai_max_tokens: int = Field(
        default=4096,
        ge=1,
        le=128000,
        description="Maximum tokens for LLM responses",
    )

    # =========================================================================
    # Redis Configuration
    # =========================================================================
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL",
    )

    # =========================================================================
    # Application Settings
    # =========================================================================
    app_env: Literal["development", "staging", "production"] = Field(
        default="development",
        description="Application environment",
    )
    app_debug: bool = Field(
        default=False,
        description="Enable debug mode",
    )
    app_host: str = Field(
        default="0.0.0.0",
        description="Host to bind the application",
    )
    app_port: int = Field(
        default=8000,
        ge=1,
        le=65535,
        description="Port to bind the application",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Logging level",
    )

    # =========================================================================
    # Agent Feature Flags
    # =========================================================================
    enable_security_agent: bool = Field(default=True)
    enable_style_agent: bool = Field(default=True)
    enable_bug_agent: bool = Field(default=True)
    enable_performance_agent: bool = Field(default=True)
    enable_docs_agent: bool = Field(default=True)
    enable_test_agent: bool = Field(default=True)

    # =========================================================================
    # Review Thresholds
    # =========================================================================
    auto_approve_max_issues: int = Field(
        default=0,
        ge=0,
        description="Maximum issues before blocking auto-approve",
    )
    block_on_critical: bool = Field(
        default=True,
        description="Block PR on critical severity issues",
    )
    block_on_high: bool = Field(
        default=False,
        description="Block PR on high severity issues",
    )
    min_confidence_threshold: float = Field(
        default=0.7,
        ge=0.0,
        le=1.0,
        description="Minimum confidence threshold for findings",
    )
    max_files_per_pr: int = Field(
        default=100,
        ge=1,
        description="Maximum files to process in a single PR",
    )

    # =========================================================================
    # Rate Limiting
    # =========================================================================
    max_concurrent_reviews: int = Field(
        default=5,
        ge=1,
        description="Maximum concurrent reviews",
    )
    github_rate_limit: int = Field(
        default=30,
        ge=1,
        description="Rate limit for GitHub API calls per minute",
    )

    # =========================================================================
    # Observability
    # =========================================================================
    otel_endpoint: str = Field(
        default="http://localhost:4317",
        description="OpenTelemetry collector endpoint",
    )
    otel_service_name: str = Field(
        default="code-review-agent",
        description="Service name for tracing",
    )
    enable_tracing: bool = Field(
        default=False,
        description="Enable distributed tracing",
    )

    # =========================================================================
    # Tool Paths
    # =========================================================================
    semgrep_path: str = Field(default="semgrep")
    bandit_path: str = Field(default="bandit")
    ruff_path: str = Field(default="ruff")
    eslint_path: str = Field(default="eslint")

    # =========================================================================
    # Security
    # =========================================================================
    secret_key: SecretStr = Field(
        default=SecretStr("change-me-in-production"),
        description="Secret key for JWT tokens",
    )
    cors_origins: list[str] = Field(
        default=["http://localhost:3000"],
        description="Allowed CORS origins",
    )

    @field_validator("github_private_key_path", mode="before")
    @classmethod
    def validate_path(cls, v: str | Path) -> Path:
        """Convert string path to Path object."""
        return Path(v) if isinstance(v, str) else v

    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        """Check if running in development environment."""
        return self.app_env == "development"

    def get_enabled_agents(self) -> list[str]:
        """Get list of enabled agent names."""
        agents = []
        if self.enable_security_agent:
            agents.append("security")
        if self.enable_style_agent:
            agents.append("style")
        if self.enable_bug_agent:
            agents.append("bug")
        if self.enable_performance_agent:
            agents.append("performance")
        if self.enable_docs_agent:
            agents.append("docs")
        if self.enable_test_agent:
            agents.append("test")
        return agents


@lru_cache
def get_settings() -> Settings:
    """
    Get cached settings instance.

    Uses LRU cache to ensure settings are only loaded once.
    """
    return Settings()


# Convenience alias
settings = get_settings()
