"""Deliverable 2 — sliding-window memory.

Memory model (no "future" field is ever stored):

  present : current state + perception. Read-only from the outside; only the
            Captain Deltas interpreter writes it (``set_present``).
  past    : a sliding window of the last N *changes* only (transitions, damage,
            messages received). N is the gene ``taille_memoire`` (default 5).
  goal    : a persistent objective (e.g. "survive").

Only CHANGES are retained in ``past`` — never full state snapshots. That keeps
the window small and makes the thinker's 1-step prediction cheap.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass
from types import MappingProxyType
from typing import Any, Deque, Dict, List

DEFAULT_MEMORY_GENE = 5


@dataclass(frozen=True)
class ChangeEvent:
    """One retained change. Only changes are stored, never the whole state."""

    t: int
    kind: str  # "transition" | "damage" | "message" | "death"
    actor: str
    data: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SlidingWindowMemory:
    """Per-gladiator memory: present / past / goal.

    ``present()`` returns a read-only mapping, so ordinary code cannot mutate
    the stored state through it. The interpreter is the only writer.
    """

    def __init__(
        self,
        actor: str,
        goal: str = "survive",
        taille_memoire: int = DEFAULT_MEMORY_GENE,
        initial_state: str = "IDLE",
        initial_hp: float = 100.0,
        initial_enemy_hp: float = 100.0,
    ) -> None:
        self.actor = actor
        self.goal = goal
        self.n = max(1, int(taille_memoire))
        self._present: Dict[str, Any] = {
            "state": initial_state,
            "hp_self": float(initial_hp),
            "max_hp": float(initial_hp),
            "hp_enemy": float(initial_enemy_hp),
            "urgency": 0.0,
        }
        self._past: Deque[ChangeEvent] = deque(maxlen=self.n)

    # ---- present (written ONLY by the Captain Deltas interpreter) ----
    def set_present(self, state: Dict[str, Any]) -> None:
        """Replace the current state. Kernel-only; do not call from game code."""
        self._present = dict(state)

    def present(self) -> MappingProxyType:
        """Read-only view of the current state + perception."""
        return MappingProxyType(dict(self._present))

    def state(self) -> str:
        return str(self._present.get("state", "IDLE"))

    # ---- past (sliding window of changes) ----
    def record_change(self, event: ChangeEvent) -> None:
        self._past.append(event)

    def past(self) -> List[ChangeEvent]:
        return list(self._past)

    def past_dicts(self) -> List[Dict[str, Any]]:
        return [e.to_dict() for e in self._past]

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"SlidingWindowMemory(actor={self.actor!r}, n={self.n}, state={self.state()!r})"