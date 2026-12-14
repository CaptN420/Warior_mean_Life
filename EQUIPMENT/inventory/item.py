"""
Item: The base class for all objects in the world.
Items exist independently of Warriors.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict
import uuid
import time

EQUIPPABLE_ITEM_TYPES = {"WEAPON", "ARMOR", "SHIELD", "ACCESSORY", "MAGIC"}


@dataclass
class Item:
    name: str
    item_type: str
    rarity: str = "Common"
    durability: float = 100.0
    max_durability: float = 100.0
    
    # Attributes
    damage: float = 0.0
    defense: float = 0.0
    magic_power: float = 0.0
    special_effects: List[str] = field(default_factory=list)
    
    # Ownership
    item_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    current_owner_id: Optional[str] = None
    owner_history: List[Dict[str, str]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    
    # --- Additive economy fields (defaults keep every existing item/save valid) ---
    category: str = ""              # WEAPON|ARMOR|SHIELD|ACCESSORY|MAGIC|CONSUMABLE|MATERIAL
    stackable: bool = False
    stack_size: int = 1
    level_requirement: int = 1      # warrior level needed to equip/use
    modifiers: Dict[str, float] = field(default_factory=dict)  # stat modifiers (e.g. strength)
    value: int = 0                  # gold value (shop buy price)
    effect: Dict[str, float] = field(default_factory=dict)     # consumable effect (heal/stamina/mana)
    expires_at: Optional[float] = None  # consumable expiry timestamp (None = never)
    
    def to_dict(self) -> dict:
        return {
            "item_id": self.item_id,
            "name": self.name,
            "item_type": self.item_type,
            "rarity": self.rarity,
            "durability": self.durability,
            "max_durability": self.max_durability,
            "damage": self.damage,
            "defense": self.defense,
            "magic_power": self.magic_power,
            "special_effects": self.special_effects,
            "current_owner_id": self.current_owner_id,
            "owner_history": self.owner_history,
            "created_at": self.created_at,
            "category": self.category or (self.item_type if self.item_type in EQUIPPABLE_ITEM_TYPES | {"CONSUMABLE", "MATERIAL"} else "MATERIAL"),
            "stackable": self.stackable,
            "stack_size": self.stack_size,
            "level_requirement": self.level_requirement,
            "modifiers": self.modifiers,
            "value": self.value,
            "effect": self.effect,
            "expires_at": self.expires_at,
        }
    
    @classmethod
    def from_dict(cls, data: dict) -> 'Item':
        item_type = data.get("item_type", "MATERIAL")
        category = data.get("category") or (item_type if item_type in EQUIPPABLE_ITEM_TYPES | {"CONSUMABLE", "MATERIAL"} else "MATERIAL")
        item = cls(
            name=data.get("name", "Unknown Item"),
            item_type=item_type,
            rarity=data.get("rarity", "Common"),
            durability=data.get("durability", 100.0),
            max_durability=data.get("max_durability", data.get("durability", 100.0)),
            damage=data.get("damage", 0.0),
            defense=data.get("defense", 0.0),
            magic_power=data.get("magic_power", 0.0),
            special_effects=data.get("special_effects", []) or [],
            item_id=data.get("item_id", "") or str(uuid.uuid4()),
            current_owner_id=data.get("current_owner_id"),
            owner_history=data.get("owner_history", []) or [],
            created_at=data.get("created_at", 0.0) or time.time(),
            category=category,
            stackable=data.get("stackable", False),
            stack_size=data.get("stack_size", 1),
            level_requirement=data.get("level_requirement", 1),
            modifiers=data.get("modifiers", {}) or {},
            value=data.get("value", 0),
            effect=data.get("effect", {}) or {},
            expires_at=data.get("expires_at"),
        )
        return item
    
    def is_expired(self, now: Optional[float] = None) -> bool:
        """Consumables expire; equipment and materials never do."""
        if self.expires_at is None:
            return False
        now = time.time() if now is None else now
        return now >= self.expires_at
    
    def is_stackable(self) -> bool:
        return bool(self.stackable) and self.category == "CONSUMABLE"
