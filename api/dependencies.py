"""
Dependency injection for FastAPI routes.
Each function returns the shared component instance from api/main.py.
Routes use these via FastAPI's Depends() system.
"""

def get_memory():
    from api.main import memory
    return memory

def get_pipeline():
    from api.main import pipeline
    return pipeline

def get_context_builder():
    from api.main import context_builder
    return context_builder

def get_summarizer():
    from api.main import summarizer
    return summarizer

def get_tracker():
    from api.main import tracker
    return tracker

def get_project_manager():
    from api.main import project_manager
    return project_manager