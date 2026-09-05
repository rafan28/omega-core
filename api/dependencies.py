"""
Dependency injection for FastAPI routes.

Each function returns the shared component instance from api/main.py.
Routes use these via FastAPI's Depends() system.
"""


def get_memory():
    """Get the shared Memory instance."""
    from api.main import memory
    return memory


def get_pipeline():
    """Get the shared EmbeddingPipeline instance."""
    from api.main import pipeline
    return pipeline


def get_context_builder():
    """Get the shared ContextBuilder instance."""
    from api.main import context_builder
    return context_builder


def get_summarizer():
    """Get the shared DailySummarizer instance."""
    from api.main import summarizer
    return summarizer


def get_tracker():
    """Get the shared ActivityTracker instance."""
    from api.main import tracker
    return tracker


def get_project_manager():
    """Get the shared ProjectManager instance."""
    from api.main import project_manager
    return project_manager


def get_workspace_manager():
    """Get the shared WorkspaceManager instance."""
    from api.main import workspace_manager
    return workspace_manager


def get_dispatcher():
    """Get the shared ActionDispatcher instance."""
    from api.main import dispatcher
    return dispatcher


def get_privacy_manager():
    """Get the shared PrivacyManager instance."""
    from api.main import privacy_manager
    return privacy_manager


def get_retention():
    """Get the shared MemoryRetention instance."""
    from api.main import retention
    return retention