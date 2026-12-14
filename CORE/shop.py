"""Ludus shop: catalog stock, purchase with gold, sell-back of eligible items.

Design rules (economy brief):
- The shop only stocks catalog entries that are purchasable (Common..Epic;
  Legendary items are never buyable — see catalog.CatalogItem.is_purchasable).
- Buying withdraws gold atomically from the treasury (InsufficientGoldError on
  failure) and registers a real Item owned by the warrior.
- Selling refunds floor(value / 2) and transfers the item back to the WORLD,
  so selling never profits without an external gold source.
- Gold is an integer and can never go negative; every transaction is recorded
  in the treasury ledger with a running balance.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List

from CORE.economy import EconomyError, LudusTreasury
from EQUIPMENT.inventory.manager import InventoryManager
from EQUIPMENT.items import catalog as _catalog

SELL_RATE = 0.5


class ShopError(EconomyError):
    """Shop-level validation failure (not owned, not sellable, bad quantity...)."""


def sell_price(item_value: int) -> int:
    """Sell price is floor(value / 2): selling never profits on its own."""
    return int(item_value * SELL_RATE)


class LudusShop:
    """Buy/sell facade over the catalog, the treasury and the inventory.

    Optional `spawn` (CORE.shop_spawn.ShopSpawnManager) adds randomized merchant
    spawn and a rotating spawned stock subset; the full catalog stock() stays
    backward compatible for existing saves and tests.
    """

    def __init__(self, treasury: LudusTreasury, inventory: InventoryManager, spawn=None):
        self.treasury = treasury
        self.inventory = inventory
        self.spawn = spawn

    # ------------------------------------------------------------------ reads
    def _stock_dicts(self, definitions: List[_catalog.CatalogItem]) -> List[Dict[str, Any]]:
        return [{
            "catalog_id": definition.catalog_id,
            "name": definition.name,
            "category": definition.category,
            "item_type": definition.item_type,
            "rarity": definition.rarity,
            "level_requirement": definition.level_requirement,
            "value": definition.value,
            "sell_price": sell_price(definition.value),
            "stackable": definition.stackable,
            "damage": definition.damage,
            "defense": definition.defense,
            "magic_power": definition.magic_power,
            "modifiers": dict(definition.modifiers),
            "effect": dict(definition.effect),
        } for definition in definitions]

    def stock(self) -> List[Dict[str, Any]]:
        """Everything the shop sells, as plain dicts for the API/UI."""
        return self._stock_dicts(_catalog.shop_stock())

    # ------------------------------------------------- randomized shop spawn
    def spawned_stock(self) -> List[Dict[str, Any]]:
        """The randomly spawned stock subset (falls back to full stock when no
        spawn has been rolled yet)."""
        if self.spawn is None or not self.spawn.stock_ids:
            return self.stock()
        definitions = [_catalog.get(cid) for cid in self.spawn.stock_ids
                       if cid in _catalog.CATALOG]
        return self._stock_dicts(definitions) or self.stock()

    def restock(self) -> Dict[str, Any]:
        """Reroll the random shop stock (seeded RNG, reproducible)."""
        if self.spawn is None:
            return {"restocked": False, "reason": "no spawn manager bound"}
        picked = self.spawn.restock()
        return {"restocked": True, "count": len(picked), "stock": picked,
                "restock_count": self.spawn.restock_count}

    def spawn_info(self) -> Dict[str, Any]:
        """Merchant spawn location (random designated arena market zone)."""
        if self.spawn is None:
            return {"spawned": False}
        return {"spawned": True, "zone": self.spawn.merchant_zone,
                "position": self.spawn.merchant_position,
                "stock": list(self.spawn.stock_ids),
                "restock_count": self.spawn.restock_count}

    # ------------------------------------------------------------------- buy
    def buy(self, warrior, catalog_id: str, quantity: int = 1) -> Dict[str, Any]:
        """Buy `quantity` units of a catalog item for the warrior.

        Validates the definition and the gold BEFORE mutating anything; the
        treasury withdraw and the item registration are atomic enough that a
        failed purchase never leaves a half-state (gold is withdrawn once, up
        front, then items are created).
        """
        definition = _catalog.get(catalog_id)  # KeyError -> caller maps to 404
        if not definition.is_purchasable():
            raise ShopError(f"{definition.name} is not available in the shop")
        quantity = int(quantity)
        if quantity < 1:
            raise ShopError("Quantity must be >= 1")
        total_cost = definition.value * quantity
        self.treasury.withdraw(total_cost, source="shop_buy",
                               note=f"Buy {quantity}x {definition.name}",
                               warrior_id=warrior.id)
        purchased: List[Dict[str, Any]] = []
        for _ in range(quantity):
            item = _catalog.build_item(catalog_id, str(uuid.uuid4()), warrior.id)
            self.inventory.register_item(item)
            warrior.inventory_items[item.item_id] = item.to_dict()
            warrior.inventory[item.name] = warrior.inventory.get(item.name, 0) + 1
            purchased.append(item.to_dict())
        return {"status": "purchased", "catalog_id": catalog_id,
                "name": definition.name, "quantity": quantity, "cost": total_cost,
                "gold": self.treasury.gold, "items": purchased}

    # ------------------------------------------------------------------ sell
    def sellable_item_ids(self, warrior) -> List[str]:
        """Owned items eligible for selling: not equipped and with gold value."""
        equipped = set(warrior.equipment.values())
        return [item_id for item_id, data in warrior.inventory_items.items()
                if item_id not in equipped and int(data.get("value", 0) or 0) > 0]

    def sell(self, warrior, item_id: str) -> Dict[str, Any]:
        """Sell one owned item back to the shop for floor(value / 2) gold."""
        data = warrior.inventory_items.get(item_id)
        if data is None:
            raise ShopError("Warrior does not own that item")
        if item_id in warrior.equipment.values():
            raise ShopError("Unequip the item before selling it")
        value = int(data.get("value", 0) or 0)
        if value <= 0:
            raise ShopError(f"{data.get('name', 'Item')} has no gold value and cannot be sold")
        refund = sell_price(value)
        # Remove from the warrior first, then refund atomically.
        warrior.inventory_items.pop(item_id, None)
        name = str(data.get("name") or "Item")
        if name in warrior.inventory:
            warrior.inventory[name] = max(0, warrior.inventory[name] - 1)
            if warrior.inventory[name] == 0:
                warrior.inventory.pop(name, None)
        for slot, equipped_id in list(warrior.equipment.items()):
            if equipped_id == item_id:
                warrior.equipment.pop(slot, None)
        self.inventory.transfer_ownership(item_id, "WORLD")
        self.treasury.deposit(refund, source="shop_sell", note=f"Sell {name}",
                              warrior_id=warrior.id, item_id=item_id)
        return {"status": "sold", "item_id": item_id, "name": name,
                "refund": refund, "gold": self.treasury.gold}