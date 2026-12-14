"""Deliverable 4 — the Captain Deltas interpreter: delta writing + snapshots.

Captain Deltas is the ONLY gateway through which gladiator state changes. No
other module mutates ``present`` directly.

For each proposal ``{actor, state_before, action}`` the interpreter:

  1. Validates the transition against the authorized table (thinker.py).
     A transition that is not in the table is REJECTED (outcome ``fail``).
  2. Triggers deterministic execution (seeded RNG — no language model).
  3. Measures the state after the action.
  4. Computes the delta (``hp_self`` / ``hp_enemy`` changes).
  5. Writes one journal line (same format as the middleware):
       {"clock": "tick", "t": 132, "actor": "gladiator_2",
        "state_before": "FIGHT", "action": "attack",
        "delta": {"hp_self": -12, "hp_enemy": -20},
        "outcome": "success" | "fail" | "no_effect",
        "snapshot_id": "snap_0012"}
  6. Updates ``present`` (via memory) and records the change in the window.

Determinism: a fixed seed makes combat replayable identically. If the state
after equals the state before while a change was expected, outcome is
``no_effect``. Snapshots are taken every ``snapshot_every`` ticks AND on every
death; a snapshot captures enough (state + past + RNG state) to replay.

Tamper evidence: ``present`` is read-only from the outside, and the interpreter
keeps a checksum of what it wrote. ``verify_integrity`` detects any modification
that bypassed the interpreter.
"""
from __future__ import annotations

import hashlib
import json
import random
from typing import Any, Dict, List, Optional

from .memory import ChangeEvent, SlidingWindowMemory
from .thinker import Thinker, is_authorized, next_state


def _canonical(obj: Any) -> str:
    """Stable JSON string for checksumming (sorted keys, no whitespace)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _rng_to_json(state) -> Dict[str, Any]:
    """Serialize random.Random.getstate() to JSON-friendly form."""
    version, keys, gauss = state
    return {"version": version, "keys": list(keys), "gauss": gauss}


def _rng_from_json(data: Dict[str, Any]):
    """Restore a random.Random state from its JSON form."""
    return (data["version"], tuple(data["keys"]), data["gauss"])


class CaptainDeltas:
    """The interpreter. Sole writer of gladiator state."""

    def __init__(self, seed: int = 0, snapshot_every: int = 50) -> None:
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.snapshot_every = int(snapshot_every)
        self.t = 0
        self.journal: List[Dict[str, Any]] = []
        self.snapshots: Dict[str, Dict[str, Any]] = {}
        self._snapshot_counter = 0
        self._current_snapshot_id = "snap_0000"
        self.actors: Dict[str, Dict[str, Any]] = {}
        self._present_checksums: Dict[str, str] = {}

        # Baseline snapshot at t=0 so there is always a replay anchor.
        self._take_snapshot()

    # ------------------------------------------------------------------
    # Registration
    # ------------------------------------------------------------------
    def register(self, actor: str, thinker: Thinker, memory: SlidingWindowMemory) -> None:
        self.actors[actor] = {"thinker": thinker, "memory": memory}
        self._checksum(actor)  # record what the interpreter currently sees

    # ------------------------------------------------------------------
    # One tick: observe -> decide -> act -> record, for every living actor
    # ------------------------------------------------------------------
    def step(self) -> List[Dict[str, Any]]:
        self.t += 1
        lines: List[Dict[str, Any]] = []
        for actor, bundle in self.actors.items():
            memory: SlidingWindowMemory = bundle["memory"]
            if memory.state() == "DEAD":
                continue  # dead gladiators do not act
            self._observe(actor, bundle)
            proposal = bundle["thinker"].propose(dict(memory.present()), memory.past_dicts())
            lines.append(self.submit(proposal))
        if self.t % self.snapshot_every == 0:
            self._take_snapshot()
        return lines

    def run(self, n_ticks: int) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for _ in range(n_ticks):
            out.extend(self.step())
        return out

    # ------------------------------------------------------------------
    # Observe: refresh perception (urgency from the recent window)
    # ------------------------------------------------------------------
    def _observe(self, actor: str, bundle: Dict[str, Any]) -> None:
        memory: SlidingWindowMemory = bundle["memory"]
        present = dict(memory.present())
        damage_recent = sum(1 for e in memory.past() if e.kind == "damage")
        present["urgency"] = float(damage_recent)
        memory.set_present(present)
        self._checksum(actor)

    # ------------------------------------------------------------------
    # The core: validate -> execute -> measure -> delta -> journal -> present
    # ------------------------------------------------------------------
    def submit(self, proposal: Dict[str, Any]) -> Dict[str, Any]:
        actor = proposal["actor"]
        state_before = proposal["state_before"]
        action = proposal["action"]

        # 1. Validation against the authorized transition table.
        if not is_authorized(state_before, action):
            line = self._line(actor, state_before, action, {}, "fail",
                              self._current_snapshot_id, self.t)
            self.journal.append(line)
            return line

        bundle = self.actors[actor]
        memory: SlidingWindowMemory = bundle["memory"]
        before = dict(memory.present())

        # 2. Deterministic execution (seeded RNG, no language model).
        after = self._resolve(action, before)

        # 3. Measure + 4. delta.
        delta = {
            "hp_self": round(after["hp_self"] - before["hp_self"], 4),
            "hp_enemy": round(after["hp_enemy"] - before["hp_enemy"], 4),
        }
        # Death is resolved BEFORE the delta/journal so the DEAD transition
        # is recorded in the delta and the journal line.
        if after["hp_self"] <= 0:
            after["state"] = "DEAD"

        state_after = after.get("state", state_before)
        if state_after != state_before:
            delta["state"] = state_after

        # outcome classification
        unchanged = (
            state_after == state_before
            and after["hp_self"] == before["hp_self"]
            and after["hp_enemy"] == before["hp_enemy"]
        )
        outcome = "no_effect" if unchanged else "success"

        # 5/6. Update present through memory (interpreter is the only writer).
        memory.set_present(after)
        self._checksum(actor)

        # Record the change in the sliding window.
        kind = "damage" if action in ("attack", "block") else "transition"
        if after["hp_self"] <= 0:
            kind = "death"
        memory.record_change(
            ChangeEvent(t=self.t, kind=kind, actor=actor,
                        data={"state_before": state_before, "state_after": state_after, "delta": delta})
        )

        line = self._line(actor, state_before, action, delta, outcome,
                          self._current_snapshot_id, self.t)
        self.journal.append(line)

        # Death triggers an immediate snapshot. The DEAD state was already
        # resolved above (before state_after was computed), so the condition
        # is purely on hp — re-testing state would make it never fire.
        if after["hp_self"] <= 0:
            self._take_snapshot()
        return line

    # ------------------------------------------------------------------
    # Deterministic action resolution (fixed seed -> identical replay)
    # ------------------------------------------------------------------
    def _resolve(self, action: str, before: Dict[str, Any]) -> Dict[str, Any]:
        after = dict(before)
        max_hp = float(before.get("max_hp", 100.0)) or 100.0

        if action == "attack":
            if before["hp_enemy"] > 0:
                dmg_to_enemy = self.rng.uniform(8.0, 16.0)
                counter = self.rng.uniform(0.0, 5.0)
                after["hp_enemy"] = max(0.0, before["hp_enemy"] - dmg_to_enemy)
                after["hp_self"] = max(0.0, before["hp_self"] - counter)
            # enemy already dead -> nothing happens (no_effect)
            after["state"] = next_state(before.get("state", "FIGHT"), "attack") or "FIGHT"

        elif action == "block":
            chip = self.rng.uniform(0.0, 3.0)
            after["hp_self"] = max(0.0, before["hp_self"] - chip)
            after["state"] = next_state(before.get("state", "FIGHT"), "block") or "FIGHT"

        elif action == "recover":
            heal = self.rng.uniform(5.0, 12.0)
            after["hp_self"] = min(max_hp, before["hp_self"] + heal)
            after["state"] = next_state(before.get("state", "IDLE"), "recover") or "RECOVER"

        elif action == "flee":
            after["state"] = next_state(before.get("state", "FIGHT"), "flee") or "FLEE"

        elif action == "return":
            after["state"] = next_state(before.get("state", "FLEE"), "return") or "FIGHT"

        elif action == "observe":
            after["state"] = next_state(before.get("state", "IDLE"), "observe") or "OBSERVE"

        elif action == "hold":
            after["state"] = before.get("state", "IDLE")

        else:  # unknown action -> no state change
            after["state"] = before.get("state", "IDLE")
        return after

    # ------------------------------------------------------------------
    # Journal line (exact middleware format)
    # ------------------------------------------------------------------
    @staticmethod
    def _line(actor: str, state_before: str, action: str, delta: Dict[str, Any],
              outcome: str, snapshot_id: str, t: int) -> Dict[str, Any]:
        return {
            "clock": "tick",
            "t": t,
            "actor": actor,
            "state_before": state_before,
            "action": action,
            "delta": delta,
            "outcome": outcome,
            "snapshot_id": snapshot_id,
        }

    # ------------------------------------------------------------------
    # Snapshots
    # ------------------------------------------------------------------
    def _take_snapshot(self) -> str:
        self._snapshot_counter += 1
        snap_id = f"snap_{self._snapshot_counter:04d}"
        snap = {
            "snapshot_id": snap_id,
            "t": self.t,
            "seed": self.seed,
            "snapshot_every": self.snapshot_every,
            "rng_state": _rng_to_json(self.rng.getstate()),
            "actors": {
                name: {
                    "present": dict(b["memory"].present()),
                    "past": b["memory"].past_dicts(),
                    "goal": b["memory"].goal,
                    "genes": self._genes_of(b["thinker"]),
                }
                for name, b in self.actors.items()
            },
        }
        self.snapshots[snap_id] = snap
        self._current_snapshot_id = snap_id
        return snap_id

    @staticmethod
    def _genes_of(thinker: Thinker) -> Dict[str, Any]:
        return {
            "seuil_fuite": thinker.seuil_fuite,
            "seuil_retour": thinker.seuil_retour,
            "taille_memoire": thinker.taille_memoire,
            "seuil_urgence": thinker.seuil_urgence,
        }

    @classmethod
    def from_snapshot(cls, snap: Dict[str, Any]) -> "CaptainDeltas":
        """Rebuild a kernel from a snapshot so it can replay identically."""
        kernel = cls(seed=snap.get("seed", 0), snapshot_every=snap.get("snapshot_every", 50))
        kernel.t = snap["t"]
        kernel.rng.setstate(_rng_from_json(snap["rng_state"]))
        kernel._current_snapshot_id = snap["snapshot_id"]
        for name, data in snap["actors"].items():
            memory = SlidingWindowMemory(name, goal=data["goal"],
                                         taille_memoire=data["genes"]["taille_memoire"])
            memory.set_present(data["present"])
            for e in data["past"]:
                memory.record_change(ChangeEvent(**e))
            thinker = Thinker(name, **data["genes"])
            kernel.actors[name] = {"thinker": thinker, "memory": memory}
            kernel._checksum(name)
        return kernel

    # ------------------------------------------------------------------
    # Tamper evidence: detect state changes that bypassed the interpreter
    # ------------------------------------------------------------------
    def _checksum(self, actor: str) -> None:
        memory = self.actors[actor]["memory"]
        self._present_checksums[actor] = hashlib.sha256(
            _canonical(dict(memory.present())).encode("utf-8")
        ).hexdigest()

    def verify_integrity(self, actor: str) -> bool:
        """True iff the actor's present still matches what the interpreter wrote."""
        memory = self.actors[actor]["memory"]
        current = hashlib.sha256(_canonical(dict(memory.present())).encode("utf-8")).hexdigest()
        return current == self._present_checksums.get(actor)

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def write_journal(self, path: str) -> int:
        """Write the delta journal as one JSON object per line. Returns count."""
        with open(path, "w", encoding="utf-8") as fh:
            for line in self.journal:
                fh.write(json.dumps(line, sort_keys=True) + "\n")
        return len(self.journal)