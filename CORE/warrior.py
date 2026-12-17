"""Persistent Warrior entity: identity, genome, memory, behavior and state."""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
import time
import numpy as np
from .identity.warrior_identity import WarriorIdentity
from .genome.genome import Genome
from .memory.memory import WarriorMemory, MemoryEntry, MemoryType
from . import progression as _progression

ACTIONS = ("move_up", "move_down", "move_left", "move_right", "attack", "block", "dodge", "magic")

@dataclass
class Warrior:
    identity: WarriorIdentity
    genome: Genome
    memory: WarriorMemory
    health: Optional[float] = None
    max_health: float = 0.0
    stamina: Optional[float] = None
    max_stamina: float = 0.0
    mana: Optional[float] = None
    max_mana: float = 0.0
    position: tuple[int, int] = (1, 1)
    inventory: Dict[str, int] = field(default_factory=dict)
    inventory_items: Dict[str, dict] = field(default_factory=dict)
    equipment: Dict[str, str] = field(default_factory=dict)
    status_effects: List[str] = field(default_factory=list)
    is_alive: bool = True
    behavior_program: str = ""
    provenance: Dict[str, Any] = field(default_factory=dict)
    statistics: Dict[str, Any] = field(default_factory=dict)
    last_observations: Dict[str, Any] = field(default_factory=dict)
    progression: Dict[str, Any] = field(default_factory=dict)  # XP/levels; never mutates the genome
    # --- Master prompt extension (additive; legacy saves default to empty) ---
    infections: Dict[str, Any] = field(default_factory=dict)   # infection type -> stage record
    known_spells: List[str] = field(default_factory=list)      # personally learned spell ids
    active_spell: Optional[str] = None                         # spell currently activated
    lab_id: Optional[str] = None                               # assigned laboratory id
    requires_containment: bool = False                         # quarantine-full emergency flag
    # Cursed-spell active effects (master prompt section 3). Keyed by spell_id;
    # each value: {"spell_id", "opcode", "expires_step", "params"}. Legacy saves
    # default to empty, so old worlds load unchanged.
    spell_effects: Dict[str, Any] = field(default_factory=dict)
    # Phase 7: persistent knowledge store (TEMP/PERMANENT/GENE data system).
    # Keyed by data name; each value is a structured record dict. Survives
    # combat and program restarts. Legacy saves default to empty, so old
    # worlds load unchanged.
    permanent_knowledge: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        endurance = self.genome.get_trait("endurance")
        intelligence = self.genome.get_trait("intelligence")
        if self.max_health <= 0:
            self.max_health = 50 + ((endurance.value if endurance else 0.5) * 100)
        if self.max_stamina <= 0:
            self.max_stamina = 100 + ((endurance.value if endurance else 0.5) * 50)
        if self.max_mana <= 0:
            self.max_mana = 50 + ((intelligence.value if intelligence else 0.5) * 100)
        if self.health is None: self.health = self.max_health
        if self.stamina is None: self.stamina = self.max_stamina
        if self.mana is None: self.mana = self.max_mana
        self.health = min(max(0.0, float(self.health)), self.max_health)
        self.stamina = min(max(0.0, float(self.stamina)), self.max_stamina)
        self.mana = min(max(0.0, float(self.mana)), self.max_mana)
        self.position = (int(self.position[0]), int(self.position[1]))
        self.is_alive = bool(self.is_alive and self.health > 0)

    @property
    def id(self) -> str:
        return self.identity.warrior_id

    @property
    def display_id(self) -> str:
        """Human-readable stable code derived from the UUID (e.g. WRL-GLAD-042713).

        Display only — the authoritative unique identifier remains warrior_id.
        """
        hex_part = self.id.replace("-", "")[:6]
        try:
            number = int(hex_part, 16) % 1_000_000
        except ValueError:
            number = 0
        return f"WRL-GLAD-{number:06d}"

    @property
    def level(self) -> int:
        return int(_progression.ensure_progression(self)["level"])

    def refresh_max_stats(self) -> Dict[str, Any]:
        """Recompute max health/stamina/mana from genome + level (idempotent)."""
        return _progression.recalculate_stats(self)

    def award_xp(self, amount: float, source: str = _progression.XP_SOURCE_COMBAT,
                 note: str = "") -> Dict[str, Any]:
        """Add XP and process level-ups. Genome trait values are never modified."""
        return _progression.award_xp(self, amount, source=source, note=note)

    def progression_summary(self) -> Dict[str, Any]:
        return _progression.summary(self)

    def take_damage(self, amount: float) -> float:
        if not self.is_alive:
            return 0.0
        damage = max(0.0, float(amount))
        actual = min(self.health, damage)
        self.health = max(0.0, self.health - actual)
        if self.health <= 0:
            self.is_alive = False
        self.statistics["damage_received"] = self.statistics.get("damage_received", 0.0) + actual
        return actual

    def recover_stamina(self, amount: float) -> None:
        self.stamina = min(self.max_stamina, self.stamina + max(0.0, float(amount)))

    def recover_health(self, amount: float) -> None:
        if self.is_alive:
            self.health = min(self.max_health, self.health + max(0.0, float(amount)))

    def get_observations(self, opponents: Optional[list["Warrior"]] = None, allies: Optional[list["Warrior"]] = None) -> Dict[str, Any]:
        opponents = [w for w in (opponents or []) if w.is_alive]
        allies = [w for w in (allies or []) if w.is_alive and w.id != self.id]
        nearest = min(opponents, key=lambda w: abs(w.position[0]-self.position[0]) + abs(w.position[1]-self.position[1]), default=None)
        distance = (abs(nearest.position[0]-self.position[0]) + abs(nearest.position[1]-self.position[1])) if nearest else 999.0
        obs = {
            "enemy_distance": float(distance), "enemy_health": float(nearest.health if nearest else 0),
            "own_health": float(self.health), "health_percent": 100.0*self.health/self.max_health if self.max_health else 0.0,
            "stamina": float(self.stamina), "mana": float(self.mana), "ally_count": len(allies),
            "enemy_count": len(opponents), "enemy_near": bool(nearest and distance <= 3),
            "under_attack": bool(nearest and distance <= 1),
            "weapon_available": any(item.get("item_type") == "WEAPON" for item in self.inventory_items.values()),
            "position_x": self.position[0],
            "position_y": self.position[1], "opponent_id": nearest.id if nearest else None,
            "opponent_name": nearest.identity.name if nearest else None,
        }
        self.last_observations = obs
        return obs

    def equipment_bonus(self, attribute: str) -> float:
        """Sum of a raw attribute plus any stat modifiers from equipped items."""
        total = 0.0
        for item_id in self.equipment.values():
            data = self.inventory_items.get(item_id, {})
            total += float(data.get(attribute, 0.0) or 0.0)
            modifiers = data.get("modifiers") or {}
            if attribute in modifiers:
                total += float(modifiers[attribute])
        return total

    def use_potion(self, item_id: str) -> Dict[str, Any]:
        """Consume one unit of a stackable consumable the warrior owns.

        Validates ownership, category and expiry BEFORE mutating anything.
        Applies heal/stamina/mana effects, decrements the stack (removing the
        entry at zero) and records the use in statistics and memory.
        """
        data = self.inventory_items.get(item_id)
        if data is None:
            return {"success": False, "error": "Warrior does not own that item"}
        if not self.is_alive:
            return {"success": False, "error": "Warrior is dead"}
        category = data.get("category") or data.get("item_type")
        if category != "CONSUMABLE":
            return {"success": False, "error": "Item is not a consumable"}
        expires = data.get("expires_at")
        if expires is not None and time.time() >= float(expires):
            self._remove_consumable_entry(item_id, data)
            return {"success": False, "error": "Item has expired", "expired": True}
        effect = data.get("effect") or {}
        heal = float(effect.get("heal", 0.0) or 0.0)
        stamina = float(effect.get("stamina", 0.0) or 0.0)
        mana = float(effect.get("mana", 0.0) or 0.0)
        if heal <= 0 and stamina <= 0 and mana <= 0:
            return {"success": False, "error": "Consumable has no effect"}
        applied: Dict[str, float] = {}
        if heal > 0:
            before = self.health
            self.recover_health(heal)
            applied["heal"] = round(self.health - before, 2)
        if stamina > 0:
            before = self.stamina
            self.recover_stamina(stamina)
            applied["stamina"] = round(self.stamina - before, 2)
        if mana > 0:
            before = self.mana
            self.mana = min(self.max_mana, self.mana + mana)
            applied["mana"] = round(self.mana - before, 2)
        stack = int(data.get("stack_size", 1) or 1)
        remaining = stack - 1
        if remaining > 0:
            data["stack_size"] = remaining
        else:
            self._remove_consumable_entry(item_id, data)
        self.statistics["potions_used"] = self.statistics.get("potions_used", 0) + 1
        self.remember(MemoryType.DISCOVERY,
                      f"Used {data.get('name', 'potion')}: {applied}", 0.5,
                      ["potion", "consumable"], "ludus")
        return {"success": True, "item": data.get("name", "Potion"),
                "applied": applied, "stack_remaining": remaining}

    def use_spellbook(self, item_id: str) -> Dict[str, Any]:
        """Read a single-use spellbook: learn the spell, transmit it to the
        lineage (heritable genome entry), then consume the book.

        Validates ownership/category/aliveness BEFORE mutating anything.
        """
        from . import spells as _spells
        from EQUIPMENT.inventory.item import Item

        data = self.inventory_items.get(item_id)
        if data is None:
            return {"learned": False, "error": "Warrior does not own that item"}
        if not self.is_alive:
            return {"learned": False, "error": "Warrior is dead"}
        category = data.get("category") or data.get("item_type")
        if category != "SPELLBOOK":
            return {"learned": False, "error": "Item is not a spellbook"}
        item = Item.from_dict(data)
        result = _spells.learn_from_spellbook(self, item)
        if result.get("learned"):
            self._remove_consumable_entry(item_id, data)
            self.statistics["spellbooks_read"] = int(self.statistics.get("spellbooks_read", 0)) + 1
            self.remember(MemoryType.DISCOVERY,
                          f"Read {data.get('name', 'spellbook')}: learned {result.get('spell')} "
                          f"(transmitted to lineage{', cursed' if result.get('cursed') else ''})",
                          0.7, ["spell", "spellbook", result.get("school", "")], "ludus")
        return result

    def _remove_consumable_entry(self, item_id: str, data: dict) -> None:
        """Remove a consumable entry from inventory/equipment/counts."""
        self.inventory_items.pop(item_id, None)
        for slot, equipped in list(self.equipment.items()):
            if equipped == item_id:
                self.equipment.pop(slot, None)
        name = str(data.get("name") or "Unnamed Item")
        if name in self.inventory:
            self.inventory[name] = max(0, self.inventory[name] - 1)
            if self.inventory[name] == 0:
                self.inventory.pop(name, None)

    def think(self, observations: Dict[str, float]) -> str:
        if not self.is_alive:
            return "dead"
        network = self.genome.neural_network
        if network is None:
            return "observe"
        keys = ("enemy_distance", "enemy_health", "own_health", "health_percent", "stamina", "mana", "ally_count", "enemy_count", "position_x", "position_y")
        values = [float(observations.get(k, 0.0) or 0.0) for k in keys[:network.input_size]]
        values = (values + [0.0] * network.input_size)[:network.input_size]
        # Normalize large world values to keep the network numerically stable.
        values = [v / 100.0 if abs(v) > 1 else v for v in values]
        output = network.forward(np.asarray(values, dtype=float)).reshape(-1)
        if output.size == 0:
            return "observe"
        if output.size == 4:  # Compatibility mapping for legacy four-output genomes.
            return ("attack", "block", "dodge", "magic")[int(np.argmax(output))]
        return ACTIONS[int(np.argmax(output)) % len(ACTIONS)]

    def remember(self, kind: MemoryType, content: str, significance: float = 0.5, tags: Optional[list[str]] = None, source: str = "simulation") -> None:
        import uuid
        self.memory.store(MemoryEntry(str(uuid.uuid4()), kind, content, significance, tags=tags or [], source=source))

    def to_dict(self) -> dict:
        return {
            "identity": self.identity.to_dict(), "genome": self.genome.to_dict(), "memory": self.memory.to_dict(),
            "health": self.health, "max_health": self.max_health, "stamina": self.stamina,
            "max_stamina": self.max_stamina, "mana": self.mana, "max_mana": self.max_mana,
            "position": list(self.position), "inventory": self.inventory, "inventory_items": self.inventory_items, "equipment": self.equipment,
            "status_effects": self.status_effects, "is_alive": self.is_alive,
            "behavior_program": self.behavior_program, "provenance": self.provenance,
            "statistics": self.statistics, "progression": self.progression,
            "infections": self.infections, "known_spells": self.known_spells,
            "active_spell": self.active_spell, "lab_id": self.lab_id,
            "requires_containment": self.requires_containment,
            "spell_effects": self.spell_effects,
            "permanent_knowledge": self.permanent_knowledge,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Warrior":
        genome = Genome.from_dict(data["genome"])
        if not genome.validate():
            raise ValueError("Warrior genome checksum validation failed")
        return cls(identity=WarriorIdentity.from_dict(data["identity"]), genome=genome,
                   memory=WarriorMemory.from_dict(data.get("memory", {})), health=data.get("health", 100),
                   max_health=data.get("max_health", 100), stamina=data.get("stamina", 100),
                   max_stamina=data.get("max_stamina", 100), mana=data.get("mana", 50),
                   max_mana=data.get("max_mana", 50), position=tuple(data.get("position", (1, 1))),
                   inventory=data.get("inventory", {}), inventory_items=data.get("inventory_items", {}), equipment=data.get("equipment", {}),
                   status_effects=data.get("status_effects", []), is_alive=data.get("is_alive", True),
                   behavior_program=data.get("behavior_program", ""), provenance=data.get("provenance", {}),
                   statistics=data.get("statistics", {}), progression=data.get("progression", {}) or {},
                   infections=data.get("infections", {}) or {},
                   known_spells=data.get("known_spells", []) or [],
                   active_spell=data.get("active_spell"),
                   lab_id=data.get("lab_id"),
                   requires_containment=bool(data.get("requires_containment", False)),
                   spell_effects=data.get("spell_effects", {}) or {},
                   permanent_knowledge=data.get("permanent_knowledge", {}) or {})

    def __repr__(self):
        return f"Warrior({self.identity.name}, HP: {self.health:.1f}/{self.max_health:.1f}, Pos: {self.position})"
