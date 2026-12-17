"""AIArena — an ISOLATED combat-testing arena for the AI mode.

This is the specialized arena the user asked for: it lets you test combatants
against **bots** or **against each other** while developing AI behavior. It is
deliberately isolated from the live game, mirroring the Genome Discovery sandbox:

* It owns its own ``Simulation`` instances for every match (never the global ``sim``).
* It persists match results to its own storage file, separate from ``world.json``.
* It never reads or writes the Ludus roster, the Shared Vault, or the live world.

Combatant kinds
---------------
* ``bot``      — a preset AI opponent (archetype + ΔCaptN program + trait boosts).
* ``custom``   — a player/AI-defined combatant: trait spec (0-100) + ΔCaptN program.
                Discovered genomes from Genome Discovery are surfaced as ``custom``.

Every match runs in a fresh ``Simulation`` with its own seed, so results are
reproducible and never disturb the live world.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from CORE.genome.genome import Genome, GenomeTrait, DEFAULT_TRAITS
from CORE.genome.raid_traits import build_raid_genome, raid_trait_names
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.warrior import Warrior
from CORE.transfer.raid_warrior import validate_raid_program, RaidWarriorError
from simulate import Simulation, ARCHETYPE_PROGRAMS, DEFAULT_BEHAVIOR

# Bot presets: the same archetypes the live game generates, with their programs.
BOT_ARCHETYPES: Tuple[str, ...] = (
    "adaptive", "tactician", "berserker", "guardian", "survivor", "predator",
)

# Archetype trait boosts (0-1 scale, added to the DEFAULT_TRAITS baseline).
# Mirrors ``simulate.Simulation.create_warrior``; unknown traits are skipped.
_BOT_BOOSTS: Dict[str, Dict[str, float]] = {
    "berserker": {"strength": 0.18, "aggression": 0.20},
    "guardian": {"endurance": 0.20, "cooperation": 0.15},
    "survivor": {"resilience": 0.20, "adaptability": 0.15},
    "tactician": {"intelligence": 0.20, "focus": 0.15},
    "predator": {"agility": 0.18, "instinct": 0.15},
    "adaptive": {"adaptability": 0.15, "intelligence": 0.10},
}

_ISOLATION_MARKER = "ai_arena"
DEFAULT_STEP_CAP = 300
DEFAULT_ARENA_SIZE = (20, 20)
MAX_MATCH_HISTORY = 200


class ArenaError(RuntimeError):
    """Raised when a match cannot be built or run."""


@dataclass
class Combatant:
    """A normalized combatant definition understood by the arena."""

    name: str
    kind: str                      # "bot" | "custom"
    archetype: str = ""            # for bots
    traits: Dict[str, float] = field(default_factory=dict)   # 0-100, for custom
    behavior_program: str = ""
    source: str = "arena"          # "arena" | "discovered" | "custom"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name, "kind": self.kind, "archetype": self.archetype,
            "traits": self.traits, "behavior_program": self.behavior_program,
            "source": self.source,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Combatant":
        kind = str(data.get("kind", "custom")).lower()
        if kind not in ("bot", "custom"):
            raise ArenaError(f"Unknown combatant kind: {kind!r} (expected 'bot' or 'custom')")
        name = str(data.get("name", "")).strip()
        if kind == "bot":
            archetype = str(data.get("archetype", "")).lower()
            if archetype not in BOT_ARCHETYPES:
                raise ArenaError(
                    f"Unknown bot archetype: {archetype!r} (choose from {', '.join(BOT_ARCHETYPES)})")
            if not name:
                name = f"BOT_{archetype.upper()}"
            return cls(name=name, kind="bot", archetype=archetype, source="arena")
        # custom
        if not name:
            raise ArenaError("Custom combatant requires a name")
        traits = data.get("traits") or {}
        if not isinstance(traits, dict) or not traits:
            raise ArenaError("Custom combatant requires a non-empty 'traits' object (0-100)")
        clean_traits: Dict[str, float] = {}
        for key, value in traits.items():
            try:
                clean_traits[str(key)] = max(0.0, min(100.0, float(value)))
            except (TypeError, ValueError):
                continue
        if not clean_traits:
            raise ArenaError("Custom combatant traits could not be parsed")
        program = str(data.get("behavior_program", "")).strip()
        if not program:
            raise ArenaError("Custom combatant requires a 'behavior_program' (ΔCaptN)")
        return cls(name=name, kind="custom", traits=clean_traits,
                   behavior_program=program, source=str(data.get("source", "custom")))


class AIArena:
    """Isolated arena that fights combatants against bots or each other."""

    def __init__(self, storage_path: Optional[str] = None, seed: int = 420,
                 step_cap: int = DEFAULT_STEP_CAP, arena_size: Tuple[int, int] = DEFAULT_ARENA_SIZE):
        project_root = Path(__file__).resolve().parent.parent
        data_dir = Path(os.environ.get("WARRIOR_DATA_DIR", str(project_root / "data")))
        self.storage_path = Path(storage_path) if storage_path else \
            data_dir / "ai_arena" / "matches.json"
        self.seed = int(seed)
        self.step_cap = int(step_cap)
        self.arena_size = (int(arena_size[0]), int(arena_size[1]))
        self.matches: List[Dict[str, Any]] = []
        self._counter = 0
        self.load()

    # -- status / catalog ---------------------------------------------------
    def status(self) -> Dict[str, Any]:
        return {
            "mode": "AI Arena",
            "isolation": _ISOLATION_MARKER,
            "bot_archetypes": list(BOT_ARCHETYPES),
            "trait_names": list(raid_trait_names()),
            "step_cap": self.step_cap,
            "arena_size": list(self.arena_size),
            "storage_path": str(self.storage_path),
            "match_count": len(self.matches),
            "note": ("Isolated combat-testing arena. Matches run in fresh Simulations and "
                     "never touch the live world. Test combatants against bots or each other."),
        }

    def bot_catalog(self) -> List[Dict[str, Any]]:
        """Preset bots the arena can field, one per archetype."""
        return [Combatant(name=f"BOT_{a.upper()}", kind="bot", archetype=a).to_dict()
                for a in BOT_ARCHETYPES]

    # -- combatant building -------------------------------------------------
    def _build_bot(self, combatant: Combatant, seed: int) -> Warrior:
        traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
        genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
        for trait_name, amount in _BOT_BOOSTS.get(combatant.archetype, {}).items():
            if trait_name in genome.traits:
                genome.traits[trait_name].value = min(1.0, genome.traits[trait_name].value + amount)
        genome._update_checksum()
        program = ARCHETYPE_PROGRAMS.get(combatant.archetype, DEFAULT_BEHAVIOR)
        return Warrior(create_warrior_id(combatant.name.upper(), seed), genome, WarriorMemory(),
                       behavior_program=program,
                       provenance={"origin": "ai_arena_bot", "archetype": combatant.archetype,
                                  "isolation": _ISOLATION_MARKER})

    def _build_custom(self, combatant: Combatant, seed: int) -> Warrior:
        try:
            genome = build_raid_genome(combatant.traits, seed=seed, generation=0)
        except Exception as exc:
            raise ArenaError(f"Combatant '{combatant.name}' genome build failed: {exc}") from exc
        if not genome.validate():
            raise ArenaError(f"Combatant '{combatant.name}' genome checksum invalid")
        warrior = Warrior(create_warrior_id(combatant.name.upper(), seed), genome, WarriorMemory(),
                          behavior_program=combatant.behavior_program,
                          provenance={"origin": "ai_arena_custom", "isolation": _ISOLATION_MARKER})
        try:
            validate_raid_program(combatant.behavior_program, warrior)
        except RaidWarriorError as exc:
            raise ArenaError(f"Combatant '{combatant.name}' program invalid: {exc}") from exc
        return warrior

    def build_combatant(self, spec: Dict[str, Any], seed: int) -> Warrior:
        """Normalize a spec and build the corresponding Warrior."""
        combatant = Combatant.from_dict(spec)
        if combatant.kind == "bot":
            return self._build_bot(combatant, seed)
        return self._build_custom(combatant, seed)

    # -- one match ----------------------------------------------------------
    def run_match(self, spec_a: Dict[str, Any], spec_b: Dict[str, Any],
                  seed: Optional[int] = None, step_cap: Optional[int] = None,
                  arena_size: Optional[Tuple[int, int]] = None,
                  include_ascii: bool = False) -> Dict[str, Any]:
        """Fight combatant A (warriors side) vs combatant B (enemies side) 1v1."""
        seed = int(seed) if seed is not None else self.seed + self._counter
        step_cap = int(step_cap) if step_cap is not None else self.step_cap
        arena_size = tuple(arena_size) if arena_size else self.arena_size
        if step_cap <= 0:
            raise ArenaError("step_cap must be positive")

        a = self.build_combatant(spec_a, seed)
        b = self.build_combatant(spec_b, seed + 101)
        if a.id == b.id:  # identical combatants would collide; give B a distinct identity
            b = self.build_combatant({**spec_b, "name": f"{Combatant.from_dict(spec_b).name}_B"},
                                     seed + 101)

        sim = Simulation(width=arena_size[0], height=arena_size[1], seed=seed)
        sim.add_warrior(a)
        sim.add_enemy(b)

        steps = 0
        while steps < step_cap:
            if not a.is_alive or not b.is_alive:
                break
            sim.run_step()
            steps += 1

        a_alive, b_alive = a.is_alive, b.is_alive
        if a_alive and not b_alive:
            winner, reason = "A", "elimination"
        elif b_alive and not a_alive:
            winner, reason = "B", "elimination"
        elif not a_alive and not b_alive:
            winner, reason = "draw", "mutual_destruction"
        else:
            # Step cap reached, both alive -> tiebreak on health, then damage dealt.
            ah = float(a.health or 0.0)
            bh = float(b.health or 0.0)
            if ah != bh:
                winner, reason = ("A" if ah > bh else "B"), "health"
            else:
                a_dmg = float(a.statistics.get("damage_dealt", 0.0))
                b_dmg = float(b.statistics.get("damage_dealt", 0.0))
                if a_dmg != b_dmg:
                    winner, reason = ("A" if a_dmg > b_dmg else "B"), "damage_dealt"
                else:
                    winner, reason = "draw", "stalemate"

        result = {
            "match_id": f"M-{seed}-{self._counter:04d}",
            "seed": seed,
            "steps": steps,
            "step_cap": step_cap,
            "arena_size": list(arena_size),
            "combatant_a": {"name": a.identity.name, "kind": Combatant.from_dict(spec_a).kind,
                            "archetype": Combatant.from_dict(spec_a).archetype},
            "combatant_b": {"name": b.identity.name, "kind": Combatant.from_dict(spec_b).kind,
                            "archetype": Combatant.from_dict(spec_b).archetype},
            "winner": winner,
            "reason": reason,
            "a_alive": bool(a_alive), "b_alive": bool(b_alive),
            "a_health": round(float(a.health or 0.0), 1), "b_health": round(float(b.health or 0.0), 1),
            "a_damage_dealt": round(float(a.statistics.get("damage_dealt", 0.0)), 1),
            "b_damage_dealt": round(float(b.statistics.get("damage_dealt", 0.0)), 1),
            "a_damage_received": round(float(a.statistics.get("damage_received", 0.0)), 1),
            "b_damage_received": round(float(b.statistics.get("damage_received", 0.0)), 1),
            "ran_at": time.time(),
        }
        if include_ascii:
            try:
                result["ascii"] = sim.render()
            except Exception:
                result["ascii"] = ""

        self.matches.append(result)
        self.matches = self.matches[-MAX_MATCH_HISTORY:]
        self._counter += 1
        self.save()
        return result

    # -- round-robin --------------------------------------------------------
    def run_round_robin(self, specs: List[Dict[str, Any]], seed: Optional[int] = None,
                        step_cap: Optional[int] = None) -> Dict[str, Any]:
        """Every combatant fights every other once; standings by wins."""
        if len(specs) < 2:
            raise ArenaError("Round-robin needs at least 2 combatants")
        if len(specs) > 16:
            raise ArenaError("Round-robin is capped at 16 combatants")
        seed = int(seed) if seed is not None else self.seed + self._counter
        step_cap = int(step_cap) if step_cap is not None else self.step_cap

        names = [Combatant.from_dict(s).name for s in specs]
        if len(set(names)) != len(names):
            raise ArenaError("Round-robin combatant names must be unique")

        matches: List[Dict[str, Any]] = []
        wins = {n: 0 for n in names}
        losses = {n: 0 for n in names}
        match_seed = seed
        for i in range(len(specs)):
            for j in range(i + 1, len(specs)):
                match_seed += 1
                res = self.run_match(specs[i], specs[j], seed=match_seed, step_cap=step_cap)
                matches.append(res)
                if res["winner"] == "A":
                    wins[names[i]] += 1
                    losses[names[j]] += 1
                elif res["winner"] == "B":
                    wins[names[j]] += 1
                    losses[names[i]] += 1
        standings = sorted(
            ({"name": n, "wins": int(wins[n]), "losses": int(losses[n])} for n in names),
            key=lambda row: (-int(row["wins"]), int(row["losses"]), row["name"]))
        return {
            "seed": seed, "step_cap": step_cap, "combatants": names,
            "matches": matches, "standings": standings,
            "champion": standings[0]["name"] if standings else None,
        }

    # -- persistence (isolated storage only) --------------------------------
    def save(self) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": "AI Arena",
            "isolation": _ISOLATION_MARKER,
            "seed": self.seed,
            "counter": self._counter,
            "matches": self.matches,
        }
        self.storage_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                     encoding="utf-8")

    def load(self) -> None:
        if not self.storage_path.exists():
            return
        try:
            payload = json.loads(self.storage_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return
        self.matches = list(payload.get("matches", []) or [])
        self._counter = int(payload.get("counter", len(self.matches)))

    def list_matches(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self.matches[-limit:][::-1]