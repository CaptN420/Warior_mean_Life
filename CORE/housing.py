"""Safe Hub and Quarantine Zone (master prompt, phases 1-2).

Backend-enforced capacities:
- Safe Hub: 8 gladiators, protected residence/recovery. No natural infection
  transmission inside. Entering never cures anything automatically.
- Quarantine: 4 gladiators, for transmissible infections / unstable mutations /
  containment flags. When full, new carriers are FLAGGED (never discarded).

Persistence: both zones serialize to plain dicts and are stored through
WorldStateStore (see CORE/persistence/world_state.py). Legacy saves simply
start with empty zones.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from CORE.infection import active_infections, has_transmissible_infection, stage_label
from . import progression as _progression


def _ensure_progression(warrior) -> Dict[str, Any]:
    return _progression.ensure_progression(warrior)

SAFE_HUB_CAPACITY = 8
QUARANTINE_CAPACITY = 4

# Genome stability below this marks a warrior as mutationally unstable and
# quarantine-eligible (master prompt phase 2).
UNSTABLE_STABILITY_THRESHOLD = 45.0


class CapacityError(Exception):
    """Raised when a zone is full. Callers must flag, never discard."""


class TransferError(Exception):
    """Raised when a transfer violates infection/containment rules."""


class Zone:
    """Fixed-capacity occupancy zone with dict persistence."""

    capacity = 0

    def __init__(self, capacity: Optional[int] = None):
        self.capacity = capacity if capacity is not None else type(self).capacity
        self.slots: Dict[int, str] = {}  # slot index -> warrior_id

    # ------------------------------------------------------------- occupancy
    def occupancy(self) -> Dict[str, int]:
        used = len(self.slots)
        return {"used": used, "free": max(0, self.capacity - used), "capacity": self.capacity}

    def is_full(self) -> bool:
        return len(self.slots) >= self.capacity

    def contains(self, warrior_id: str) -> bool:
        return warrior_id in self.slots.values()

    def slot_of(self, warrior_id: str) -> Optional[int]:
        for slot, wid in self.slots.items():
            if wid == warrior_id:
                return slot
        return None

    def _free_slot(self) -> int:
        used = set(self.slots.keys())
        for slot in range(self.capacity):
            if slot not in used:
                return slot
        raise CapacityError(f"{type(self).__name__} is full ({self.capacity}/{self.capacity})")

    def _next_slot(self) -> int:
        return self._free_slot()

    # ------------------------------------------------------------- mutation
    def assign(self, warrior_id: str, slot: Optional[int] = None) -> int:
        """Place a warrior; refuses duplicates. Raises CapacityError when full."""
        if self.contains(warrior_id):
            return self.slot_of(warrior_id)  # idempotent
        if self.is_full():
            raise CapacityError(f"{type(self).__name__} is full ({self.capacity}/{self.capacity})")
        target = slot if slot is not None and 0 <= slot < self.capacity and slot not in self.slots else self._next_slot()
        self.slots[target] = warrior_id
        return target

    def release(self, warrior_id: str) -> Optional[int]:
        """Remove a warrior; returns the freed slot index or None."""
        slot = self.slot_of(warrior_id)
        if slot is None:
            return None
        del self.slots[slot]
        return slot

    # ---------------------------------------------------------- serialization
    def to_dict(self) -> Dict[str, Any]:
        return {"capacity": self.capacity, "slots": {str(k): v for k, v in sorted(self.slots.items())}}

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "Zone":
        zone = cls(cls.capacity)
        if not data:
            return zone
        for key, wid in (data.get("slots") or {}).items():
            try:
                zone.slots[int(key)] = str(wid)
            except (TypeError, ValueError):
                continue
        # Enforce capacity defensively on load (legacy or corrupted saves).
        if len(zone.slots) > zone.capacity:
            for slot in sorted(zone.slots.keys(), reverse=True)[: len(zone.slots) - zone.capacity]:
                del zone.slots[slot]
        return zone


class SafeHub(Zone):
    """Protected residence and recovery area. Capacity 8, enforced backend-side."""

    capacity = SAFE_HUB_CAPACITY

    def admit(self, warrior, genome_stability: Optional[float] = None) -> int:
        """Admit a warrior. Transmissible infections block admission unless the
        infection is cleared or verified non-transmissible (stable/cleared)."""
        if has_transmissible_infection(warrior):
            raise TransferError(
                f"{warrior.identity.name} carries a transmissible infection and cannot "
                f"occupy a Safe Hub slot; quarantine is required.")
        if genome_stability is not None and genome_stability < UNSTABLE_STABILITY_THRESHOLD:
            raise TransferError(
                f"{warrior.identity.name} genome stability {genome_stability:.0f}% is below the "
                f"Safe Hub threshold ({UNSTABLE_STABILITY_THRESHOLD:.0f}%); quarantine recommended.")
        return self.assign(warrior.id)

    def is_protected(self, warrior_id: str) -> bool:
        """True while the warrior rests inside the hub: natural transmission off."""
        return self.contains(warrior_id)

    def status(self, warrior, genome_stability: Optional[float] = None) -> Dict[str, Any]:
        """Hub inspection view: health, stamina, equipment, level/xp, genome,
        mutations and conditions."""
        prog = _ensure_progression(warrior)
        equip_names = []
        for item_id in (warrior.equipment or {}).values():
            data = (warrior.inventory_items or {}).get(item_id)
            if data:
                equip_names.append(data.get("name", item_id))
        return {
            "warrior_id": warrior.id,
            "name": warrior.identity.name,
            "level": warrior.level,
            "xp": int(prog.get("xp", 0)),
            "total_xp": int(prog.get("total_xp", 0)),
            "health": {"current": round(warrior.health, 1), "max": warrior.max_health},
            "stamina": {"current": round(warrior.stamina, 1), "max": warrior.max_stamina},
            "mana": {"current": round(warrior.mana, 1), "max": warrior.max_mana},
            "equipment": equip_names,
            "genome_version": warrior.genome.version,
            "genome_stability": genome_stability,
            "mutations": [e.get("event") for e in warrior.genome.evolution_history[-10:]],
            "infections": active_infections(warrior),
            "slot": self.slot_of(warrior.id),
        }

    def to_dict(self) -> Dict[str, Any]:
        data = super().to_dict()
        data["protected"] = True
        return data


class QuarantineZone(Zone):
    """Containment for transmissible infections / unstable mutations. Capacity 4.

    When full, `intake` returns None and the caller MUST flag the warrior as
    requiring containment (HousingState.containment_pending) — never discard.
    """

    capacity = QUARANTINE_CAPACITY

    def eligible(self, warrior, genome_stability: Optional[float] = None) -> Dict[str, Any]:
        """Why this warrior belongs in quarantine (empty reasons = voluntary)."""
        reasons: List[str] = []
        for infection_type, record in active_infections(warrior).items():
            if record.get("stage") in {"infected", "mutating"}:
                reasons.append(f"{infection_type}:{record['stage']}")
        if genome_stability is not None and genome_stability < UNSTABLE_STABILITY_THRESHOLD:
            reasons.append(f"unstable_mutation:{genome_stability:.0f}")
        if getattr(warrior, "requires_containment", False):
            reasons.append("containment_flag")
        return {"eligible": bool(reasons), "reasons": reasons}

    def intake(self, warrior, genome_stability: Optional[float] = None) -> Optional[int]:
        """Admit into quarantine. Returns slot, or None when full (caller flags)."""
        if self.is_full():
            return None
        return self.assign(warrior.id)

    def can_release(self, warrior, genome_stability: Optional[float] = None) -> Dict[str, Any]:
        """Controlled release rules: infection cleared/non-transmissible AND
        stability recovered, or explicit override."""
        blockers: List[str] = []
        for infection_type, record in active_infections(warrior).items():
            if record.get("stage") in {"infected", "mutating"}:
                blockers.append(f"{infection_type}:{stage_label(infection_type, record['stage'])} still transmissible")
        if genome_stability is not None and genome_stability < UNSTABLE_STABILITY_THRESHOLD:
            blockers.append(f"genome stability {genome_stability:.0f}% below {UNSTABLE_STABILITY_THRESHOLD:.0f}%")
        return {"allowed": not blockers, "blockers": blockers}

    def status(self, warrior, genome_stability: Optional[float] = None) -> Dict[str, Any]:
        """Quarantine slot view: id, name, infection type/stage/severity,
        genome stability, symptoms, containment status."""
        from CORE.infection import SYMPTOMS
        infections = active_infections(warrior)
        infection_views = {}
        for infection_type, record in infections.items():
            stage = record.get("stage", "exposed")
            infection_views[infection_type] = {
                "stage": stage,
                "stage_label": stage_label(infection_type, stage),
                "severity": round(float(record.get("severity", 0.0)), 3),
                "transmissible": stage in {"infected", "mutating"},
                "symptoms": SYMPTOMS.get(infection_type, {}).get(stage, []),
            }
        return {
            "warrior_id": warrior.id,
            "name": warrior.identity.name,
            "infections": infection_views,
            "genome_stability": genome_stability,
            "genome_version": warrior.genome.version,
            "contained": self.contains(warrior.id),
            "requires_containment": bool(getattr(warrior, "requires_containment", False)),
            "slot": self.slot_of(warrior.id),
        }


class HousingState:
    """Aggregate persisted state: both zones + emergency containment pending list."""

    def __init__(self, safe_hub: Optional[SafeHub] = None,
                 quarantine: Optional[QuarantineZone] = None):
        self.safe_hub = safe_hub or SafeHub()
        self.quarantine = quarantine or QuarantineZone()
        self.containment_pending: List[Dict[str, Any]] = []  # flagged, never discarded
        self.log: List[Dict[str, Any]] = []

    # ------------------------------------------------------------- transfers
    def move_to_safe_hub(self, warrior, genome_stability: Optional[float] = None) -> int:
        slot = self.safe_hub.admit(warrior, genome_stability)
        self._log(f"{warrior.identity.name} admitted to Safe Hub slot {slot:02d}")
        self._resolve_pending(warrior.id)
        return slot

    def move_to_quarantine(self, warrior, genome_stability: Optional[float] = None) -> Optional[int]:
        slot = self.quarantine.intake(warrior, genome_stability)
        if slot is None:
            self.flag_requires_containment(warrior, "quarantine_full")
            self._log(f"WARNING: {warrior.identity.name} requires containment — quarantine full "
                      f"({self.quarantine.capacity}/{self.quarantine.capacity})")
            return None
        self.safe_hub.release(warrior.id)
        self._log(f"{warrior.identity.name} admitted to Quarantine slot {slot:02d}")
        self._resolve_pending(warrior.id)
        return slot

    def release_from_quarantine(self, warrior, genome_stability: Optional[float] = None,
                                override: bool = False, destination: str = "safe_hub") -> Dict[str, Any]:
        """Controlled release. Refuses while transmissible infection or unstable
        genome, unless explicit override (player management)."""
        verdict = self.quarantine.can_release(warrior, genome_stability)
        if not verdict["allowed"] and not override:
            return {"released": False, "blockers": verdict["blockers"]}
        self.quarantine.release(warrior.id)
        if destination == "safe_hub":
            try:
                self.safe_hub.admit(warrior, genome_stability)
            except (TransferError, CapacityError) as exc:
                self.flag_requires_containment(warrior, str(exc))
                return {"released": False, "blockers": [str(exc)]}
        self._log(f"{warrior.identity.name} released from quarantine -> {destination}")
        return {"released": True, "destination": destination, "override": override,
                "blockers": []}

    def flag_requires_containment(self, warrior, reason: str) -> None:
        warrior.requires_containment = True
        entry = {"warrior_id": warrior.id, "name": warrior.identity.name,
                 "reason": reason, "flagged_at": time.time()}
        if not any(p["warrior_id"] == warrior.id for p in self.containment_pending):
            self.containment_pending.append(entry)

    def clear_containment_flag(self, warrior) -> None:
        warrior.requires_containment = False
        self._resolve_pending(warrior.id)

    def _resolve_pending(self, warrior_id: str) -> None:
        self.containment_pending = [p for p in self.containment_pending if p["warrior_id"] != warrior_id]

    def _log(self, message: str) -> None:
        self.log.append({"timestamp": time.time(), "message": message})
        del self.log[:-100]

    # ---------------------------------------------------------- serialization
    def to_dict(self) -> Dict[str, Any]:
        return {
            "safe_hub": self.safe_hub.to_dict(),
            "quarantine": self.quarantine.to_dict(),
            "containment_pending": self.containment_pending,
            "log": self.log[-50:],
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "HousingState":
        data = data or {}
        state = cls(SafeHub.from_dict(data.get("safe_hub")),
                    QuarantineZone.from_dict(data.get("quarantine")))
        state.containment_pending = list(data.get("containment_pending") or [])
        state.log = list(data.get("log") or [])
        return state