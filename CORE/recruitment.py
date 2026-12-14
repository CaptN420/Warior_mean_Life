"""Wild gladiator recruitment pricing (master prompt economy section).

Recruiting a wild gladiator into the Ludus costs gold from the shared treasury.
The Generation Factory (crossover, breeding, genetic experiments) is 100% free
and must never charge gold — recruitment pricing lives in this module so the two
economic systems stay cleanly separated (shop/recruitment pricing is never
applied to the factory).

Design rules:
- Base recruitment price is configurable (default 50 gold).
- Final price = base + bonuses for level, combat stats, special traits/mutations,
  and rarity/classification (generation). Every coefficient is configurable via
  the RECRUIT_* environment variables or by passing an explicit config dict.
- The price is computed from the warrior's real stats and returned with an
  itemized breakdown so the UI can display it before confirmation.
- Gold is deducted atomically by the caller via the treasury (never negative,
  always recorded in the ledger with a running balance).
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

# --- Configurable pricing defaults (override via RECRUIT_* env vars) ---
DEFAULT_CONFIG: Dict[str, Any] = {
    "base_price": 50,        # base gold to recruit a wild gladiator
    "level_bonus": 10,       # gold per level above 1
    "stat_bonus": 5,         # gold multiplier on summed combat traits (0..1 each)
    "trait_bonus": 15,       # gold per special/mutated trait
    "trait_threshold": 0.8,  # trait value counted as "special"
    "generation_bonus": 5,   # gold per generation above 0 (rarer bloodline)
}

# Combat traits that drive the stat bonus.
COMBAT_TRAITS = ("strength", "agility", "endurance", "intelligence")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def get_recruit_config() -> Dict[str, Any]:
    """Effective recruitment pricing config (defaults + RECRUIT_* env overrides)."""
    cfg = dict(DEFAULT_CONFIG)
    cfg["base_price"] = _env_int("RECRUIT_BASE_PRICE", cfg["base_price"])
    cfg["level_bonus"] = _env_int("RECRUIT_LEVEL_BONUS", cfg["level_bonus"])
    cfg["stat_bonus"] = _env_int("RECRUIT_STAT_BONUS", cfg["stat_bonus"])
    cfg["trait_bonus"] = _env_int("RECRUIT_TRAIT_BONUS", cfg["trait_bonus"])
    cfg["generation_bonus"] = _env_int("RECRUIT_GENERATION_BONUS", cfg["generation_bonus"])
    cfg["trait_threshold"] = _env_float("RECRUIT_TRAIT_THRESHOLD", cfg["trait_threshold"])
    return cfg


def recruitment_price(warrior, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compute the recruitment price for a warrior with an itemized breakdown.

    Returns {"total", "base", "bonuses", "breakdown", "config"}. The total is the
    gold the treasury must hold; it is never negative.
    """
    cfg = config or get_recruit_config()
    base = max(0, int(cfg["base_price"]))
    bonuses: Dict[str, int] = {}
    breakdown: List[Dict[str, Any]] = [{"reason": "Base recruitment", "amount": base}]

    # Level bonus (progression level above 1).
    try:
        level = int(getattr(warrior, "level", 1) or 1)
    except (TypeError, ValueError):
        level = 1
    if level > 1:
        amount = (level - 1) * int(cfg["level_bonus"])
        bonuses["level"] = amount
        breakdown.append({"reason": f"Level {level}", "amount": amount})

    # Combat stat bonus (summed combat traits, each 0..1).
    stat_sum = 0.0
    for trait_name in COMBAT_TRAITS:
        trait = warrior.genome.get_trait(trait_name)
        if trait is not None:
            stat_sum += float(trait.value)
    stat_amount = int(stat_sum * float(cfg["stat_bonus"]))
    if stat_amount > 0:
        bonuses["combat_stats"] = stat_amount
        breakdown.append({"reason": "Combat stats", "amount": stat_amount})

    # Special trait / mutation bonus (traits at or above the threshold).
    special_count = 0
    for trait in warrior.genome.traits.values():
        if float(trait.value) >= float(cfg["trait_threshold"]):
            special_count += 1
    trait_amount = special_count * int(cfg["trait_bonus"])
    if trait_amount > 0:
        bonuses["special_traits"] = trait_amount
        breakdown.append({"reason": f"{special_count} special traits", "amount": trait_amount})

    # Rarity/classification bonus (generation = bloodline rarity).
    generation = int(getattr(warrior.genome, "generation", 0) or 0)
    if generation > 0:
        amount = generation * int(cfg["generation_bonus"])
        bonuses["rarity"] = amount
        breakdown.append({"reason": f"Generation {generation}", "amount": amount})

    total = base + sum(bonuses.values())
    return {"total": total, "base": base, "bonuses": bonuses,
            "breakdown": breakdown, "config": cfg}