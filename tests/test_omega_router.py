"""Tests for the Omega query router and search scoring."""

from omega.router import route, Mode


class TestRouter:
    def test_empty_is_search(self):
        assert route("") == Mode.SEARCH
        assert route("   ") == Mode.SEARCH

    def test_single_token_is_search(self):
        assert route("vscode") == Mode.SEARCH
        assert route("chrome") == Mode.SEARCH

    def test_action_phrases(self):
        assert route("open vs code and terminal") == Mode.ACTION
        assert route("close spotify") == Mode.ACTION
        assert route("mute my computer") == Mode.ACTION
        assert route("take a screenshot") == Mode.ACTION
        assert route("create a folder called Projects") == Mode.ACTION
        assert route("activate study mode") == Mode.ACTION
        assert route("gaming mode") == Mode.ACTION

    def test_memory_questions(self):
        assert route("what was I working on yesterday?") == Mode.MEMORY
        assert route("what did I do this morning") == Mode.MEMORY
        assert route("show my recent activity") == Mode.MEMORY

    def test_ai_questions(self):
        assert route("how does photosynthesis work") == Mode.AI
        assert route("what is a kernel panic") == Mode.AI

    def test_urls_and_paths_are_search(self):
        assert route("https://github.com") == Mode.SEARCH
        assert route("C:/Users/me/report.pdf") == Mode.SEARCH
