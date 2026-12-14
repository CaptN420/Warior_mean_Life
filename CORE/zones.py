"""Zone biological risk profiles (master prompt, phase 4).

Every farming/expedition zone carries configurable biological risk levels:
vampire exposure, werewolf exposure, environmental danger, loot quality.
Existing missions keep their ids/risks (compatibility); new zones extend them.

Exposure resolution itself lives in CORE/infection.py (deterministic rolls);
this module only defines the per-zone profiles and enemy affinities.
"""
from __future__ import annotations

from typing import Any, Dict

from CORE.infection import RISK_LEVELS

# zone_id -> biological/environmental profile.
ZONE_PROFILES: Dict[str, Dict[str, Any]] = {
    "training_grounds": {
        "name": "Training Grounds",
        "vampire_exposure": "NONE", "werewolf_exposure": "NONE",
        "environmental_danger": "LOW", "loot_quality": "LOW",
        "description": "Controlled ludus grounds. No biological contamination.",
    },
    "black_looters": {
        "name": "Black Looters Camp",
        "vampire_exposure": "LOW", "werewolf_exposure": "LOW",
        "environmental_danger": "MEDIUM", "loot_quality": "MEDIUM",
        "description": "Looter encampment. Contaminated remains occasionally found.",
    },
    "desert_outpost": {
        "name": "Desert Outpost",
        "vampire_exposure": "LOW", "werewolf_exposure": "NONE",
        "environmental_danger": "HIGH", "loot_quality": "MEDIUM",
        "description": "Harsh desert. Dry air keeps infection low; danger is the sand.",
    },
    "iron_keep": {
        "name": "Iron Keep",
        "vampire_exposure": "MEDIUM", "werewolf_exposure": "LOW",
        "environmental_danger": "HIGH", "loot_quality": "HIGH",
        "description": "Fortified keep. Old blood stains the walls; vampire risk lingers.",
    },
    "vampire_dungeon": {
        "name": "Vampire Dungeon",
        "vampire_exposure": "HIGH", "werewolf_exposure": "NONE",
        "environmental_danger": "HIGH", "loot_quality": "RARE",
        "description": "Deep dungeon of the blood-drinking dead. Extreme vampire exposure.",
    },
    # --- New zones (master prompt examples) ---
    "bloodwood_forest": {
        "name": "Bloodwood Forest",
        "vampire_exposure": "HIGH", "werewolf_exposure": "LOW",
        "environmental_danger": "MEDIUM", "loot_quality": "HIGH",
        "description": "Crimson-leafed forest where vampire nests feed. High vampire exposure, rich loot.",
    },
    "moonfang_valley": {
        "name": "Moonfang Valley",
        "vampire_exposure": "LOW", "werewolf_exposure": "HIGH",
        "environmental_danger": "HIGH", "loot_quality": "RARE",
        "description": "Moonlit valley of wolf packs. High werewolf exposure; rare spoils.",
    },
    "ashen_marsh": {
        "name": "Ashen Marsh",
        "vampire_exposure": "MEDIUM", "werewolf_exposure": "MEDIUM",
        "environmental_danger": "MEDIUM", "loot_quality": "MEDIUM",
        "description": "Contested wetlands. Both bloodlines have territory here.",
    },
    # --- Existing expedition missions mapped to biological profiles ---
    "ancient_ruins": {
        "name": "Ancient Ruins",
        "vampire_exposure": "NONE", "werewolf_exposure": "NONE",
        "environmental_danger": "HIGH", "loot_quality": "MEDIUM",
        "description": "Pre-biological ruins. The danger is structural, not viral.",
    },
    "cursed_forest": {
        "name": "Cursed Forest",
        "vampire_exposure": "LOW", "werewolf_exposure": "MEDIUM",
        "environmental_danger": "MEDIUM", "loot_quality": "MEDIUM",
        "description": "Whispering woods where wolf packs den. Moderate lycanthrope risk.",
    },
    "wolf_territory": {
        "name": "Wolf Territory",
        "vampire_exposure": "NONE", "werewolf_exposure": "HIGH",
        "environmental_danger": "HIGH", "loot_quality": "MEDIUM",
        "description": "Heartland of the wolf packs. Extreme werewolf exposure.",
    },
    "lost_city": {
        "name": "Lost City",
        "vampire_exposure": "MEDIUM", "werewolf_exposure": "MEDIUM",
        "environmental_danger": "HIGH", "loot_quality": "RARE",
        "description": "Ruined metropolis beneath both bloodlines' old dominions.",
    },
}

# Enemy archetype -> affinity toward infection types (0..1). Enemies of an
# infected line raise exposure when fought or looted.
ENEMY_AFFINITY: Dict[str, Dict[str, float]] = {
    "berserker": {"vampire": 0.0, "werewolf": 0.0},
    "guardian": {"vampire": 0.0, "werewolf": 0.0},
    "predator": {"vampire": 0.15, "werewolf": 0.35},
    "vampire_spawn": {"vampire": 0.50, "werewolf": 0.0},
    "wolfkin": {"vampire": 0.0, "werewolf": 0.50},
}


def zone_profile(zone_id: str) -> Dict[str, float]:
    """Numeric risk profile {vampire: 0..1, werewolf: 0..1} for exposure rolls."""
    data = ZONE_PROFILES.get(zone_id)
    if not data:
        return {"vampire": 0.0, "werewolf": 0.0}
    return {
        "vampire": RISK_LEVELS.get(data.get("vampire_exposure", "NONE"), 0.0),
        "werewolf": RISK_LEVELS.get(data.get("werewolf_exposure", "NONE"), 0.0),
    }


def zone_info(zone_id: str) -> Dict[str, Any]:
    """Full zone view for UI (exposure levels, danger, loot quality)."""
    data = ZONE_PROFILES.get(zone_id)
    if not data:
        return {"zone_id": zone_id, "name": zone_id, "vampire_exposure": "NONE",
                "werewolf_exposure": "NONE", "environmental_danger": "UNKNOWN",
                "loot_quality": "UNKNOWN"}
    return {"zone_id": zone_id, **data}


def all_zone_info() -> Dict[str, Dict[str, Any]]:
    return {zone_id: zone_info(zone_id) for zone_id in ZONE_PROFILES}