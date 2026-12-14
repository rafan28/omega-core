"""
Dependency injection for FastAPI routes.

Each function returns the shared component instance from api/main.py,
triggering thread-safe on-demand initialization if a route is hit before
background startup stages finish.
"""


def get_memory():
    """Get the shared Memory instance."""
    import api.main as api_main
    return api_main.memory if api_main.memory is not None else api_main.ensure_memory()


def get_pipeline():
    """Get the shared EmbeddingPipeline instance."""
    import api.main as api_main
    return api_main.pipeline if api_main.pipeline is not None else api_main.ensure_pipeline()


def get_context_builder():
    """Get the shared ContextBuilder instance."""
    import api.main as api_main
    return api_main.context_builder if api_main.context_builder is not None else api_main.ensure_context_builder()


def get_summarizer():
    """Get the shared DailySummarizer instance."""
    import api.main as api_main
    return api_main.summarizer if api_main.summarizer is not None else api_main.ensure_summarizer()


def get_tracker():
    """Get the shared ActivityTracker instance."""
    import api.main as api_main
    return api_main.tracker if api_main.tracker is not None else api_main.ensure_tracker()


def get_project_manager():
    """Get the shared ProjectManager instance."""
    import api.main as api_main
    return api_main.project_manager if api_main.project_manager is not None else api_main.ensure_project_manager()


def get_workspace_manager():
    """Get the shared WorkspaceManager instance."""
    import api.main as api_main
    return api_main.workspace_manager if api_main.workspace_manager is not None else api_main.ensure_workspace_manager()


def get_dispatcher():
    """Get the shared ActionDispatcher instance."""
    import api.main as api_main
    return api_main.dispatcher if api_main.dispatcher is not None else api_main.ensure_dispatcher()


def get_privacy_manager():
    """Get the shared PrivacyManager instance."""
    import api.main as api_main
    return api_main.privacy_manager if api_main.privacy_manager is not None else api_main.ensure_privacy_manager()


def get_retention():
    """Get the shared MemoryRetention instance."""
    import api.main as api_main
    return api_main.retention if api_main.retention is not None else api_main.ensure_retention()
