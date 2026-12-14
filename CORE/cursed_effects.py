"""Cursed spell combat mechanics (master prompt section 3).

The six ΔCaptN cursed spells have mechanics beyond simple damage/heal effects:
melee reflection (Flay Skin), resource draining (Parasite Link), corpse
reanimation (Puppet Corpse), armor-piercing AoE with self-damage (Bone
Shrapnel), corpse devouring with forced movement (Cannibalism), and HP-sharing
clones (Blood Mirror). This module implements those mechanics plus a tick
processor that advances effect durations and temporary-entity lifetimes.

Integration (all additive; legacy worlds load unchanged):
- Warrior.spell_effects (dict) tracks active cursed effects with expiry steps.
- Simulation.cursed_entities holds temporary puppets/clones.
- CombatEngine.execute_attack applies Flay Skin reflection.
- CombatEngine.execute_spell dispatches cursed activation (costs already paid
  by CORE.spells.cast).
- Simulation._cursed_step() advances durations, drains, entities, cleanup.

Design rules honoured:
- No recursive damage loops (reflection applies via take_damage, never
  re-entering execute_attack).
- No duplicate death/loot events (temporary entities never own inventory,
  genome or identity; the clone shares the owner's HP and dies with them).
- Temporary entities are never permanently resurrected gladiators.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from CORE.spells import SPELLS, is_cursed


# ---------------------------------------------------------------- entities
@dataclass
class CursedEntity:
    """A temporary combat entity created by a cursed spell.

    kind == "puppet": reanimated corpse; has its own temporary HP and attacks
        the nearest valid target (ally or enemy) each tick.
    kind == "clone":  Blood Mirror duplicate; shares the owner's HP pool (no
        independent HP) and disappears when the owner dies or the duration ends.
    """
    entity_id: str
    kind: str                 # "puppet" | "clone"
    owner_id: str             # gladiator who cast the spell
    source_id: str            # corpse id (puppet) or original id (clone)
    position: tuple
    expires_step: int
    health: float = 0.0       # puppet: temporary HP; clone: unused (shares owner HP)
    attack_power: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {"entity_id": self.entity_id, "kind": self.kind, "owner_id": self.owner_id,
                "source_id": self.source_id, "position": list(self.position),
                "expires_step": self.expires_step, "health": self.health,
                "attack_power": self.attack_power}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CursedEntity":
        return cls(entity_id=data["entity_id"], kind=data["kind"], owner_id=data["owner_id"],
                   source_id=data["source_id"], position=tuple(data.get("position", (1, 1))),
                   expires_step=int(data.get("expires_step", 0)),
                   health=float(data.get("health", 0.0)),
                   attack_power=float(data.get("attack_power", 0.0)))


# ---------------------------------------------------------------- helpers
def _all_combatants(sim) -> List[Any]:
    return list(sim.warriors) + list(sim.enemies)


def find_corpse(sim, near: Optional[tuple] = None) -> Optional[Any]:
    """Nearest valid corpse (dead warrior) in the arena, optionally near a position."""
    corpses = [w for w in _all_combatants(sim) if not w.is_alive]
    if not corpses:
        return None
    if near is None:
        return corpses[0]
    return min(corpses, key=lambda c: sim.arena.get_distance(*near, *c.position))


def _nearest_target(sim, entity: CursedEntity, exclude_owner: bool = False):
    """Nearest living combatant for a puppet (ally or enemy), excluding the owner."""
    candidates = [w for w in _all_combatants(sim)
                  if w.is_alive and w.id != entity.entity_id
                  and not (exclude_owner and w.id == entity.owner_id)]
    if not candidates:
        return None
    return min(candidates, key=lambda c: sim.arena.get_distance(*entity.position, *c.position))


def _owner(sim, owner_id: str):
    return next((w for w in _all_combatants(sim) if w.id == owner_id), None)


def _set_effect(warrior, spell_id: str, expires_step: int, params: Dict[str, Any]) -> None:
    spell = SPELLS.get(spell_id)
    warrior.spell_effects[spell_id] = {
        "spell_id": spell_id,
        "opcode": spell.opcode if spell else "",
        "expires_step": int(expires_step),
        "params": params,
    }


def has_effect(warrior, spell_id: str) -> bool:
    return spell_id in getattr(warrior, "spell_effects", {})


# ---------------------------------------------------------------- activation
def activate_cursed(caster, spell_id: str, sim, target=None) -> Dict[str, Any]:
    """Apply a cursed spell's special mechanics. Costs are already paid by
    CORE.spells.cast (called by CombatEngine.execute_spell). Returns an outcome
    dict. Never raises for missing corpses/targets — reports gracefully."""
    spell = SPELLS.get(spell_id)
    if spell is None or not spell.cursed:
        return {"activated": False, "spell_id": spell_id, "reason": "not a cursed spell"}
    if sim is None:
        return {"activated": False, "spell_id": spell_id, "reason": "no simulation context"}
    step = getattr(sim, "step", 0)
    duration = spell.duration or 0

    if spell_id == "flay_skin":
        _set_effect(caster, "flay_skin", step + max(1, duration), {"reflect": 0.5})
        return {"activated": True, "spell_id": spell_id, "effect": "reflect_melee",
                "duration": duration, "message": f"{caster.identity.name} raises Flay Skin"}

    if spell_id == "parasite_link":
        if target is None or not target.is_alive:
            return {"activated": False, "spell_id": spell_id, "reason": "no living target to link"}
        dist = sim.arena.get_distance(*caster.position, *target.position)
        if dist > 1:
            return {"activated": False, "spell_id": spell_id,
                    "reason": f"target out of contact range ({dist})"}
        _set_effect(caster, "parasite_link", step + max(1, duration),
                    {"target_id": target.id, "drain_mana": 10.0, "drain_stamina": 10.0})
        return {"activated": True, "spell_id": spell_id, "effect": "parasite_link",
                "target_id": target.id, "duration": duration,
                "message": f"{caster.identity.name} links Parasite to {target.identity.name}"}

    if spell_id == "puppet_corpse":
        corpse = find_corpse(sim, near=caster.position)
        if corpse is None:
            return {"activated": False, "spell_id": spell_id, "reason": "no valid corpse to reanimate"}
        strength = corpse.genome.get_trait("strength")
        strength_val = strength.value if strength else 0.5
        puppet = CursedEntity(
            entity_id=f"puppet-{uuid.uuid4().hex[:8]}", kind="puppet",
            owner_id=caster.id, source_id=corpse.id, position=tuple(corpse.position),
            expires_step=step + max(1, duration),
            health=max(10.0, corpse.max_health * 0.5),
            attack_power=6.0 + strength_val * 10.0,
        )
        sim.cursed_entities.append(puppet)
        return {"activated": True, "spell_id": spell_id, "effect": "reanimate",
                "entity_id": puppet.entity_id, "source_id": corpse.id, "duration": duration,
                "message": f"{caster.identity.name} reanimates a corpse as a puppet"}

    if spell_id == "bone_shrapnel":
        # Armor-piercing AoE: damage every living enemy in spell range, ignoring armor.
        damage_total = 0.0
        base = float((spell.effects or {}).get("aoe_damage", 0.0))
        affinity = caster.genome.get_trait("affinity")
        affinity_val = affinity.value if affinity else 0.5
        hit_ids = []
        for opponent in _all_combatants(sim):
            if opponent.id == caster.id or not opponent.is_alive:
                continue
            if sim.arena.get_distance(*caster.position, *opponent.position) > 3:
                continue
            dmg = max(1.0, base + affinity_val * 6.0 - opponent.genome.get_trait("endurance").value * 2.0
                      if opponent.genome.get_trait("endurance") else base + affinity_val * 6.0)
            actual = opponent.take_damage(dmg)  # armor ignored (no equipment_bonus subtracted)
            damage_total += actual
            hit_ids.append(opponent.id)
            if not opponent.is_alive:
                caster.statistics["damage_dealt"] = caster.statistics.get("damage_dealt", 0.0) + actual
        _set_effect(caster, "bone_shrapnel", step + max(1, duration),
                    {"self_damage_per_move": 2.0})
        return {"activated": True, "spell_id": spell_id, "effect": "aoe",
                "damage": damage_total, "hit_ids": hit_ids, "duration": duration,
                "message": f"{caster.identity.name} erupts Bone Shrapnel ({len(hit_ids)} hit)"}

    if spell_id == "cannibalism":
        return devour_corpse(caster, sim)

    if spell_id == "blood_mirror":
        # Prevent infinite clone generation: only one clone per caster at a time.
        if any(e.kind == "clone" and e.owner_id == caster.id for e in sim.cursed_entities):
            return {"activated": False, "spell_id": spell_id, "reason": "a Blood Mirror clone already exists"}
        clone = CursedEntity(
            entity_id=f"clone-{uuid.uuid4().hex[:8]}", kind="clone",
            owner_id=caster.id, source_id=caster.id, position=tuple(caster.position),
            expires_step=step + max(1, duration), health=0.0, attack_power=0.0,
        )
        sim.cursed_entities.append(clone)
        return {"activated": True, "spell_id": spell_id, "effect": "clone",
                "entity_id": clone.entity_id, "duration": duration,
                "message": f"{caster.identity.name} splits into a Blood Mirror clone"}

    return {"activated": False, "spell_id": spell_id, "reason": "unhandled cursed spell"}


# ---------------------------------------------------------------- reflection
def apply_reflection(target, attacker, damage: float, engine, turn) -> float:
    """Flay Skin: reflect 50% of incoming MELEE damage to the attacker.

    Called from CombatEngine.execute_attack after the target takes damage. The
    reflected damage is applied via take_damage (never re-entering execute_attack),
    so it cannot trigger further reflection — no recursive loops. Returns the
    reflected amount (0.0 when inactive).
    """
    if damage <= 0 or target is None or attacker is None:
        return 0.0
    effect = getattr(target, "spell_effects", {}).get("flay_skin")
    if not effect:
        return 0.0
    reflect_pct = float(effect.get("params", {}).get("reflect", 0.5))
    reflected = damage * reflect_pct
    if reflected <= 0:
        return 0.0
    actual = attacker.take_damage(reflected)
    target.statistics["damage_reflected"] = target.statistics.get("damage_reflected", 0.0) + actual
    engine._record(turn, target, "REFLECT", attacker, actual,
                   f"{target.identity.name} reflects {actual:.1f} with Flay Skin")
    return actual


# ---------------------------------------------------------------- devour / forced move
def devour_corpse(warrior, sim) -> Dict[str, Any]:
    """Cannibalism: devour a valid corpse to restore 40% of maximum HP.

    Never heals above max HP. Reports gracefully when no corpse exists (no
    infinite loop, no state change).
    """
    corpse = find_corpse(sim, near=warrior.position)
    if corpse is None:
        return {"activated": False, "spell_id": "cannibalism", "reason": "no valid corpse to devour"}
    heal = warrior.max_health * 0.40
    before = warrior.health
    warrior.health = min(warrior.max_health, warrior.health + heal)
    healed = warrior.health - before
    warrior.statistics["corpses_devoured"] = warrior.statistics.get("corpses_devoured", 0) + 1
    return {"activated": True, "spell_id": "cannibalism", "effect": "devour",
            "corpse_id": corpse.id, "heal": healed, "health": warrior.health,
            "message": f"{warrior.identity.name} devours a corpse (+{healed:.1f} HP)"}


def forced_move_to_corpse(warrior, sim) -> Dict[str, Any]:
    """Cannibalism: if HP < 30% of max and a corpse exists, move toward the
    nearest corpse. Respects map boundaries; does nothing (no loop) when no
    corpse exists. Returns the movement outcome."""
    if warrior.max_health <= 0 or warrior.health / warrior.max_health >= 0.30:
        return {"moved": False, "reason": "HP not below 30% threshold"}
    corpse = find_corpse(sim, near=warrior.position)
    if corpse is None:
        return {"moved": False, "reason": "no corpse available; no forced movement"}
    x, y = warrior.position
    candidates = [(x + dx, y + dy) for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0)]]
    candidates = [p for p in candidates if sim.arena.is_walkable(*p)]
    if not candidates:
        return {"moved": False, "reason": "no walkable tile toward corpse"}
    best = min(candidates, key=lambda p: sim.arena.get_distance(*p, *corpse.position))
    warrior.position = best
    return {"moved": True, "position": best, "corpse_id": corpse.id,
            "message": f"{warrior.identity.name} is forced toward a corpse"}


# ---------------------------------------------------------------- message corruption
def corrupt_caster_message(message: Dict[str, Any], caster_id: str) -> Dict[str, Any]:
    """Parasite Link special effect: corrupt JSON messages originating from the
    caster. Only affects the caster's own messages, preserves valid JSON
    structure, and marks corruption in metadata. Never corrupts unrelated
    messages. Communication stays optional (callers may skip this entirely)."""
    if not isinstance(message, dict):
        return message
    if message.get("sender_id") != caster_id and message.get("author") != caster_id:
        return message  # not the caster's message — leave untouched
    corrupted = dict(message)
    # Corrupt a text payload while preserving JSON structure.
    for key in ("text", "message", "content", "body"):
        if key in corrupted and isinstance(corrupted[key], str):
            corrupted[key] = _scramble(corrupted[key])
            break
    meta = dict(corrupted.get("metadata") or {})
    meta["corrupted"] = True
    meta["corruption_source"] = "PARASITE_LINK"
    corrupted["metadata"] = meta
    return corrupted


def _scramble(text: str) -> str:
    """Deterministic light corruption that keeps the string valid JSON-safe."""
    if not text:
        return text
    chars = list(text)
    for i in range(0, len(chars), 3):
        if chars[i].isalpha():
            chars[i] = chars[i].upper() if chars[i].islower() else chars[i].lower()
    return "".join(chars)


# ---------------------------------------------------------------- tick processor
def tick_cursed(sim) -> List[Dict[str, Any]]:
    """Advance cursed effects and temporary entities each simulation step.

    - Parasite Link drains 10 mana + 10 stamina per tick from a linked target
      at contact range (only what the target possesses).
    - Expired effects are removed.
    - Puppets attack the nearest valid target (ally or enemy) each tick.
    - Clones share the owner's HP; a clone disappears when the owner dies.
    - Blood Mirror clones are removed when the owner dies (no duplicate death).
    Returns a list of event dicts for the sim results.
    """
    events: List[Dict[str, Any]] = []
    step = getattr(sim, "step", 0)

    # 1) Warrior spell effects: per-tick drain + expiry.
    for warrior in _all_combatants(sim):
        effects = getattr(warrior, "spell_effects", None)
        if not effects:
            continue
        for spell_id in list(effects.keys()):
            effect = effects[spell_id]
            if step >= int(effect.get("expires_step", 0)):
                effects.pop(spell_id, None)
                events.append({"event": "cursed_expire", "warrior_id": warrior.id, "spell_id": spell_id})
                continue
            if spell_id == "parasite_link":
                _tick_parasite(warrior, effect, sim, events)

    # 2) Temporary entities: puppets attack, clones share HP, cleanup.
    surviving: List[CursedEntity] = []
    for entity in sim.cursed_entities:
        owner = _owner(sim, entity.owner_id)
        # Clone disappears immediately when the original dies (shared death condition).
        if entity.kind == "clone":
            if owner is None or not owner.is_alive:
                events.append({"event": "clone_removed", "entity_id": entity.entity_id,
                               "reason": "owner_dead"})
                continue
            if step >= entity.expires_step:
                events.append({"event": "clone_removed", "entity_id": entity.entity_id,
                               "reason": "expired"})
                continue
            surviving.append(entity)
            continue
        # Puppet: attack nearest valid target each tick, then expire.
        if step >= entity.expires_step:
            events.append({"event": "puppet_removed", "entity_id": entity.entity_id,
                           "reason": "expired"})
            continue
        target = _nearest_target(sim, entity)
        if target is not None:
            dmg = max(1.0, entity.attack_power)
            actual = target.take_damage(dmg)
            events.append({"event": "puppet_attack", "entity_id": entity.entity_id,
                           "target_id": target.id, "damage": actual})
            if not target.is_alive:
                events.append({"event": "puppet_kill", "entity_id": entity.entity_id,
                               "target_id": target.id})
        surviving.append(entity)
    sim.cursed_entities = surviving
    return events


def _tick_parasite(warrior, effect: Dict[str, Any], sim, events: List[Dict[str, Any]]) -> None:
    params = effect.get("params", {})
    target_id = params.get("target_id")
    target = _owner(sim, target_id) if target_id else None
    if target is None or not target.is_alive:
        return  # link broken (target gone/dead) — no drain this tick
    dist = sim.arena.get_distance(*warrior.position, *target.position)
    if dist > 1:
        return  # target left contact range — link stalls, no drain
    drain_mana = float(params.get("drain_mana", 10.0))
    drain_stamina = float(params.get("drain_stamina", 10.0))
    mana_taken = min(drain_mana, target.mana)
    stamina_taken = min(drain_stamina, target.stamina)
    target.mana = max(0.0, target.mana - mana_taken)
    target.stamina = max(0.0, target.stamina - stamina_taken)
    warrior.mana = min(warrior.max_mana, warrior.mana + mana_taken)
    warrior.stamina = min(warrior.max_stamina, warrior.stamina + stamina_taken)
    if mana_taken or stamina_taken:
        events.append({"event": "parasite_drain", "caster_id": warrior.id, "target_id": target.id,
                       "mana": mana_taken, "stamina": stamina_taken})


def active_cursed_summary(warrior) -> Dict[str, Any]:
    """UI/API view of a warrior's active cursed effects."""
    return {
        "warrior_id": warrior.id,
        "active": [
            {"spell_id": sid, "opcode": eff.get("opcode", ""),
             "expires_step": eff.get("expires_step"), "params": eff.get("params", {})}
            for sid, eff in getattr(warrior, "spell_effects", {}).items()
        ],
    }