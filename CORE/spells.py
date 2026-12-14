"""Spell system: Skyrim-style schools/subgenres, spellbooks, lineage curses.

French spec (user request, 2026-12-13):
- Spell commands in sub-genres like Skyrim (schools -> subgenres).
- Spellbooks usable ONCE; the learned spell is transmitted to the lineage
  like genome curses (heritable_spells on the Genome, inherited by descendants
  through genome lineage and preserved across evolve()/mutate()).
- Casting is limited by the character's BASE state: max HP / stamina / mana
  cap the spell tier, and current pools gate each cast.

Integration points:
- Warrior.known_spells (own learning) + genome.heritable_spells (lineage).
- CombatEngine.execute_spell applies effects; the legacy generic MAGIC path
  stays untouched for regressions.
- ΔCaptN: CAST_SPELL / CHECK_SPELLS / LEARN_SPELLBOOK / CHECK_SPELL_KNOWLEDGE.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------- schools
# Skyrim-style schools with sub-genres (master prompt: subgenre commands).
SPELL_SCHOOLS: Dict[str, List[str]] = {
    "destruction": ["fire", "frost", "shock", "lightning"],
    "conjuration": ["summon", "banish", "bound_weapons"],
    "restoration": ["healing", "ward", "cleanse"],
    "illusion": ["fear", "demoralize", "calm"],
    "alteration": ["flesh", "stone", "absorb"],
    "necromancy": ["cursed"],
}

TIER_NAMES = {1: "Apprentice", 2: "Novice", 3: "Adept", 4: "Expert", 5: "Master"}


@dataclass(frozen=True)
class Spell:
    spell_id: str
    name: str
    school: str
    subgenre: str
    tier: int                      # 1..5 (Apprentice..Master)
    mana_cost: int = 10
    stamina_cost: int = 0
    health_cost: int = 0           # blood-price spells (e.g. absorb)
    level_requirement: int = 1
    effects: Dict[str, float] = field(default_factory=dict)
    description: str = ""
    # Cursed-spell metadata (master prompt section 3). Cursed spells carry a
    # ΔCaptN opcode injected into the genome on reading and are heritable.
    cursed: bool = False
    opcode: str = ""               # e.g. "ΔCaptN_FLAY_SKIN"
    duration: int = 0              # ticks; 0 = instant

    @property
    def tier_name(self) -> str:
        return TIER_NAMES.get(self.tier, f"Tier{self.tier}")


# ---------------------------------------------------------------- registry
# Effects keys: damage, heal, defense_buff (self, turns), damage_debuff (enemy),
# stamina_drain (enemy), ignore_armor, infection_relief, self_target.
SPELLS: Dict[str, Spell] = {}


def _register(spell: Spell) -> Spell:
    SPELLS[spell.spell_id] = spell
    return spell


# -- destruction
_register(Spell("fire_bolt", "Fire Bolt", "destruction", "fire", 1,
                mana_cost=10, effects={"damage": 10.0},
                description="A bolt of fire that sears armor."))
_register(Spell("frost_bolt", "Frost Bolt", "destruction", "frost", 1,
                mana_cost=12, effects={"damage": 9.0, "stamina_drain": 4.0},
                description="Chilling bolt that saps stamina."))
_register(Spell("shock_bolt", "Shock Bolt", "destruction", "shock", 1,
                mana_cost=12, effects={"damage": 11.0, "ignore_armor": 1.0},
                description="Arcane current that ignores armor."))
_register(Spell("fireball", "Fireball", "destruction", "fire", 3,
                mana_cost=25, level_requirement=3, effects={"damage": 22.0},
                description="Explosive fireball."))
_register(Spell("ice_storm", "Ice Storm", "destruction", "frost", 4,
                mana_cost=35, stamina_cost=5, level_requirement=5,
                effects={"damage": 28.0, "stamina_drain": 8.0},
                description="Hailstorm of freezing shards."))

# -- restoration
_register(Spell("healing_hands", "Healing Hands", "restoration", "healing", 1,
                mana_cost=12, effects={"heal": 15.0, "self_target": 1.0},
                description="Mends wounds on self or ally."))
_register(Spell("fast_healing", "Fast Healing", "restoration", "healing", 2,
                mana_cost=20, level_requirement=2, effects={"heal": 30.0, "self_target": 1.0},
                description="Rapid tissue regeneration."))
_register(Spell("ward", "Ward", "restoration", "ward", 2,
                mana_cost=18, level_requirement=2, effects={"defense_buff": 6.0},
                description="Temporary protective ward."))
_register(Spell("cleanse_affliction", "Cleanse Affliction", "restoration", "cleanse", 3,
                mana_cost=30, level_requirement=4, effects={"infection_relief": 0.30},
                description="Purges biological infection severity."))

# -- alteration
_register(Spell("ironflesh", "Ironflesh", "alteration", "flesh", 1,
                mana_cost=10, stamina_cost=5, effects={"defense_buff": 5.0},
                description="Hardens skin like iron."))
_register(Spell("stoneflesh", "Stoneflesh", "alteration", "stone", 3,
                mana_cost=25, stamina_cost=10, level_requirement=3,
                effects={"defense_buff": 12.0},
                description="Skin turns to stone."))
_register(Spell("blood_absorb", "Blood Absorb", "alteration", "absorb", 4,
                mana_cost=20, health_cost=10, level_requirement=5,
                effects={"damage": 15.0, "heal": 10.0},
                description="Drains life force; costs blood to cast."))

# -- illusion
_register(Spell("fear", "Fear", "illusion", "fear", 1,
                mana_cost=12, effects={"damage_debuff": 0.30},
                description="Terrifies the target: -30% damage."))
_register(Spell("demoralize", "Demoralize", "illusion", "demoralize", 2,
                mana_cost=18, level_requirement=2, effects={"stamina_drain": 15.0},
                description="Crushes the target's will and stamina."))
_register(Spell("calm", "Calm", "illusion", "calm", 1,
                mana_cost=10, effects={"damage_debuff": 0.20},
                description="Soothes aggression in the target."))

# -- conjuration
_register(Spell("bound_sword", "Bound Sword", "conjuration", "bound_weapons", 2,
                mana_cost=20, stamina_cost=10, level_requirement=2,
                effects={"damage_buff": 6.0},
                description="Conjures a bound blade: +6 melee damage."))
_register(Spell("summon_flame", "Summon Flame", "conjuration", "summon", 3,
                mana_cost=28, level_requirement=4, effects={"damage": 18.0},
                description="Calls a flame atronach to attack."))
_register(Spell("banish", "Banish", "conjuration", "banish", 4,
                mana_cost=35, level_requirement=6, effects={"damage_debuff": 0.50, "stamina_drain": 20.0},
                description="Banishes the target back to its origin plane."))

# -- necromancy / CURSED SPELL REGISTRY (master prompt section 3)
# Six cursed spells carrying ΔCaptN opcodes. Learned from cursed Spell Books
# (Black Shop stock) via opcode injection; heritable genome entries inherited
# across crossover modes. Complex combat mechanics (reflect, drain, puppet,
# AoE, devour, clone) are applied by CombatEngine.execute_spell and the
# cursed-effect tick processor in CORE/cursed_effects.py.
_register(Spell("flay_skin", "Flay Skin", "necromancy", "cursed", 5,
                mana_cost=20, level_requirement=4, cursed=True, opcode="ΔCaptN_FLAY_SKIN",
                duration=5, effects={"reflect_melee": 0.5, "health_cost_pct": 0.25},
                description="Reflect 50% of incoming melee damage to the attacker. Costs 25% of current HP."))
_register(Spell("parasite_link", "Parasite Link", "necromancy", "cursed", 5,
                mana_cost=15, level_requirement=4, cursed=True, opcode="ΔCaptN_PARASITE_LINK",
                duration=5, effects={"drain_mana": 10.0, "drain_stamina": 10.0, "corrupt_messages": 1.0},
                description="Steal 10 Mana and 10 Stamina per tick from a linked target at contact range."))
_register(Spell("puppet_corpse", "Puppet Corpse", "necromancy", "cursed", 5,
                mana_cost=25, level_requirement=5, cursed=True, opcode="ΔCaptN_PUPPET_CORPSE",
                duration=8, effects={"reanimate": 1.0},
                description="Temporarily reanimate a corpse; the puppet attacks the nearest target for 8 ticks."))
_register(Spell("bone_shrapnel", "Bone Shrapnel", "necromancy", "cursed", 5,
                mana_cost=20, level_requirement=4, cursed=True, opcode="ΔCaptN_BONE_SHRAPNEL",
                duration=6, effects={"aoe_damage": 14.0, "ignore_armor": 1.0, "self_damage_per_move": 2.0},
                description="Armor-piercing AoE damage; the caster takes 2 damage per movement for 6 ticks."))
_register(Spell("cannibalism", "Cannibalism", "necromancy", "cursed", 5,
                mana_cost=10, level_requirement=4, cursed=True, opcode="ΔCaptN_CANNIBALISM",
                duration=0, effects={"devour_heal_pct": 0.40, "forced_move_threshold": 0.30},
                description="Devour a corpse to restore 40% max HP. Below 30% HP, forced toward the nearest corpse."))
_register(Spell("blood_mirror", "Blood Mirror", "necromancy", "cursed", 5,
                mana_cost=25, level_requirement=5, cursed=True, opcode="ΔCaptN_BLOOD_MIRROR",
                duration=6, effects={"clone": 1.0, "shared_hp": 1.0},
                description="Create a temporary clone sharing the caster's HP pool for 6 ticks."))


def cursed_spells() -> List[str]:
    """Ids of the six cursed spells (Black Shop stock pool + loot table)."""
    return [sid for sid, s in SPELLS.items() if s.cursed]


def is_cursed(spell_id: str) -> bool:
    spell = SPELLS.get(spell_id)
    return bool(spell and spell.cursed)


# Spellbook catalog items live in EQUIPMENT/items/catalog.py (CATEGORY_SPELLBOOK)
# so the catalog stays the single source of truth for item definitions; each
# book carries a "spell:<id>" special effect tag consumed by learn_from_spellbook.


# ---------------------------------------------------------------- caps & gates
def tier_cap(warrior) -> int:
    """Maximum spell tier allowed by the character's BASE stats (HP/stamina/mana).

    A warrior with small pools physically cannot master high tiers — the cap
    grows with max_mana, max_stamina and max_health.
    """
    mana_cap = 1 + int(getattr(warrior, "max_mana", 0) // 60)
    stamina_cap = 1 + int(getattr(warrior, "max_stamina", 0) // 90)
    health_cap = 1 + int(getattr(warrior, "max_health", 0) // 90)
    return max(1, min(5, mana_cap, stamina_cap, health_cap))


def known_spells(warrior) -> List[str]:
    """Known spell ids = personally learned + lineage-inherited (heritable)."""
    ids = list(getattr(warrior, "known_spells", []) or [])
    for entry in warrior.genome.heritable_spells:
        spell_id = entry.get("spell_id")
        if spell_id and spell_id not in ids:
            ids.append(spell_id)
    return ids


def can_cast(warrior, spell_id: str) -> Dict[str, Any]:
    """Full cast gate: known, tier cap, level, and CURRENT mana/stamina/health.

    Returns {"allowed": bool, "reason": str|None, "spell": Spell|None}.
    """
    spell = SPELLS.get(spell_id)
    if spell is None:
        return {"allowed": False, "reason": f"unknown spell '{spell_id}'", "spell": None}
    if spell_id not in known_spells(warrior):
        return {"allowed": False, "reason": f"{spell.name} is not known (learn a spellbook or inherit it)", "spell": spell}
    cap = tier_cap(warrior)
    if spell.tier > cap:
        return {"allowed": False,
                "reason": f"tier {spell.tier} exceeds base-stat cap {cap} (mana/stamina/health too low)",
                "spell": spell}
    if warrior.level < spell.level_requirement:
        return {"allowed": False,
                "reason": f"level {warrior.level} < required {spell.level_requirement}",
                "spell": spell}
    if warrior.mana < spell.mana_cost:
        return {"allowed": False,
                "reason": f"mana {warrior.mana:.0f} < cost {spell.mana_cost}", "spell": spell}
    if warrior.stamina < spell.stamina_cost:
        return {"allowed": False,
                "reason": f"stamina {warrior.stamina:.0f} < cost {spell.stamina_cost}", "spell": spell}
    if spell.health_cost and warrior.health - spell.health_cost <= 0:
        return {"allowed": False,
                "reason": f"health cost {spell.health_cost} would kill the caster", "spell": spell}
    # Cursed blood-price spells may charge a FRACTION of current HP (e.g. Flay
    # Skin = 25%). Compute before activation; never violate minimum survival.
    hp_pct = float((spell.effects or {}).get("health_cost_pct", 0.0))
    if hp_pct and warrior.health * hp_pct >= warrior.health:
        return {"allowed": False,
                "reason": f"health cost {hp_pct:.0%} would kill the caster", "spell": spell}
    return {"allowed": True, "reason": None, "spell": spell}


def cast(warrior, spell_id: str) -> Dict[str, Any]:
    """Validate + pay costs + activate. Returns outcome dict.

    On success deducts mana/stamina/health, sets warrior.active_spell and
    statistics; combat applies effects via CombatEngine.execute_spell.
    """
    gate = can_cast(warrior, spell_id)
    if not gate["allowed"]:
        return {"cast": False, "spell_id": spell_id, "reason": gate["reason"]}
    spell = gate["spell"]
    warrior.mana = max(0.0, warrior.mana - spell.mana_cost)
    warrior.stamina = max(0.0, warrior.stamina - spell.stamina_cost)
    if spell.health_cost:
        warrior.health = max(1.0, warrior.health - spell.health_cost)
    hp_pct = float((spell.effects or {}).get("health_cost_pct", 0.0))
    hp_paid = 0.0
    if hp_pct:
        hp_paid = warrior.health * hp_pct
        warrior.health = max(1.0, warrior.health - hp_paid)
    warrior.active_spell = spell_id
    warrior.statistics.setdefault("spell_casts", {})
    warrior.statistics["spell_casts"][spell_id] = int(warrior.statistics["spell_casts"].get(spell_id, 0)) + 1
    return {"cast": True, "spell_id": spell_id, "spell": spell.name,
            "school": spell.school, "subgenre": spell.subgenre, "tier": spell.tier,
            "mana_paid": spell.mana_cost, "stamina_paid": spell.stamina_cost,
            "health_paid": spell.health_cost + hp_paid}


# ---------------------------------------------------------------- learning
def learn_from_spellbook(warrior, item) -> Dict[str, Any]:
    """Consume a single-use spellbook: learn the spell + transmit to lineage.

    The learned spell becomes a heritable genome entry (like a genome curse):
    descendants inherit it through genome lineage, and evolve()/mutate()
    preserve it. Cursed spellbooks (e.g. Vampiric Blood) mark the heritage.
    """
    from EQUIPMENT.inventory.item import Item

    if item.category != "SPELLBOOK":
        return {"learned": False, "reason": f"'{item.name}' is not a spellbook"}
    spell_ids = [tag.split(":", 1)[1] for tag in (item.special_effects or []) if tag.startswith("spell:")]
    if not spell_ids:
        return {"learned": False, "reason": "spellbook carries no spell"}
    spell_id = spell_ids[0]
    spell = SPELLS.get(spell_id)
    if spell is None:
        return {"learned": False, "reason": f"spellbook references unknown spell '{spell_id}'"}
    cap = tier_cap(warrior)
    if spell.tier > cap:
        return {"learned": False,
                "reason": f"{spell.name} tier {spell.tier} exceeds base-stat cap {cap}"}

    effects_tags = list(item.special_effects or [])
    cursed = "cursed" in effects_tags

    if spell_id not in getattr(warrior, "known_spells", []):
        warrior.known_spells.append(spell_id)

    heritage = {
        "spell_id": spell_id,
        "school": spell.school,
        "subgenre": spell.subgenre,
        "tier": spell.tier,
        "cursed": cursed,
        "source_warrior_id": warrior.id,
        "source_item_id": item.item_id,
        "learned_at": time.time(),
    }
    warrior.genome.heritable_spells.append(heritage)
    warrior.genome.record_evolution("spell_inheritance", {
        "event": "spell_inheritance", "spell_id": spell_id, "school": spell.school,
        "subgenre": spell.subgenre, "cursed": cursed,
        "source_item_id": item.item_id, "parent_version": warrior.genome.version,
        "timestamp": heritage["learned_at"],
    })
    # Single use: the caller (Warrior.use_spellbook) consumes the book after
    # this returns, keeping validation and consumption in one place.
    return {"learned": True, "spell_id": spell_id, "spell": spell.name,
            "school": spell.school, "subgenre": spell.subgenre, "cursed": cursed,
            "heritable": True, "consumed_item": item.item_id}


def spell_summary(warrior) -> Dict[str, Any]:
    """UI/API view of a warrior's spell knowledge and caps."""
    cap = tier_cap(warrior)
    return {
        "warrior_id": warrior.id,
        "tier_cap": cap,
        "cap_sources": {"mana": getattr(warrior, "max_mana", 0),
                        "stamina": getattr(warrior, "max_stamina", 0),
                        "health": getattr(warrior, "max_health", 0)},
        "known": [{"spell_id": s, "name": SPELLS[s].name, "school": SPELLS[s].school,
                   "subgenre": SPELLS[s].subgenre, "tier": SPELLS[s].tier}
                  for s in known_spells(warrior) if s in SPELLS],
        "heritable": warrior.genome.heritable_spells,
        "schools": sorted({SPELLS[s].school for s in known_spells(warrior) if s in SPELLS}),
    }


def castable_spells(warrior) -> List[str]:
    return [s for s in known_spells(warrior)
            if s in SPELLS and can_cast(warrior, s)["allowed"]]