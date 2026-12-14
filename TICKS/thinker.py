"""Deliverable 3 — the 1-step thinker + authorized-transition validation.

The thinker is rules + genes only (no language model). Each tick it:

  1. Reads ``present`` (state + perception) and ``past`` (sliding window of
     changes) from memory.
  2. Predicts ONE step ahead and PROPOSES a transition
     ``{actor, state_before, action}``.
  3. The kernel (Captain Deltas) validates the proposal against the table of
     authorized transitions below. A transition that is not in the table is
     rejected.

Genes that drive the decision rules:
  * ``seuil_fuite``     — HP ratio under which the gladiator flees.
  * ``seuil_retour``    — HP ratio over which it returns to the fight.
  * ``taille_memoire``  — size of the sliding-window memory (N, default 5).
  * ``seuil_urgence``   — threat/urgency level that forces immediate action.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Authorized transition table: state_before -> {action -> state_after}
# Any proposal whose (state_before, action) pair is absent here is REJECTED.
# ---------------------------------------------------------------------------
AUTHORIZED_TRANSITIONS: Dict[str, Dict[str, str]] = {
    "IDLE": {
        "observe": "OBSERVE",
        "attack": "FIGHT",
        "flee": "FLEE",
        "recover": "RECOVER",
    },
    "OBSERVE": {
        "observe": "OBSERVE",
        "attack": "FIGHT",
        "flee": "FLEE",
        "recover": "RECOVER",
        "hold": "IDLE",
    },
    "FIGHT": {
        "attack": "FIGHT",
        "block": "FIGHT",
        "flee": "FLEE",
        "recover": "RECOVER",
        "hold": "FIGHT",
    },
    "FLEE": {
        "flee": "FLEE",
        "return": "FIGHT",
        "recover": "RECOVER",
        "hold": "FLEE",
    },
    "RECOVER": {
        "recover": "RECOVER",
        "return": "FIGHT",
        "flee": "FLEE",
        "hold": "RECOVER",
    },
    "DEAD": {},  # no transitions out of death
}

# Actions that are expected to change state (vs. pure perception).
STATE_CHANGING_ACTIONS = {"attack", "flee", "return", "recover", "hold"}


def is_authorized(state_before: str, action: str) -> bool:
    """True iff (state_before, action) exists in the authorized table."""
    return action in AUTHORIZED_TRANSITIONS.get(state_before, {})


def next_state(state_before: str, action: str) -> Optional[str]:
    """Target state of an authorized transition, or None if not authorized."""
    return AUTHORIZED_TRANSITIONS.get(state_before, {}).get(action)


class Thinker:
    """Deterministic 1-step decision maker. Proposes, never mutates state."""

    def __init__(
        self,
        actor: str,
        seuil_fuite: float = 0.30,
        seuil_retour: float = 0.55,
        taille_memoire: int = 5,
        seuil_urgence: float = 2.0,
    ) -> None:
        self.actor = actor
        self.seuil_fuite = float(seuil_fuite)
        self.seuil_retour = float(seuil_retour)
        self.taille_memoire = int(taille_memoire)
        self.seuil_urgence = float(seuil_urgence)

    # ------------------------------------------------------------------
    def propose(self, present: Dict[str, Any], past: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Predict one step and PROPOSE a transition. Does not execute it."""
        state_before = str(present.get("state", "IDLE"))
        hp_ratio = self._hp_ratio(present)
        enemy_hp = float(present.get("hp_enemy", 0.0))
        urgency = self._urgency(present, past)

        action = self._choose_action(state_before, hp_ratio, enemy_hp, urgency)
        return {"actor": self.actor, "state_before": state_before, "action": action}

    # ------------------------------------------------------------------
    def _choose_action(self, state_before: str, hp_ratio: float, enemy_hp: float, urgency: float) -> str:
        """Rule-based 1-step choice, gated by genes. Returns an authorized action."""
        alive = state_before != "DEAD"
        if not alive:
            return "hold"

        # Emergency: critically low HP -> flee (if authorized from this state).
        if hp_ratio <= self.seuil_fuite:
            if is_authorized(state_before, "flee"):
                return "flee"
            if is_authorized(state_before, "recover"):
                return "recover"
            return "hold"

        # High urgency (many threats / recent damage) -> act now.
        if urgency >= self.seuil_urgence:
            if is_authorized(state_before, "attack") and enemy_hp > 0:
                return "attack"
            if is_authorized(state_before, "block"):
                return "block"
            if is_authorized(state_before, "flee"):
                return "flee"
            return "hold"

        # Recovered enough -> return to the fight.
        if hp_ratio >= self.seuil_retour and is_authorized(state_before, "return"):
            return "return"

        # Healthy and enemy present -> keep fighting.
        if enemy_hp > 0 and is_authorized(state_before, "attack"):
            return "attack"

        # Nothing pressing -> observe / hold.
        if is_authorized(state_before, "observe"):
            return "observe"
        if is_authorized(state_before, "hold"):
            return "hold"
        return "hold"

    # ------------------------------------------------------------------
    @staticmethod
    def _hp_ratio(present: Dict[str, Any]) -> float:
        hp = float(present.get("hp_self", 0.0))
        max_hp = float(present.get("max_hp", 100.0)) or 100.0
        return hp / max_hp

    @staticmethod
    def _urgency(present: Dict[str, Any], past: List[Dict[str, Any]]) -> float:
        """Urgency from perception + recent damage events in the window."""
        urgency = float(present.get("urgency", 0.0))
        damage_events = sum(1 for e in past if e.get("kind") == "damage")
        return urgency + 0.5 * damage_events