"""Deliverable 1 — the tick loop (observer / decider / actor / recorder).

This is the thin orchestration layer. It does NOT reimplement any logic:

  * observer  -> CaptainDeltas._observe refreshes perception (urgency)
  * decider   -> Thinker.propose predicts ONE step and proposes a transition
  * actor     -> CaptainDeltas.submit validates + executes + measures
  * recorder  -> CaptainDeltas writes the journal line + updates memory

``TickLoop`` wires gladiators (genes + sliding-window memory + thinker) into a
CaptainDeltas kernel, runs N ticks, and reports. Everything is deterministic:
the same seed always replays identically.

Run the built-in demo:

    .venv/bin/python -m TICKS.tick_loop
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Dict, List

from .deltas import CaptainDeltas
from .memory import SlidingWindowMemory
from .thinker import Thinker

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")


@dataclass(frozen=True)
class GladiatorGenes:
    """The four genes that drive a gladiator's decision rules."""

    seuil_fuite: float = 0.30
    seuil_retour: float = 0.55
    taille_memoire: int = 5
    seuil_urgence: float = 2.0


# Five distinct minds — same rules engine, different genes (no two act alike).
DEMO_SQUAD: List[Dict[str, Any]] = [
    {"name": "GOLIATH",  "role": "anchor tank",     "hp": 140.0, "enemy_hp": 120.0,
     "genes": GladiatorGenes(0.20, 0.70, 8, 3.0)},
    {"name": "SHADE",    "role": "burst assassin",  "hp": 100.0, "enemy_hp": 120.0,
     "genes": GladiatorGenes(0.35, 0.50, 4, 1.5)},
    {"name": "TEMPEST",  "role": "skirmisher",      "hp": 110.0, "enemy_hp": 120.0,
     "genes": GladiatorGenes(0.28, 0.60, 6, 2.5)},
    {"name": "WARDEN-X", "role": "defensive support","hp": 125.0, "enemy_hp": 120.0,
     "genes": GladiatorGenes(0.22, 0.65, 7, 2.0)},
    {"name": "EMBER",    "role": "opportunistic flanker", "hp": 95.0, "enemy_hp": 120.0,
     "genes": GladiatorGenes(0.40, 0.45, 3, 1.0)},
]


class TickLoop:
    """Owns a CaptainDeltas kernel and the gladiators registered in it."""

    def __init__(self, seed: int = 777, snapshot_every: int = 50) -> None:
        self.kernel = CaptainDeltas(seed=seed, snapshot_every=snapshot_every)
        self.order: List[str] = []

    # ------------------------------------------------------------------
    def add_gladiator(
        self,
        name: str,
        genes: GladiatorGenes,
        hp: float,
        enemy_hp: float,
        goal: str = "survive",
        state: str = "IDLE",
    ) -> None:
        memory = SlidingWindowMemory(
            actor=name,
            goal=goal,
            taille_memoire=genes.taille_memoire,
            initial_state=state,
            initial_hp=hp,
            initial_enemy_hp=enemy_hp,
        )
        # max_hp is part of present so hp_ratio is well-defined.
        present = dict(memory.present())
        present["max_hp"] = float(hp)
        memory.set_present(present)

        thinker = Thinker(
            name,
            seuil_fuite=genes.seuil_fuite,
            seuil_retour=genes.seuil_retour,
            taille_memoire=genes.taille_memoire,
            seuil_urgence=genes.seuil_urgence,
        )
        self.kernel.register(name, thinker, memory)
        self.order.append(name)

    def run(self, n_ticks: int) -> List[Dict[str, Any]]:
        return self.kernel.run(n_ticks)

    # ------------------------------------------------------------------
    def report(self) -> Dict[str, Any]:
        """Per-actor summary + journal outcome counts."""
        outcomes: Dict[str, int] = {}
        for line in self.kernel.journal:
            outcomes[line["outcome"]] = outcomes.get(line["outcome"], 0) + 1

        actors: Dict[str, Any] = {}
        for name in self.order:
            bundle = self.kernel.actors[name]
            memory: SlidingWindowMemory = bundle["memory"]
            present = dict(memory.present())
            actors[name] = {
                "state": memory.state(),
                "hp_self": round(float(present.get("hp_self", 0.0)), 2),
                "hp_enemy": round(float(present.get("hp_enemy", 0.0)), 2),
                "actions": sum(1 for l in self.kernel.journal if l["actor"] == name),
                "integrity_ok": self.kernel.verify_integrity(name),
            }

        return {
            "seed": self.kernel.seed,
            "ticks": self.kernel.t,
            "journal_lines": len(self.kernel.journal),
            "outcomes": outcomes,
            "snapshots": len(self.kernel.snapshots),
            "actors": actors,
        }

    # ------------------------------------------------------------------
    def persist(self, out_dir: str = OUT_DIR) -> Dict[str, str]:
        """Write journal (JSONL) + snapshots (JSON). Returns the paths."""
        os.makedirs(out_dir, exist_ok=True)
        journal_path = os.path.join(out_dir, "journal.jsonl")
        snapshots_path = os.path.join(out_dir, "snapshots.json")

        n = self.kernel.write_journal(journal_path)
        with open(snapshots_path, "w", encoding="utf-8") as fh:
            json.dump(self.kernel.snapshots, fh, indent=2, sort_keys=True)
        return {"journal": journal_path, "snapshots": snapshots_path, "journal_lines": n}


# ---------------------------------------------------------------------------
def build_demo_squad(seed: int = 777) -> TickLoop:
    loop = TickLoop(seed=seed, snapshot_every=50)
    for entry in DEMO_SQUAD:
        loop.add_gladiator(
            entry["name"],
            entry["genes"],
            hp=entry["hp"],
            enemy_hp=entry["enemy_hp"],
        )
    return loop


def main() -> None:
    loop = build_demo_squad(seed=777)
    loop.run(120)
    rep = loop.report()
    paths = loop.persist()

    print(f"seed={rep['seed']} ticks={rep['ticks']} "
          f"journal_lines={rep['journal_lines']} snapshots={rep['snapshots']}")
    print(f"outcomes: {rep['outcomes']}")
    for name, info in rep["actors"].items():
        print(f"  {name:<10} state={info['state']:<8} "
              f"hp_self={info['hp_self']:>6} hp_enemy={info['hp_enemy']:>6} "
              f"actions={info['actions']:>3} integrity={info['integrity_ok']}")
    print(f"wrote {paths['journal']} ({paths['journal_lines']} lines) "
          f"and {paths['snapshots']}")


if __name__ == "__main__":
    main()