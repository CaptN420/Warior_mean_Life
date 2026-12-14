"""Squad / team coordination system for raid squads (e.g. BLACK_LOOTERS).

Design rules honoured here:
- Shared team knowledge lives in its OWN controlled memory and never overwrites
  an individual warrior's memory, genome, personality or lineage.
- Loot is subordinate to combat/survival emergencies (doctrine flags).
- Opponent defeat is verified against real warrior state, never assumed.
- The squad can retreat when the whole group faces unacceptable risk.

This module is deliberately decoupled from the ΔCaptN interpreter (the
interpreter duck-types these objects), so there are no circular imports.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# Loot categories required by the raid doctrine. "Unknown" is a valid state for
# un-inspected containers; it is never treated as valuable until evaluated.
LOOT_CATEGORIES = ("Common", "Uncommon", "Rare", "Epic", "Legendary", "Unknown")
LOOT_CATEGORY_ORDER = {name: index for index, name in enumerate(LOOT_CATEGORIES)}


class SquadError(ValueError):
    """Raised for invalid squad operations."""


@dataclass
class SquadDoctrine:
    """Team-level priority configuration for a raid squad.

    Higher number = higher priority. Doctrine is data, not hardcoded logic: the
    interpreter and raid cycle read these values to make decisions.
    """
    team_priority: int = 95
    combat_priority: int = 100
    loot_priority: int = 70
    survival_priority: int = 95
    extraction_priority: int = 100

    # Behavioural invariants (the raid combat doctrine).
    finish_hostiles: bool = True            # do not leave hostiles alive when safe
    protect_allies_before_loot: bool = True  # allies in danger outrank optional loot
    verify_defeat_before_secure: bool = True  # verify kills before declaring secure
    never_abandon_member: bool = True       # extraction waits for members
    loot_suspended_during_combat: bool = True  # no looting while threats are active
    retreat_on_unacceptable_risk: bool = True

    def to_dict(self) -> dict:
        return {
            "team_priority": self.team_priority,
            "combat_priority": self.combat_priority,
            "loot_priority": self.loot_priority,
            "survival_priority": self.survival_priority,
            "extraction_priority": self.extraction_priority,
            "finish_hostiles": self.finish_hostiles,
            "protect_allies_before_loot": self.protect_allies_before_loot,
            "verify_defeat_before_secure": self.verify_defeat_before_secure,
            "never_abandon_member": self.never_abandon_member,
            "loot_suspended_during_combat": self.loot_suspended_during_combat,
            "retreat_on_unacceptable_risk": self.retreat_on_unacceptable_risk,
        }

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "SquadDoctrine":
        data = data or {}
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class SquadMemberState:
    """Per-member snapshot tracked by the squad (does not replace warrior state)."""
    warrior_id: str
    name: str
    role: str = ""
    status: str = "active"  # active | injured | dead | extracted
    health_percent: float = 100.0
    stamina_percent: float = 100.0
    is_alive: bool = True

    def to_dict(self) -> dict:
        return {
            "warrior_id": self.warrior_id, "name": self.name, "role": self.role,
            "status": self.status, "health_percent": self.health_percent,
            "stamina_percent": self.stamina_percent, "is_alive": self.is_alive,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SquadMemberState":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


class Squad:
    """A persistent raid squad: identity, doctrine, controlled shared memory and history."""

    FORMAT = "warrior_road_life/squad"
    VERSION = 1

    def __init__(self, name: str, squad_id: Optional[str] = None, leader_id: Optional[str] = None,
                 doctrine: Optional[SquadDoctrine] = None, created_at: Optional[float] = None):
        if not name or not str(name).strip():
            raise SquadError("Squad name is required")
        self.name = str(name).strip().upper()
        self.squad_id = squad_id or str(uuid.uuid4())
        self.leader_id = leader_id
        self.doctrine = doctrine or SquadDoctrine()
        self.created_at = created_at or time.time()

        # Controlled team memory — separate from every warrior's personal memory.
        self.shared_memory: Dict[str, Any] = {}
        self.discoveries: List[Dict[str, Any]] = []
        self.enemy_intel: Dict[str, Dict[str, Any]] = {}
        self.shared_targets: Dict[str, Dict[str, Any]] = {}
        self.raid_history: List[Dict[str, Any]] = []
        self.loot_history: List[Dict[str, Any]] = []
        self.formation: str = "line"
        self.extraction_status: str = "none"  # none | ready | in_progress | complete
        self.member_status: Dict[str, SquadMemberState] = {}
        self.support_requests: List[Dict[str, Any]] = []

    # -- membership -------------------------------------------------------------
    def add_member(self, warrior, role: str = "") -> SquadMemberState:
        state = SquadMemberState(
            warrior_id=warrior.id, name=warrior.identity.name, role=role,
            health_percent=100.0 * warrior.health / max(1.0, warrior.max_health),
            stamina_percent=100.0 * warrior.stamina / max(1.0, warrior.max_stamina),
            is_alive=warrior.is_alive,
        )
        self.member_status[state.warrior_id] = state
        if not self.leader_id:
            self.leader_id = state.warrior_id
        return state

    def remove_member(self, warrior_id: str) -> None:
        self.member_status.pop(warrior_id, None)
        if self.leader_id == warrior_id:
            remaining = list(self.member_status)
            self.leader_id = remaining[0] if remaining else None

    def member_ids(self) -> List[str]:
        return list(self.member_status)

    def set_role(self, warrior_id: str, role: str) -> None:
        state = self.member_status.get(warrior_id)
        if state:
            state.role = role

    # -- controlled team memory (never touches warrior.memory) ------------------
    def share_discovery(self, warrior_id: str, kind: str, detail: str = "") -> Dict[str, Any]:
        entry = {
            "id": str(uuid.uuid4()), "from": warrior_id, "kind": kind,
            "detail": detail, "timestamp": time.time(),
        }
        self.discoveries.append(entry)
        self.shared_memory.setdefault("discoveries", {})[kind] = entry
        return entry

    def share_threat(self, warrior_id: str, threat_id: str, severity: float = 0.0) -> Dict[str, Any]:
        intel = self.enemy_intel.setdefault(threat_id, {})
        intel.update({"last_reported_by": warrior_id, "severity": severity, "timestamp": time.time()})
        self.shared_memory["threats"] = self.enemy_intel
        return intel

    def share_target(self, warrior_id: str, target_id: str, priority: int = 0) -> Dict[str, Any]:
        entry = self.shared_targets.setdefault(target_id, {})
        entry.update({"priority": priority, "last_reported_by": warrior_id, "timestamp": time.time()})
        return entry

    def update_knowledge(self, warrior_id: str, key: str, value: Any) -> None:
        self.shared_memory[key] = {"value": value, "from": warrior_id, "timestamp": time.time()}

    def request_support(self, warrior_id: str, reason: str) -> Dict[str, Any]:
        request = {"from": warrior_id, "reason": reason, "timestamp": time.time()}
        self.support_requests.append(request)
        self.shared_memory["support_requests"] = self.support_requests
        return request

    def knowledge(self, key: str, default: Any = None) -> Any:
        entry = self.shared_memory.get(key)
        if isinstance(entry, dict) and "value" in entry:
            return entry["value"]
        return default if entry is None else entry

    # -- team state -------------------------------------------------------------
    def sync_members(self, warriors: List[Any]) -> None:
        """Refresh member snapshots from live warrior state (read-only w.r.t. warriors)."""
        by_id = {w.id: w for w in warriors}
        for warrior_id, state in self.member_status.items():
            warrior = by_id.get(warrior_id)
            if warrior is None:
                continue
            state.is_alive = warrior.is_alive
            state.health_percent = 100.0 * warrior.health / max(1.0, warrior.max_health)
            state.stamina_percent = 100.0 * warrior.stamina / max(1.0, warrior.max_stamina)
            if not warrior.is_alive:
                state.status = "dead"
            elif state.health_percent < 35:
                state.status = "injured"
            elif state.status != "extracted":
                state.status = "active"

    def member_count(self) -> int:
        return len(self.member_status)

    def alive_member_count(self) -> int:
        return sum(1 for s in self.member_status.values() if s.is_alive)

    def allies_in_danger(self, warriors: List[Any], threshold: float = 35.0) -> List[Any]:
        """Alive members (excluding the caller) whose health is below threshold."""
        by_id = {w.id: w for w in warriors}
        danger = []
        for warrior_id, state in self.member_status.items():
            warrior = by_id.get(warrior_id)
            if warrior is None or not warrior.is_alive:
                continue
            hp = 100.0 * warrior.health / max(1.0, warrior.max_health)
            if hp < threshold:
                danger.append(warrior)
        return danger

    def leader(self):
        if not self.leader_id:
            return None
        return self.leader_id

    def elect_leader(self, warrior_id: str) -> None:
        if warrior_id not in self.member_status:
            raise SquadError("Cannot elect a non-member as squad leader")
        self.leader_id = warrior_id

    # -- raid / loot history ----------------------------------------------------
    def record_raid(self, result: Dict[str, Any]) -> None:
        result = dict(result)
        result.setdefault("timestamp", time.time())
        self.raid_history.append(result)
        self.shared_memory["last_raid"] = result

    def record_loot(self, entry: Dict[str, Any]) -> None:
        entry = dict(entry)
        entry.setdefault("timestamp", time.time())
        self.loot_history.append(entry)
        self.shared_memory["last_loot"] = entry

    # -- serialization ----------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "format": self.FORMAT, "version": self.VERSION, "squad_id": self.squad_id,
            "name": self.name, "leader_id": self.leader_id, "doctrine": self.doctrine.to_dict(),
            "created_at": self.created_at, "formation": self.formation,
            "extraction_status": self.extraction_status,
            "member_status": {k: v.to_dict() for k, v in self.member_status.items()},
            "shared_memory": self.shared_memory, "discoveries": self.discoveries,
            "enemy_intel": self.enemy_intel, "shared_targets": self.shared_targets,
            "raid_history": self.raid_history, "loot_history": self.loot_history,
            "support_requests": self.support_requests,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Squad":
        if not isinstance(data, dict):
            raise SquadError("Squad payload must be an object")
        if data.get("format") not in (None, cls.FORMAT):
            raise SquadError("Unsupported squad format")
        squad = cls(
            name=data.get("name", "SQUAD"), squad_id=data.get("squad_id"),
            leader_id=data.get("leader_id"),
            doctrine=SquadDoctrine.from_dict(data.get("doctrine")),
            created_at=data.get("created_at"),
        )
        squad.formation = data.get("formation", "line")
        squad.extraction_status = data.get("extraction_status", "none")
        squad.shared_memory = data.get("shared_memory", {})
        squad.discoveries = data.get("discoveries", [])
        squad.enemy_intel = data.get("enemy_intel", {})
        squad.shared_targets = data.get("shared_targets", {})
        squad.raid_history = data.get("raid_history", [])
        squad.loot_history = data.get("loot_history", [])
        squad.support_requests = data.get("support_requests", [])
        for warrior_id, member in data.get("member_status", {}).items():
            squad.member_status[warrior_id] = SquadMemberState.from_dict(member)
        return squad


class CombatView:
    """Read-only combat context handed to the ΔCaptN interpreter.

    Holds real warrior references so the interpreter can VERIFY combat results
    (an opponent is defeated only when its actual state says so), query allies in
    danger, and select/prioritise targets. It never mutates warriors itself.
    """

    def __init__(self, self_warrior: Optional[Any], opponents: List[Any], allies: List[Any]):
        self.self_warrior = self_warrior
        self._opponents = list(opponents or [])
        self._allies = [a for a in (allies or []) if not (self_warrior and a.id == self_warrior.id)]

    @property
    def alive_opponents(self) -> List[Any]:
        return [o for o in self._opponents if o.is_alive]

    @property
    def alive_allies(self) -> List[Any]:
        return [a for a in self._allies if a.is_alive]

    def opponent_by_id(self, opponent_id: Optional[str]):
        if not opponent_id:
            return None
        return next((o for o in self._opponents if o.id == opponent_id), None)

    def nearest_opponent(self):
        if not self.self_warrior or not self.alive_opponents:
            return None
        return min(self.alive_opponents,
                   key=lambda o: abs(o.position[0] - self.self_warrior.position[0])
                   + abs(o.position[1] - self.self_warrior.position[1]))

    def is_defeated(self, opponent_id: Optional[str]) -> bool:
        """Verification: an opponent is defeated only if its real state is dead."""
        opponent = self.opponent_by_id(opponent_id)
        if opponent is None:
            return False
        return (not opponent.is_alive) or opponent.health <= 0

    def allies_in_danger(self, threshold: float = 35.0) -> List[Any]:
        danger = []
        for ally in self.alive_allies:
            hp = 100.0 * ally.health / max(1.0, ally.max_health)
            if hp < threshold:
                danger.append(ally)
        return danger

    def highest_threat(self):
        """Opponent with the lowest health among those currently engaged (finish priority)."""
        alive = self.alive_opponents
        if not alive:
            return None
        return min(alive, key=lambda o: o.health)

    def opponent_count(self) -> int:
        return len(self.alive_opponents)

    def all_defeated(self) -> bool:
        return len(self.alive_opponents) == 0

    def to_snapshot(self) -> Dict[str, Any]:
        nearest = self.nearest_opponent()
        return {
            "opponent_count": self.opponent_count(),
            "ally_count": len(self.alive_allies),
            "all_defeated": self.all_defeated(),
            "nearest_opponent_id": nearest.id if nearest else None,
            "nearest_opponent_health": float(nearest.health) if nearest else 0.0,
            "allies_in_danger": len(self.allies_in_danger()),
        }