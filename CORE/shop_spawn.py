"""Shop spawn randomness (user request, 2026-12-13, French).

"ajoute aussi du randomness pour la shop pouvoir choisire son spawn dans les
zones prevues de l'arene" — the shop/merchant picks its spawn randomly among
the ARENA's designated market zones, and its stock is a randomized rotating
selection ("spawn") from the larger catalog, drawn with a seeded RNG so results
are reproducible and persisted.

Design:
- DESIGNATED_MARKET_ZONES: named rectangular zones (fractions of the arena)
  where a merchant may spawn. Spawn = random zone + random walkable tile.
- StockSpawner: random subset (5-9 items) of shop-eligible catalog items,
  rarity-weighted; restock() rerolls; deterministic given the seed.
- LudusShop keeps its full catalog via stock() (backward compatible); the
  spawned subset is exposed through spawned_stock()/restock() and persisted
  in world.json (legacy saves start with a fresh spawn).
"""
from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from EQUIPMENT.items.catalog import CATALOG, CatalogItem, get, shop_stock

# Named market zones as (x0, y0, x1, y1) fractions of the arena map.
DESIGNATED_MARKET_ZONES: Dict[str, Tuple[float, float, float, float]] = {
    "north_market": (0.00, 0.00, 1.00, 0.25),
    "south_market": (0.00, 0.75, 1.00, 1.00),
    "east_market": (0.75, 0.00, 1.00, 1.00),
    "west_market": (0.00, 0.00, 0.25, 1.00),
    "central_bazaar": (0.35, 0.35, 0.65, 0.65),
}

# Rarity weights for the random stock draw (shop-eligible items only).
RARESTOCK_WEIGHTS = {"Common": 45, "Uncommon": 28, "Rare": 17, "Epic": 8}

STOCK_MIN, STOCK_MAX = 5, 9


def zone_tile_range(zone_name: str, arena_width: int, arena_height: int) -> Tuple[int, int, int, int]:
    """Pixel tile bounds (inclusive) of a designated market zone inside an arena."""
    x0f, y0f, x1f, y1f = DESIGNATED_MARKET_ZONES[zone_name]
    return (int(x0f * arena_width), int(y0f * arena_height),
            max(int(x0f * arena_width), int(x1f * arena_width) - 1),
            max(int(y0f * arena_height), int(y1f * arena_height) - 1))


class ShopSpawnManager:
    """Randomized merchant spawn + rotating stock, deterministic per seed."""

    def __init__(self, seed: int = 1234):
        self.seed = seed
        self.rng = random.Random(seed)
        self.stock_ids: List[str] = []
        self.restock_count = 0
        self.last_restock: Optional[float] = None
        self.merchant_zone: Optional[str] = None
        self.merchant_position: Optional[List[int]] = None  # [x, y] in arena tiles
        self.spawn_history: List[Dict[str, Any]] = []

    # ----------------------------------------------------------------- stock
    def eligible_items(self) -> List[CatalogItem]:
        return [item for item in shop_stock()
                if item.rarity in RARESTOCK_WEIGHTS]

    def restock(self, rng: Optional[random.Random] = None) -> List[str]:
        """Randomly draw a new rotating stock subset (rarity-weighted)."""
        rng = rng or self.rng
        pool = self.eligible_items()
        if not pool:
            self.stock_ids = []
            return []
        weights = [RARESTOCK_WEIGHTS.get(item.rarity, 10) for item in pool]
        count = rng.randint(STOCK_MIN, min(STOCK_MAX, len(pool)))
        picked: List[str] = []
        candidates = list(pool)
        candidate_weights = list(weights)
        for _ in range(count):
            if not candidates:
                break
            choice = rng.choices(candidates, weights=candidate_weights, k=1)[0]
            picked.append(choice.catalog_id)
            idx = candidates.index(choice)
            candidates.pop(idx)
            candidate_weights.pop(idx)
        self.stock_ids = picked
        self.restock_count += 1
        self.last_restock = time.time()
        self.spawn_history.append({"event": "restock", "stock": picked,
                                   "count": len(picked), "timestamp": self.last_restock})
        del self.spawn_history[:-30]
        return picked

    def spawned_stock(self) -> List[CatalogItem]:
        """Current spawned stock definitions (falls back to full catalog when
        no spawn has happened yet — keeps legacy behavior sane)."""
        if not self.stock_ids:
            return shop_stock()
        items = [get(item_id) for item_id in self.stock_ids if item_id in CATALOG]
        return items

    # --------------------------------------------------------------- spawn
    def spawn_merchant(self, arena, rng: Optional[random.Random] = None) -> Dict[str, Any]:
        """Choose a random designated market zone and a random walkable tile
        inside it for the merchant spawn."""
        rng = rng or self.rng
        zone_name = rng.choice(list(DESIGNATED_MARKET_ZONES.keys()))
        x0, y0, x1, y1 = zone_tile_range(zone_name, arena.width, arena.height)
        # Random walkable tile within the zone bounds (retry bounded).
        position = None
        for _ in range(60):
            x = rng.randint(x0, x1)
            y = rng.randint(y0, y1)
            if arena.is_walkable(x, y):
                position = [x, y]
                break
        if position is None:
            # Fallback: nearest walkable scan inside the zone.
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    if arena.is_walkable(x, y):
                        position = [x, y]
                        break
                if position:
                    break
        self.merchant_zone = zone_name
        self.merchant_position = position
        self.spawn_history.append({"event": "merchant_spawn", "zone": zone_name,
                                   "position": position, "timestamp": time.time()})
        del self.spawn_history[:-30]
        return {"zone": zone_name, "position": position,
                "stock": list(self.stock_ids)}

    def distance_to(self, x: int, y: int) -> Optional[float]:
        if not self.merchant_position:
            return None
        mx, my = self.merchant_position
        return ((x - mx) ** 2 + (y - my) ** 2) ** 0.5

    # -------------------------------------------------------- serialization
    def to_dict(self) -> Dict[str, Any]:
        return {
            "seed": self.seed,
            "stock_ids": self.stock_ids,
            "restock_count": self.restock_count,
            "last_restock": self.last_restock,
            "merchant_zone": self.merchant_zone,
            "merchant_position": self.merchant_position,
            "spawn_history": self.spawn_history,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "ShopSpawnManager":
        manager = cls(seed=int((data or {}).get("seed", 1234)))
        if not data:
            return manager
        manager.stock_ids = list(data.get("stock_ids") or [])
        manager.restock_count = int(data.get("restock_count", 0))
        manager.last_restock = data.get("last_restock")
        manager.merchant_zone = data.get("merchant_zone")
        manager.merchant_position = data.get("merchant_position")
        manager.spawn_history = list(data.get("spawn_history") or [])
        manager.rng = random.Random(manager.seed + manager.restock_count)
        return manager