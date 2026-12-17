"""Genome Discovery — an ISOLATED AI research mode for Warrior Road Life.

This package is deliberately separated from the real game. It runs its own
Simulation and its own storage file, and never touches the live world state
(`world.json`, the Ludus roster, the Shared Vault). The single controlled
bridge back to the real game is an explicit, gated import of a *discovered
genome* into the Ludus (see `main.py` routes under `/api/genome-discovery/`).

User-facing name: **Genome Discovery**. The internal package is `AI_RESEARCH`.
"""
from __future__ import annotations

from .llm_client import (LLMClient, LLMError, resolve_llm_from_env, PROVIDERS,
                         load_project_env)
from .sandbox import (GenomeDiscoverySandbox, DiscoveredGenome, SandboxError,
                      LLMUnavailable)
from .arena import AIArena, ArenaError, Combatant, BOT_ARCHETYPES

__all__ = [
    "LLMClient", "LLMError", "resolve_llm_from_env", "PROVIDERS", "load_project_env",
    "GenomeDiscoverySandbox", "DiscoveredGenome", "SandboxError", "LLMUnavailable",
    "AIArena", "ArenaError", "Combatant", "BOT_ARCHETYPES",
]