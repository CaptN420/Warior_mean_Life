"""Loot generation and ownership transfer for battles and expeditions."""
from __future__ import annotations
import random
from EQUIPMENT.inventory.item import Item
from EQUIPMENT.inventory.manager import InventoryManager

RARITIES = {"Common": 65, "Uncommon": 22, "Rare": 9, "Epic": 3, "Legendary": 1}

class LootSystem:
    def __init__(self, inventory_manager: InventoryManager | None = None, config: dict | None = None, seed: int | None = None):
        self.inventory = inventory_manager or InventoryManager()
        self.config = config or {"loot_on": True, "death_drop_pct": .5, "durability_on": True}
        self.rng = random.Random(seed)

    def generate_item(self, item_type: str | None = None) -> Item:
        rarity = self.rng.choices(list(RARITIES), weights=list(RARITIES.values()), k=1)[0]
        item_type = (item_type or self.rng.choice(["WEAPON", "ARMOR", "SHIELD", "ACCESSORY", "MAGIC"])).upper()
        multiplier = {"Common": 1, "Uncommon": 1.25, "Rare": 1.6, "Epic": 2.2, "Legendary": 3.2}[rarity]
        base = self.rng.uniform(2, 6) * multiplier
        return Item(name=f"{rarity} {item_type.title()}", item_type=item_type, rarity=rarity,
                    damage=base if item_type == "WEAPON" else 0,
                    defense=base if item_type in {"ARMOR", "SHIELD"} else 0,
                    magic_power=base if item_type == "MAGIC" else 0)

    def award(self, warrior, item: Item | None = None) -> Item | None:
        if not self.config.get("loot_on", True): return None
        item = item or self.generate_item()
        self.inventory.register_item(item)
        self.inventory.transfer_ownership(item.item_id, warrior.id)
        warrior.inventory[item.name] = warrior.inventory.get(item.name, 0) + 1
        warrior.inventory_items[item.item_id] = item.to_dict()
        return item

    def handle_death(self, warrior):
        if not self.config.get("loot_on", True): return []
        chance = float(self.config.get("death_drop_pct", .5))
        dropped = []
        for item_id in list(warrior.inventory_items):
            if self.rng.random() < chance:
                item_data = warrior.inventory_items.pop(item_id, None)
                if item_data:
                    item_name = item_data.get("name")
                    if item_name in warrior.inventory:
                        warrior.inventory[item_name] = max(0, warrior.inventory[item_name] - 1)
                        if warrior.inventory[item_name] == 0: warrior.inventory.pop(item_name, None)
                self.inventory.transfer_ownership(item_id, "WORLD")
                for slot, equipped_id in list(warrior.equipment.items()):
                    if equipped_id == item_id: warrior.equipment.pop(slot, None)
                dropped.append(item_id)
        return dropped
