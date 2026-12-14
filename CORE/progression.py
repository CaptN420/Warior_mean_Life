"""Warrior progression: experience, levels, level-up events and derived stat bonuses.

Design rules (economy & progression brief):
- Level progression NEVER mutates genome trait values. Level bonuses are
  additive modifiers derived from the genome at recalculation time, so a
  warrior's genetic identity is preserved forever.
- The XP curve is deterministic and monotonic; the level is capped at MAX_LEVEL.
- Every XP award returns a structured event (gained amount, levels gained,
  new level) so tests, the UI and the ledger can verify what happened.
- Stat recalculation is idempotent: max stats are always recomputed from
  genome traits + level bonus, never incrementally.
"""
from __future__ import annotations

import time
from typing import Any, Dict, Tuple

MAX_LEVEL = 50

# XP sources (structured so events are auditable)
XP_SOURCE_COMBAT = "combat"          # damage dealt in combat
XP_SOURCE_KILL = "kill"              # finishing blow
XP_SOURCE_EXPEDITION = "expedition"  # mission success / survival
XP_SOURCE_TRAINING = "training"      # arena training vs generated opponents

# Additive per-level bonuses on top of genome-derived stats
LEVEL_HP_BONUS = 8.0    # per level above 1
LEVEL_STA_BONUS = 4.0
LEVEL_MANA_BONUS = 5.0


def xp_to_next_level(level: int) -> int:
    """XP required to advance FROM `level` to `level + 1` (deterministic)."""
    if level < 1:
        raise ValueError("Level must be >= 1")
    if level >= MAX_LEVEL:
        return 0  # capped: no further XP requirement
    return 100 + (level - 1) * 50


def cumulative_xp(level: int) -> int:
    """Total XP required to REACH `level` (level 1 = 0)."""
    return sum(xp_to_next_level(l) for l in range(1, level))


def new_progression() -> Dict[str, Any]:
    """Fresh progression record for a level-1 warrior."""
    return {"level": 1, "xp": 0, "total_xp": 0, "level_history": [], "sources": {}}


def ensure_progression(warrior) -> Dict[str, Any]:
    """Return (and lazily initialize) the warrior's progression record."""
    prog = getattr(warrior, "progression", None)
    if not isinstance(prog, dict) or not prog:
        prog = new_progression()
        warrior.progression = prog
    prog.setdefault("level", 1)
    prog.setdefault("xp", 0)
    prog.setdefault("total_xp", 0)
    prog.setdefault("level_history", [])
    prog.setdefault("sources", {})
    return prog


def derive_max_stats(warrior) -> Tuple[float, float, float]:
    """Max health/stamina/mana from genome traits + level bonus. Idempotent."""
    traits = getattr(warrior.genome, "traits", {}) or {}
    endurance = float(traits["endurance"].value) if "endurance" in traits else 0.5
    intelligence = float(traits["intelligence"].value) if "intelligence" in traits else 0.5
    level = int(ensure_progression(warrior)["level"])
    bonus = max(0, level - 1)
    max_health = 50.0 + endurance * 100.0 + bonus * LEVEL_HP_BONUS
    max_stamina = 100.0 + endurance * 50.0 + bonus * LEVEL_STA_BONUS
    max_mana = 50.0 + intelligence * 100.0 + bonus * LEVEL_MANA_BONUS
    return max_health, max_stamina, max_mana


def recalculate_stats(warrior) -> Dict[str, Any]:
    """Recompute max stats from genome + level. Never lowers current resources
    below zero; never touches genome trait values."""
    prog = ensure_progression(warrior)
    max_health, max_stamina, max_mana = derive_max_stats(warrior)
    warrior.max_health = max_health
    warrior.max_stamina = max_stamina
    warrior.max_mana = max_mana
    warrior.health = min(warrior.health, max_health)
    warrior.stamina = min(warrior.stamina, max_stamina)
    warrior.mana = min(warrior.mana, max_mana)
    return {"level": prog["level"], "max_health": max_health,
            "max_stamina": max_stamina, "max_mana": max_mana}


def award_xp(warrior, amount: float, source: str = XP_SOURCE_COMBAT,
             note: str = "") -> Dict[str, Any]:
    """Add XP, process level-ups, recalculate stats. Returns a structured event."""
    amount = float(amount)
    if amount < 0:
        raise ValueError("XP amount must be >= 0")
    prog = ensure_progression(warrior)
    event: Dict[str, Any] = {"gained": amount, "source": source, "levels_gained": 0,
                             "level_before": prog["level"], "level_after": prog["level"]}
    if amount == 0:
        return event
    prog["xp"] += amount
    prog["total_xp"] = prog.get("total_xp", 0) + amount
    prog["sources"][source] = prog["sources"].get(source, 0) + amount
    levels_gained = 0
    while prog["level"] < MAX_LEVEL and prog["xp"] >= xp_to_next_level(prog["level"]):
        prog["xp"] -= xp_to_next_level(prog["level"])
        prog["level"] += 1
        levels_gained += 1
        prog["level_history"].append({"level": prog["level"], "source": source,
                                      "timestamp": time.time()})
    if levels_gained:
        recalculate_stats(warrior)
    event["levels_gained"] = levels_gained
    event["level_after"] = prog["level"]
    event["xp"] = prog["xp"]
    event["xp_to_next"] = xp_to_next_level(prog["level"])
    if note:
        event["note"] = note
    return event


def summary(warrior) -> Dict[str, Any]:
    """Compact progression summary for API/UI consumption."""
    prog = ensure_progression(warrior)
    level = prog["level"]
    need = xp_to_next_level(level)
    have = prog["xp"]
    return {"level": level, "xp": have, "xp_to_next": need,
            "total_xp": prog.get("total_xp", 0),
            "progress_pct": round(100.0 * have / need, 1) if need else 100.0,
            "capped": level >= MAX_LEVEL, "max_level": MAX_LEVEL}