"""Shared Ludus Vault: storage independent of individual Warrior inventories.

The vault is a registry of item records owned by the special owner ``VAULT``.
It is deliberately decoupled from Warrior inventories so that transfers are
explicit and atomic: an item is either in a Warrior, in the vault, or in the
world — never duplicated and never silently handed to an ally.

Operations reject duplicate item ids, missing items (no negative quantities),
and unsupported filters. Sorting/searching is read-only.
"""
from __future__ import annotations
from typing import Any, Dict, List, Optional

VAULT_OWNER = "VAULT"

RARITY_ORDER = {"Common": 0, "Uncommon": 1, "Rare": 2, "Epic": 3, "Legendary": 4}


class VaultError(ValueError):
    """Raised for any invalid vault operation (missing item, duplicate, bad filter)."""


class SharedVault:
    """Atomic shared storage for item records, keyed by item_id."""

    def __init__(self) -> None:
        self.items: Dict[str, dict] = {}

    # ------------------------------------------------------------------ core
    def _require(self, item_id: str) -> dict:
        if item_id not in self.items:
            raise VaultError(f"Item '{item_id}' is not stored in the vault")
        return self.items[item_id]

    def store(self, item: dict) -> dict:
        """Add an item record to the vault. Rejects a duplicate item_id."""
        if not isinstance(item, dict):
            raise VaultError("Vault item must be a dictionary record")
        item_id = item.get("item_id")
        if not item_id:
            raise VaultError("Vault item record must contain an 'item_id'")
        if item_id in self.items:
            raise VaultError(f"Item '{item_id}' already exists in the vault")
        record = dict(item)
        record["current_owner_id"] = VAULT_OWNER
        self.items[item_id] = record
        return record

    def withdraw(self, item_id: str) -> dict:
        """Remove and return an item record. Raises VaultError if absent."""
        record = self._require(item_id)
        return self.items.pop(item_id)

    def contains(self, item_id: str) -> bool:
        return item_id in self.items

    def count(self) -> int:
        return len(self.items)

    # ------------------------------------------------------- query / listing
    def list_items(self, search: Optional[str] = None, item_type: Optional[str] = None,
                   rarity: Optional[str] = None, sort_by: str = "name",
                   descending: bool = False) -> List[dict]:
        """Return filtered, sorted vault records. Read-only; never mutates."""
        results = list(self.items.values())
        if search:
            needle = str(search).lower()
            results = [r for r in results
                       if needle in str(r.get("name", "")).lower()
                       or needle in str(r.get("item_id", "")).lower()
                       or needle in str(r.get("item_type", "")).lower()]
        if item_type:
            wanted = str(item_type).upper()
            results = [r for r in results if str(r.get("item_type", "")).upper() == wanted]
        if rarity:
            wanted = str(rarity).lower()
            results = [r for r in results if str(r.get("rarity", "")).lower() == wanted]

        sorters = {
            "name": lambda r: str(r.get("name", "")),
            "type": lambda r: str(r.get("item_type", "")),
            "rarity": lambda r: RARITY_ORDER.get(str(r.get("rarity", "Common")), 0),
            "damage": lambda r: float(r.get("damage", 0) or 0),
            "defense": lambda r: float(r.get("defense", 0) or 0),
            "magic_power": lambda r: float(r.get("magic_power", 0) or 0),
        }
        key = sorters.get(sort_by, sorters["name"])
        results.sort(key=key, reverse=descending)
        return results

    def summary(self) -> Dict[str, Any]:
        """Aggregate counts by type and rarity for the UI."""
        by_type: Dict[str, int] = {}
        by_rarity: Dict[str, int] = {}
        for record in self.items.values():
            by_type[str(record.get("item_type", "UNKNOWN"))] = by_type.get(str(record.get("item_type", "UNKNOWN")), 0) + 1
            by_rarity[str(record.get("rarity", "Common"))] = by_rarity.get(str(record.get("rarity", "Common")), 0) + 1
        return {"total": self.count(), "by_type": by_type, "by_rarity": by_rarity}

    # ---------------------------------------------------------- persistence
    def to_dict(self) -> dict:
        return {"format": "warrior_road_life/vault", "version": 1, "items": self.items}

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "SharedVault":
        vault = cls()
        if not data:
            return vault
        items = data.get("items", {})
        if not isinstance(items, dict):
            raise VaultError("Vault payload 'items' must be an object")
        for item_id, record in items.items():
            if not isinstance(record, dict):
                raise VaultError(f"Vault item '{item_id}' must be an object")
            record.setdefault("item_id", item_id)
            record["current_owner_id"] = VAULT_OWNER
            vault.items[item_id] = record
        return vault