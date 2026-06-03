# Contributing to lti-provider

Thank you for your interest in contributing! This document explains how to set up a local development environment and submit changes.

## Prerequisites

- **Python 3.13+**
- **[uv](https://docs.astral.sh/uv/)** package manager
- **PostgreSQL** (local instance or Docker)
- A **Canvas LMS** instance for integration testing (or the free Canvas sandbox)

## Getting Started

```bash
# 1. Fork and clone the repository
git clone https://github.com/<your-username>/lti-provider.git
cd lti-provider

# 2. Install dependencies
uv sync

# 3. Copy and fill in credentials
cp .env.example .env
# Edit .env with your database URL and LTI credentials

# 4. Start the development server
uv run uvicorn app.main:app --reload
```

## Development Workflow

### Running the Server

```bash
uv run uvicorn app.main:app --reload --port 8000
```

For local testing with Canvas, expose your server via ngrok:

```bash
ngrok http 8000
```

### Linting and Formatting

Pre-commit hooks run ruff automatically. To run manually:

```bash
uv run ruff check .
uv run ruff format .
```

### Type Checking

```bash
uv run mypy app/
```

### Running Tests

```bash
uv run pytest
```

## Code Style

- Follow existing patterns in the codebase.
- Use type hints for all function signatures.
- Use Pydantic `BaseModel` / `BaseSettings` for configuration and request models.
- Keep route handlers thin — business logic belongs in `app/services/`.

## Submitting Changes

### Branch Naming

Use descriptive branch names:

```
feat/add-deep-linking
fix/jwt-validation-expiry
docs/update-canvas-setup
```

### Commit Messages

Follow [Conventional Commits](https://www.conventionalcommits.org/):

```
feat: add LTI deep linking response endpoint
fix: handle expired nonce in OIDC login
docs: clarify Canvas developer key setup
chore: bump fastapi to 0.115.7
```

### Pull Request Checklist

Before submitting a PR, verify:

- [ ] `uv sync` completes without errors
- [ ] `uv run ruff check .` passes with no warnings
- [ ] `uv run mypy app/` passes (or new type: ignore comments are justified)
- [ ] New endpoints have corresponding test coverage
- [ ] No secrets or `.env` values are committed
- [ ] `CHANGELOG.md` is updated under `[Unreleased]` if user-facing

### Pull Request Process

1. Create a feature branch from `main`.
2. Make your changes with clear, focused commits.
3. Open a pull request against `main`.
4. Fill in the PR description with a summary and test plan.
5. Address reviewer feedback.

## Questions?

Open an issue if you have questions about contributing. We're happy to help!
