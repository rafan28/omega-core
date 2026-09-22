"""Shared pytest fixtures for Omega Core tests."""

import os

import pytest

# Never let unit tests touch the local LLM: planner fallback must be
# deterministic and instant in CI/test runs.
os.environ.setdefault("JARVIS_SKIP_LLM", "1")


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    monkeypatch.setenv("JARVIS_SKIP_LLM", "1")
