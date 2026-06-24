import pytest
from jarvis.chat import JarvisChat

def test_jarvis_initializes():
    """JarvisChat should initialize without errors."""
    jarvis = JarvisChat()
    assert jarvis.model is not None
    assert jarvis.system_prompt is not None
    assert jarvis.conversation_history == []

def test_conversation_history_starts_empty():
    """History should be empty on init."""
    jarvis = JarvisChat()
    assert len(jarvis.conversation_history) == 0

def test_clear_history():
    """clear_history() should empty the conversation history."""
    jarvis = JarvisChat()
    # Manually add something to history
    jarvis.conversation_history.append({"role": "user", "content": "test"})
    assert len(jarvis.conversation_history) == 1
    jarvis.clear_history()
    assert len(jarvis.conversation_history) == 0

def test_token_estimate_empty_history():
    """Token estimate on empty history should just reflect system prompt."""
    jarvis = JarvisChat()
    estimate = jarvis.get_history_token_estimate()
    expected = len(jarvis.system_prompt) // 4
    assert estimate == expected

def test_build_messages_adds_to_history():
    """_build_messages should append user message to history."""
    jarvis = JarvisChat()
    jarvis._build_messages("hello jarvis")
    assert len(jarvis.conversation_history) == 1
    assert jarvis.conversation_history[0]["role"] == "user"
    assert jarvis.conversation_history[0]["content"] == "hello jarvis"

def test_build_messages_includes_system_prompt():
    """Message list should always start with the system prompt."""
    jarvis = JarvisChat()
    messages = jarvis._build_messages("test message")
    assert messages[0]["role"] == "system"
    assert messages[0]["content"] == jarvis.system_prompt