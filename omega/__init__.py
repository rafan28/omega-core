"""
Omega Core — unified backend package.

Layout (target architecture):
    omega/
      router.py          — query router: SEARCH / ACTION / AI / MEMORY
      service.py         — OmegaService facade used by the API layer
      history.py         — action history, usage counts, undo
      ai/                — planner + prompts (LLM, local Ollama)
      computer/          — deterministic computer-control tools + executor
      search/            — desktop launcher search service

Everything here is local-first: no cloud calls, no telemetry.
"""

__version__ = "2.0.0"
