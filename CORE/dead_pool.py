"""Dead pool and Mirror Black Light revival system.

When a Warrior dies they are preserved in a DeadPool (graveyard snapshot of
genome + identity). The Mirror Black Light can revive a dead Warrior from the
pool, but only 3 times per 24-hour window. Each revival wakes the Warrior with
a *reflection* mutation: every genome trait is mirrored around its baseline, so
the revived Warrior is the opposite of the build they used to be.
"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from CORE.genome.genome import Genome, GenomeTrait


class RevivalError(ValueError):
    """Raised when a Mirror Black Light revival cannot proceed."""


def reflect_genome(genome: Genome) -> Genome:
    """Create a reflected (mirrored) copy of the genome.

    Every trait value is mirrored around its baseline (``2*baseline - value``,
    clamped to [0, 1]), so a high-strength build wakes up weak and vice versa —
    the opposite of what the Warrior was built as. Records a ``reflection``
    evolution event and re-seals the checksum.
    """
    new_traits: Dict[str, GenomeTrait] = {}
    for name, trait in genome.traits.items():
        reflected = max(0.0, min(1.0, 2.0 * trait.baseline - trait.value))
        new_traits[name] = GenomeTrait(
            name=trait.name,
            category=trait.category,
            value=reflected,
            mutability=trait.mutability,
            baseline=trait.baseline,
        )

    new_nn = copy.deepcopy(genome.neural_network)
    if new_nn is not None:
        # Light neural drift on revival — the brain adapts to the new body.
        new_nn.mutate(mutation_rate=0.05)

    new_genome = Genome(
        traits=new_traits,
        seed=genome.seed,
        generation=genome.generation + 1,
        lineage=list(genome.lineage),
        version=genome.version,
        preferences=copy.deepcopy(genome.preferences),
        original_genome=copy.deepcopy(genome.original_genome),
        neural_network=new_nn,
        heritable_spells=copy.deepcopy(genome.heritable_spells),
    )
    new_genome.evolution_history = list(genome.evolution_history) + [
        {
            "event": "reflection",
            "from_version": genome.version,
            "from_checksum": genome.checksum,
            "generation": new_genome.generation,
            "mutation": "mirror_black_light",
        }
    ]
    new_genome.update_version()
    return new_genome


@dataclass
class DeadPool:
    """Graveyard of deceased Warriors, preserved for Mirror Black Light revival."""

    entries: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def add(self, warrior: Any, death_info: Optional[dict] = None) -> Dict[str, Any]:
        """Preserve a dead Warrior's genome + identity snapshot."""
        entry: Dict[str, Any] = {
            "warrior_id": warrior.id,
            "name": warrior.identity.name,
            "genome": warrior.genome.to_dict(),
            "identity": warrior.identity.to_dict(),
            "provenance": dict(warrior.provenance),
            "archetype": warrior.provenance.get("archetype", "custom"),
            "generation": warrior.genome.generation,
            "lineage": list(warrior.genome.lineage),
            "death_info": death_info or warrior.statistics.get("death_info"),
            "died_at": time.time(),
            "revived": False,
            "revived_at": None,
        }
        self.entries[warrior.id] = entry
        return entry

    def get(self, warrior_id: str) -> Optional[Dict[str, Any]]:
        return self.entries.get(warrior_id)

    def remove(self, warrior_id: str) -> None:
        self.entries.pop(warrior_id, None)

    def list_dead(self) -> List[Dict[str, Any]]:
        """All entries that have not yet been revived."""
        return [e for e in self.entries.values() if not e.get("revived")]

    def count(self) -> int:
        return len(self.entries)

    def to_dict(self) -> dict:
        return {
            "format": "warrior_road_life/dead_pool",
            "version": 1,
            "entries": {k: dict(v) for k, v in self.entries.items()},
        }

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "DeadPool":
        pool = cls()
        if isinstance(data, dict):
            entries = data.get("entries", {})
            if isinstance(entries, dict):
                pool.entries = {k: dict(v) for k, v in entries.items()}
        return pool


@dataclass
class MirrorBlackLight:
    """Revives dead Warriors from the DeadPool.

    Rate limit: at most ``max_uses`` revives per ``window_seconds`` (default
    3 per 24 hours). Each revival applies the reflection mutation so the
    Warrior wakes up as the opposite of its former build.
    """

    dead_pool: DeadPool
    max_uses: int = 3
    window_seconds: float = 24 * 3600  # 24 hours
    uses: List[float] = field(default_factory=list)  # timestamps of recent revivals

    def _prune(self, now: float) -> None:
        """Remove use timestamps that have fallen outside the window."""
        cutoff = now - self.window_seconds
        self.uses = [t for t in self.uses if t > cutoff]

    def uses_remaining(self, now: Optional[float] = None) -> int:
        now = time.time() if now is None else now
        self._prune(now)
        return max(0, self.max_uses - len(self.uses))

    def can_revive(self, now: Optional[float] = None) -> bool:
        return self.uses_remaining(now) > 0

    def revive(self, warrior_id: str, now: Optional[float] = None) -> Dict[str, Any]:
        """Revive a dead Warrior with a reflected genome.

        Raises ``RevivalError`` if the rate limit is exhausted, the Warrior is
        not in the dead pool, or the Warrior has already been revived.
        """
        now = time.time() if now is None else now
        self._prune(now)

        if len(self.uses) >= self.max_uses:
            raise RevivalError(
                f"Mirror Black Light exhausted: {self.max_uses} revives per "
                f"{self.window_seconds / 3600:.0f}h window"
            )

        entry = self.dead_pool.get(warrior_id)
        if entry is None:
            raise RevivalError(f"Warrior {warrior_id} is not in the dead pool")
        if entry.get("revived"):
            raise RevivalError("Warrior has already been revived")

        # Reconstruct the genome from the snapshot and reflect it.
        genome = Genome.from_dict(entry["genome"])
        reflected = reflect_genome(genome)

        # Mark the entry as revived.
        entry["revived"] = True
        entry["revived_at"] = now

        # Record the use.
        self.uses.append(now)

        return {
            "status": "revived",
            "warrior_id": warrior_id,
            "name": entry.get("name"),
            "genome": reflected.to_dict(),
            "reflection": True,
            "uses_remaining": self.uses_remaining(now),
        }

    def to_dict(self) -> dict:
        return {
            "max_uses": self.max_uses,
            "window_seconds": self.window_seconds,
            "uses": list(self.uses),
        }

    @classmethod
    def from_dict(cls, dead_pool: DeadPool, data: Optional[dict]) -> "MirrorBlackLight":
        data = data or {}
        mbl = cls(
            dead_pool=dead_pool,
            max_uses=int(data.get("max_uses", 3)),
            window_seconds=float(data.get("window_seconds", 24 * 3600)),
        )
        mbl.uses = [float(t) for t in data.get("uses", []) if isinstance(t, (int, float))]
        return mbl