"""Mine expeditions: dig shafts into the earth, strike ore veins, survive cave-ins.

Design rules:
- Deterministic: same (seed, team, depth) produces the same shaft.
- Mining is its own risk system, separate from combat expeditions: no enemies,
  pure digging. Ore is worth gold value; the API deposits it to the treasury
  with source="mining".
- Cave-ins injure or kill (Warrior.take_damage); gas pockets only injure.
- Every dug step is recorded in a shaft log and rendered as ASCII.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List

from CORE.warrior import Warrior

# Ore vein table: gold value + relative weight.
ORE_TYPES: Dict[str, Dict[str, Any]] = {
    "iron_ore":     {"value": 8,  "weight": 40},
    "silver_ore":   {"value": 14, "weight": 25},
    "gold_ore":     {"value": 25, "weight": 15},
    "bloodstone":   {"value": 40, "weight": 8},
    "void_crystal": {"value": 70, "weight": 3},
}

# Per-step event table (weights sum to 100).
EVENT_TABLE = (
    ("ore", 42), ("empty", 28), ("gas", 12), ("cave_in", 10), ("gem", 8),
)

CAVE_IN_DAMAGE = (6.0, 14.0)
GAS_DAMAGE = (2.0, 5.0)
GEM_ORES = ("bloodstone", "void_crystal")

SHAFT_GLYPHS = {"ore": "o", "gem": "*", "cave_in": "!", "gas": "~",
                "empty": ".", "shaft_cold": " "}


class MineError(ValueError):
    """Invalid mine expedition request."""


class MineExpedition:
    """Deterministic mine-digging resolution for a crew of 1-5 Warriors."""

    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)

    # ------------------------------------------------------------------ dig
    def mine(self, team: List[Warrior], depth: int = 20) -> Dict[str, Any]:
        if not 1 <= len(team) <= 5:
            raise MineError("A mining crew has 1 to 5 Warriors")
        if len({w.id for w in team}) != len(team):
            raise MineError("Mining crew contains duplicate Warriors")
        if any(not w.is_alive for w in team):
            raise MineError("All mining Warriors must be alive")
        depth = int(depth)
        if not 1 <= depth <= 100:
            raise MineError("Mine depth must be between 1 and 100")

        ore_names = list(ORE_TYPES)
        ore_weights = [ORE_TYPES[name]["weight"] for name in ore_names]
        event_names = [name for name, _ in EVENT_TABLE]
        event_weights = [weight for _, weight in EVENT_TABLE]

        shaft: List[Dict[str, Any]] = []
        haul: Dict[str, List[Dict[str, Any]]] = {w.id: [] for w in team}
        casualties: List[Dict[str, Any]] = []
        injuries: List[Dict[str, Any]] = []
        gold_value = 0
        digger_cycle = 0
        for step in range(1, depth + 1):
            living = [w for w in team if w.is_alive]
            if not living:
                # Whole crew down: the shaft goes cold, nothing more is dug.
                shaft.append({"step": step, "event": "shaft_cold"})
                continue
            event = self.rng.choices(event_names, event_weights)[0]
            entry: Dict[str, Any] = {"step": step, "event": event}
            if event in ("ore", "gem"):
                ore = self.rng.choice(GEM_ORES) if event == "gem" \
                    else self.rng.choices(ore_names, ore_weights)[0]
                miner = living[digger_cycle % len(living)]
                digger_cycle += 1
                value = ORE_TYPES[ore]["value"]
                haul[miner.id].append({"ore": ore, "value": value, "step": step})
                gold_value += value
                entry.update({"ore": ore, "value": value,
                              "miner": miner.id, "miner_name": miner.identity.name})
            elif event == "cave_in":
                victim = self.rng.choice(living)
                actual = victim.take_damage(round(self.rng.uniform(*CAVE_IN_DAMAGE), 1))
                entry.update({"victim": victim.id, "victim_name": victim.identity.name,
                              "damage": actual})
                injuries.append({"warrior_id": victim.id, "name": victim.identity.name,
                                 "damage": actual, "event": "cave_in", "step": step})
                if not victim.is_alive:
                    victim.statistics["death_info"] = {
                        "killer_name": "Cave-in", "cause": "crushed_by_rock", "step": step}
                    casualties.append({"warrior_id": victim.id,
                                       "name": victim.identity.name, "step": step})
            elif event == "gas":
                victim = self.rng.choice(living)
                actual = victim.take_damage(round(self.rng.uniform(*GAS_DAMAGE), 1))
                entry.update({"victim": victim.id, "victim_name": victim.identity.name,
                              "damage": actual})
                injuries.append({"warrior_id": victim.id, "name": victim.identity.name,
                                 "damage": actual, "event": "gas", "step": step})
            shaft.append(entry)

        survivors = [w for w in team if w.is_alive]
        return {
            "depth": depth,
            "steps_dug": len(shaft),
            "shaft": shaft,
            "haul": haul,
            "gold_value": gold_value,
            "survivors": [w.id for w in survivors],
            "casualties": casualties,
            "injuries": injuries,
            "ascii": self.render_shaft(shaft),
        }

    # --------------------------------------------------------------- ascii
    @staticmethod
    def render_shaft(shaft: List[Dict[str, Any]]) -> str:
        """Vertical ASCII cross-section of the dug shaft."""
        lines = ["  MINE SHAFT", "  +--------+"]
        for entry in shaft:
            glyph = SHAFT_GLYPHS.get(entry.get("event"), ".")
            detail = ""
            if "ore" in entry:
                detail = f"  {entry['ore']} +{entry['value']}g ({entry.get('miner_name', '?')})"
            elif "victim" in entry:
                detail = f"  {entry['victim_name']} -{entry['damage']}hp"
            lines.append(f"  |   {glyph}   | step {entry['step']:>3}{detail}")
        lines.append("  +--------+")
        return "\n".join(lines)