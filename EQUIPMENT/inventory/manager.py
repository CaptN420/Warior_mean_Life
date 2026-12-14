"""
InventoryManager: Handles dynamic ownership, slot management, and item persistence.
"""
import uuid, time
from typing import List, Dict, Optional, Any
from dataclasses import dataclass, field
from .item import Item

@dataclass
class EquipmentSlot:
    name: str
    allowed_types: List[str]
    current_item_id: Optional[str] = None

class InventoryManager:
    def __init__(self):
        self.world_items: Dict[str, Item] = {}
        self.slot_definitions = {
            "MAIN_HAND": ["WEAPON"], "OFF_HAND": ["WEAPON", "SHIELD"],
            "HEAD": ["ARMOR"], "BODY": ["ARMOR"], "LEGS": ["ARMOR"],
            "ACCESSORY": ["ACCESSORY"], "MAGIC": ["MAGIC"],
        }
        # Equipment is tracked per Warrior; no global slot collision.
        self.equipped: Dict[str, Dict[str, str]] = {}

    def register_item(self, item: Item) -> str:
        self.world_items[item.item_id] = item
        return item.item_id

    def get_warrior_inventory(self, warrior_id: str) -> List[Item]:
        return [item for item in self.world_items.values() if item.current_owner_id == warrior_id]

    def equip_item(self, warrior_id: str, item_id: str, slot_name: str) -> bool:
        item = self.world_items.get(item_id)
        allowed = self.slot_definitions.get(slot_name)
        if not item or not allowed or item.current_owner_id != warrior_id or item.item_type not in allowed:
            return False
        warrior_slots = self.equipped.setdefault(warrior_id, {})
        if item_id in warrior_slots.values() and warrior_slots.get(slot_name) != item_id:
            return False
        warrior_slots[slot_name] = item_id
        return True

    def unequip_item(self, warrior_id: str, slot_name: str) -> bool:
        slots = self.equipped.get(warrior_id, {})
        return slots.pop(slot_name, None) is not None

    def transfer_ownership(self, item_id: str, new_owner_id: str) -> bool:
        item = self.world_items.get(item_id)
        if not item: return False
        old_owner = item.current_owner_id
        # Remove from previous equipment slot before transfer.
        for slots in self.equipped.values():
            for slot, equipped_id in list(slots.items()):
                if equipped_id == item_id: slots.pop(slot, None)
        item.current_owner_id = new_owner_id
        item.owner_history.append({"from": old_owner or "WORLD", "to": new_owner_id, "timestamp": str(time.time())})
        return True

    def destroy_item(self, item_id: str):
        self.transfer_ownership(item_id, "")
        self.world_items.pop(item_id, None)

    def get_equipped_items(self, warrior_id: str) -> Dict[str, Item]:
        return {slot: self.world_items[item_id] for slot, item_id in self.equipped.get(warrior_id, {}).items()
                if item_id in self.world_items}

    def get_inventory_stats(self, warrior_id: str) -> Dict[str, Any]:
        items = self.get_warrior_inventory(warrior_id)
        return {"count": len(items), "types": [i.item_type for i in items],
                "total_damage": sum(i.damage for i in items),
                "total_defense": sum(i.defense for i in items),
                "equipped": len(self.equipped.get(warrior_id, {}))}
