"""Item catalog: canonical definitions for weapons, armor, consumables and materials.

The catalog is data-only. Instances are created through the shop or loot system,
which own the Item objects. Rarity weights are NOT duplicated here — the shop
only stocks Common..Epic items; Legendary items are never purchasable (brief
rule: rare/legendary items must not be buyable from the shop).

Pricing convention:
- `value` is the gold buy price at the Ludus shop.
- Sell price is floor(value / 2) (computed by the shop), so selling never
  profits without an external gold source.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# Item categories (the brief's taxonomy)
CATEGORY_WEAPON = "WEAPON"
CATEGORY_ARMOR = "ARMOR"
CATEGORY_SHIELD = "SHIELD"
CATEGORY_ACCESSORY = "ACCESSORY"
CATEGORY_MAGIC = "MAGIC"
CATEGORY_CONSUMABLE = "CONSUMABLE"
CATEGORY_MATERIAL = "MATERIAL"
CATEGORY_SPELLBOOK = "SPELLBOOK"   # single-use spell transmission (master prompt)

EQUIPPABLE_CATEGORIES = {CATEGORY_WEAPON, CATEGORY_ARMOR, CATEGORY_SHIELD,
                         CATEGORY_ACCESSORY, CATEGORY_MAGIC}
SECOND_DAY = 86400.0


@dataclass(frozen=True)
class CatalogItem:
    """Immutable catalog definition. Instances are built via build_item()."""
    catalog_id: str
    name: str
    category: str
    item_type: str            # maps onto Item.item_type
    rarity: str               # Common | Uncommon | Rare | Epic | Legendary
    level_requirement: int = 1
    damage: float = 0.0
    defense: float = 0.0
    magic_power: float = 0.0
    modifiers: Dict[str, float] = field(default_factory=dict)
    value: int = 0            # gold buy price
    stackable: bool = False
    max_stack: int = 1
    shelf_life_days: Optional[int] = None   # consumables only
    effect: Dict[str, float] = field(default_factory=dict)  # heal/stamina/mana
    shop_available: bool = True
    spell_id: str = ""          # SPELLBOOK items only: spell taught when read
    cursed: bool = False        # cursed spellbooks transmit a tainted heritage
    # Spell book rarity tier (Phase 1): "", "common", "medium", "cursed".
    # ``opcode`` is the ΔCaptN opcode inscribed into the genome on learning
    # (cursed books only). Both default empty for non-spellbook items.
    tier: str = ""
    opcode: str = ""

    def is_purchasable(self) -> bool:
        """Legendary items are never purchasable from the shop."""
        return self.shop_available and self.rarity != "Legendary"


CATALOG: Dict[str, CatalogItem] = {}


def _register(item: CatalogItem) -> CatalogItem:
    if item.catalog_id in CATALOG:
        raise ValueError(f"Duplicate catalog id: {item.catalog_id}")
    CATALOG[item.catalog_id] = item
    return item


# ------------------------------------------------------------------ weapons
_register(CatalogItem("weapon_rusty_sword", "Rusty Sword", CATEGORY_WEAPON, "WEAPON",
                      "Common", 1, damage=4.0, value=25))
_register(CatalogItem("weapon_iron_blade", "Iron Blade", CATEGORY_WEAPON, "WEAPON",
                      "Uncommon", 1, damage=7.0, value=45))
_register(CatalogItem("weapon_storm_fang", "Storm Fang", CATEGORY_WEAPON, "WEAPON",
                      "Rare", 3, damage=12.0, value=80, modifiers={"agility": 0.03}))
_register(CatalogItem("weapon_dragon_slayer", "Dragon Slayer", CATEGORY_WEAPON, "WEAPON",
                      "Epic", 6, damage=18.0, value=150, modifiers={"strength": 0.05}))
_register(CatalogItem("weapon_godcleaver", "Godcleaver", CATEGORY_WEAPON, "WEAPON",
                      "Legendary", 10, damage=30.0, value=300, shop_available=False))

# ------------------------------------------------------------------- armor
_register(CatalogItem("armor_leather_vest", "Leather Vest", CATEGORY_ARMOR, "ARMOR",
                      "Common", 1, defense=3.0, value=25))
_register(CatalogItem("armor_chainmail", "Chainmail", CATEGORY_ARMOR, "ARMOR",
                      "Uncommon", 1, defense=6.0, value=45))
_register(CatalogItem("armor_aegis_plate", "Aegis Plate", CATEGORY_ARMOR, "ARMOR",
                      "Rare", 3, defense=10.0, value=80))
_register(CatalogItem("armor_titan_plate", "Titan Plate", CATEGORY_ARMOR, "ARMOR",
                      "Epic", 6, defense=16.0, value=150, modifiers={"endurance": 0.05}))

# ----------------------------------------------------------------- shields
_register(CatalogItem("shield_wooden", "Wooden Shield", CATEGORY_SHIELD, "SHIELD",
                      "Common", 1, defense=2.0, value=20))
_register(CatalogItem("shield_tower", "Tower Shield", CATEGORY_SHIELD, "SHIELD",
                      "Rare", 3, defense=8.0, value=70))

# --------------------------------------------------------------- accessories
_register(CatalogItem("acc_lucky_charm", "Lucky Charm", CATEGORY_ACCESSORY, "ACCESSORY",
                      "Common", 1, value=30, modifiers={"luck": 0.05}))
_register(CatalogItem("acc_war_amulet", "War Amulet", CATEGORY_ACCESSORY, "ACCESSORY",
                      "Uncommon", 1, value=45, modifiers={"strength": 0.05}))
_register(CatalogItem("acc_ring_focus", "Ring of Focus", CATEGORY_ACCESSORY, "ACCESSORY",
                      "Rare", 3, magic_power=3.0, value=75, modifiers={"focus": 0.08}))

# ------------------------------------------------------------------- magic
_register(CatalogItem("magic_spark_rod", "Spark Rod", CATEGORY_MAGIC, "MAGIC",
                      "Common", 1, magic_power=4.0, value=30))
_register(CatalogItem("magic_storm_orb", "Storm Orb", CATEGORY_MAGIC, "MAGIC",
                      "Rare", 3, magic_power=9.0, value=75))

# -------------------------------------------------------------- consumables
_register(CatalogItem("potion_minor_health", "Minor Health Potion", CATEGORY_CONSUMABLE,
                      "CONSUMABLE", "Common", 1, value=20, stackable=True, max_stack=5,
                      shelf_life_days=30, effect={"heal": 25.0}))
_register(CatalogItem("potion_greater_health", "Greater Health Potion", CATEGORY_CONSUMABLE,
                      "CONSUMABLE", "Uncommon", 2, value=50, stackable=True, max_stack=5,
                      shelf_life_days=30, effect={"heal": 60.0}))
_register(CatalogItem("potion_stamina", "Stamina Draught", CATEGORY_CONSUMABLE,
                      "CONSUMABLE", "Common", 1, value=30, stackable=True, max_stack=5,
                      shelf_life_days=30, effect={"stamina": 40.0}))
_register(CatalogItem("potion_mana", "Mana Philter", CATEGORY_CONSUMABLE,
                      "CONSUMABLE", "Common", 1, value=30, stackable=True, max_stack=5,
                      shelf_life_days=30, effect={"mana": 30.0}))
_register(CatalogItem("potion_elixir", "Elite Elixir", CATEGORY_CONSUMABLE,
                      "CONSUMABLE", "Epic", 4, value=90, stackable=True, max_stack=3,
                      shelf_life_days=60,
                      effect={"heal": 40.0, "stamina": 25.0, "mana": 20.0}))

# ---------------------------------------------------------------- materials
_register(CatalogItem("mat_iron_ingot", "Iron Ingot", CATEGORY_MATERIAL, "MATERIAL",
                      "Common", 1, value=15, shop_available=False))
_register(CatalogItem("mat_mystic_essence", "Mystic Essence", CATEGORY_MATERIAL, "MATERIAL",
                      "Uncommon", 1, value=40, shop_available=False))
_register(CatalogItem("mat_dragon_scale", "Dragon Scale", CATEGORY_MATERIAL, "MATERIAL",
                      "Rare", 1, value=120, shop_available=False))

# ---------------------------------------------------------------- spellbooks
# Single-use books: reading one teaches the spell to the reader AND transmits
# it to their lineage (heritable genome entry, like a genome curse). Common and
# Uncommon books are shop-stocked; Rare/Epic are loot/quest only. Cursed books
# transmit a tainted heritage and are never shop-sold.
#
# Phase 1 rarity tiers: "common" (ordinary expedition / basic raid loot),
# "medium" (difficult expedition / elite raid loot), "cursed" (special
# encounters and the Black Market only — never ordinary loot). Cursed books
# carry a ΔCaptN opcode inscribed into the genome on learning.
_register(CatalogItem("spellbook_fire_bolt", "Spellbook: Fire Bolt", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Common", 1, value=45, spell_id="fire_bolt", tier="common"))
_register(CatalogItem("spellbook_frost_bolt", "Spellbook: Frost Bolt", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Common", 1, value=45, spell_id="frost_bolt", tier="common"))
_register(CatalogItem("spellbook_healing_hands", "Spellbook: Healing Hands", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Common", 1, value=50, spell_id="healing_hands", tier="common"))
_register(CatalogItem("spellbook_ironflesh", "Spellbook: Ironflesh", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Uncommon", 1, value=80, spell_id="ironflesh", tier="medium"))
_register(CatalogItem("spellbook_fear", "Spellbook: Fear", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Uncommon", 2, value=90, spell_id="fear", tier="medium"))
_register(CatalogItem("spellbook_fireball", "Spellbook: Fireball", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Rare", 3, value=220, spell_id="fireball", tier="medium",
                      shop_available=False))
_register(CatalogItem("spellbook_cleanse", "Spellbook: Cleanse Affliction", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Rare", 4, value=260, spell_id="cleanse_affliction", tier="medium",
                      shop_available=False))
_register(CatalogItem("spellbook_vampiric_blood", "Spellbook: Vampiric Blood", CATEGORY_SPELLBOOK,
                      "MATERIAL", "Epic", 5, value=600, spell_id="blood_absorb",
                      cursed=True, tier="cursed", opcode="ΔCaptN_VAMPIRIC_BLOOD",
                      shop_available=False))

# Cursed ΔCaptN spellbooks (Phase 1 + Phase 6). Reserved for special encounters
# and the Black Market; shop_available=False keeps them out of ordinary shop and
# loot tables. Each carries a ΔCaptN opcode and a high gold value.
_register(CatalogItem("spellbook_cursed_iron_skin", "Cursed Spellbook: Iron Skin",
                      CATEGORY_SPELLBOOK, "MATERIAL", "Epic", 5, value=2500,
                      spell_id="ironflesh", cursed=True, tier="cursed",
                      opcode="ΔCaptN_IRON_SKIN", shop_available=False))
_register(CatalogItem("spellbook_cursed_fire_tornado", "Cursed Spellbook: Fire Tornado",
                      CATEGORY_SPELLBOOK, "MATERIAL", "Epic", 6, value=4000,
                      spell_id="fireball", cursed=True, tier="cursed",
                      opcode="ΔCaptN_FIRE_TORNADO", shop_available=False))
_register(CatalogItem("spellbook_cursed_cannibalism", "Cursed Spellbook: Cannibalism",
                      CATEGORY_SPELLBOOK, "MATERIAL", "Epic", 6, value=5500,
                      spell_id="blood_absorb", cursed=True, tier="cursed",
                      opcode="ΔCaptN_CANNIBALISM", shop_available=False))


def get(catalog_id: str) -> CatalogItem:
    """Look up a catalog definition; raises KeyError for unknown ids."""
    if catalog_id not in CATALOG:
        raise KeyError(f"Unknown catalog item: {catalog_id}")
    return CATALOG[catalog_id]


def shop_stock() -> List[CatalogItem]:
    """Everything the Ludus shop may sell (Common..Epic, shop_available only)."""
    return [item for item in CATALOG.values() if item.is_purchasable()]


# ------------------------------------------------------------- spell-book tiers
def spellbooks() -> List[CatalogItem]:
    """Every SPELLBOOK catalog definition."""
    return [item for item in CATALOG.values() if item.category == CATEGORY_SPELLBOOK]


def spellbooks_by_tier(tier: str) -> List[CatalogItem]:
    return [item for item in spellbooks() if item.tier == tier]


def cursed_spellbooks() -> List[CatalogItem]:
    """Cursed-tier books: the Black Market pool (never ordinary loot)."""
    return spellbooks_by_tier("cursed")


# Configurable spell-book loot probabilities (Phase 1). Keys are expedition
# difficulty tiers; values map spell-book tier -> drop chance (0..1). Cursed
# books are deliberately absent so they never appear in ordinary loot tables
# (reserved for the Black Market and special encounters). No tier is guaranteed.
SPELLBOOK_LOOT_TABLE: Dict[str, Dict[str, float]] = {
    "ordinary": {"common": 0.10, "medium": 0.0},
    "difficult": {"common": 0.08, "medium": 0.12},
    "elite": {"common": 0.05, "medium": 0.18},
}


def roll_spellbook_drop(difficulty: str, rng) -> Optional[CatalogItem]:
    """Roll at most one spell-book drop for an expedition difficulty.

    Returns a CatalogItem or None. Probabilities come from SPELLBOOK_LOOT_TABLE
    (configurable); cursed books are never returned here.
    """
    table = SPELLBOOK_LOOT_TABLE.get(difficulty, {})
    total = sum(table.values())
    if total <= 0 or rng.random() >= total:
        return None
    roll = rng.random() * total
    acc = 0.0
    for tier, prob in table.items():
        acc += prob
        if roll <= acc:
            pool = spellbooks_by_tier(tier)
            if pool:
                return rng.choice(pool)
    return None


def build_item(catalog_id: str, item_id: str, owner_id: str,
               now: Optional[float] = None) -> "Item":
    """Instantiate a real EQUIPMENT Item from a catalog definition.

    Consumables get an expiry timestamp (now + shelf_life_days). Equipment and
    materials never expire.
    """
    from EQUIPMENT.inventory.item import Item  # local import: avoid cycle at module load
    definition = get(catalog_id)
    now = time.time() if now is None else now
    expires_at = None
    if definition.shelf_life_days is not None:
        expires_at = now + definition.shelf_life_days * SECOND_DAY
    special_effects: List[str] = []
    if definition.spell_id:
        special_effects.append(f"spell:{definition.spell_id}")
        if definition.cursed:
            special_effects.append("cursed")
        if definition.opcode:
            special_effects.append(f"opcode:{definition.opcode}")
    return Item(
        name=definition.name,
        item_type=definition.item_type,
        rarity=definition.rarity,
        damage=definition.damage,
        defense=definition.defense,
        magic_power=definition.magic_power,
        item_id=item_id,
        current_owner_id=owner_id,
        created_at=now,
        category=definition.category,
        stackable=definition.stackable,
        stack_size=1,
        level_requirement=definition.level_requirement,
        modifiers=dict(definition.modifiers),
        value=definition.value,
        effect=dict(definition.effect),
        expires_at=expires_at,
        special_effects=special_effects,
    )