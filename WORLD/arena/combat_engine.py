"""Deterministic combat rules shared by arena and expedition simulations."""
from dataclasses import dataclass
from typing import List, Optional, Dict, Any
import random
from .arena import Arena
from WORLD.physics.physics import PhysicsEngine
from CORE.warrior import Warrior
from CORE.infection import combat_modifiers

@dataclass
class CombatEvent:
    turn: int
    warrior_id: str
    action: str
    target_id: Optional[str]
    damage: float = 0.0
    message: str = ""


def _trait_value(warrior: Warrior, name: str) -> float:
    """Trait value; genomes may legitimately lack traits, and 0.5 is the same
    neutral default Warrior.__post_init__ applies to missing traits."""
    trait = warrior.genome.get_trait(name)
    return trait.value if trait is not None else 0.5

class CombatEngine:
    def __init__(self, arena: Arena, seed: int | None = None):
        self.arena = arena
        self.physics = PhysicsEngine()
        self.events: List[CombatEvent] = []
        self.rng = random.Random(seed)
        # Set by Simulation so cursed-spell mechanics can reach corpses,
        # temporary entities and arena distances. None for standalone use.
        self.sim = None

    def execute_action(self, actor: Warrior, action: str, target: Optional[Warrior], turn: int) -> CombatEvent:
        normalized = (action or "OBSERVE").upper()
        if not actor.is_alive:
            return self._record(turn, actor, normalized, target, 0, "Actor is defeated")
        if normalized in {"ATTACK", "EXECUTE_ATTACK"}:
            if target is None or not target.is_alive:
                return self._record(turn, actor, normalized, target, 0, "No living target")
            if not self.physics.is_in_range(actor.position, target.position, 1):
                return self._record(turn, actor, normalized, target, 0, "Target out of range")
            result = self.execute_attack(actor, target, turn)
            return self.events[-1]
        if normalized in {"BLOCK", "DEFEND", "EXECUTE_DEFENSE"}:
            if actor.stamina < 5:
                return self._record(turn, actor, "BLOCK", target, 0, "Too exhausted to block")
            actor.stamina -= 5
            actor.status_effects.append("blocking")
            return self._record(turn, actor, "BLOCK", target, 0, "Defensive stance")
        if normalized == "DODGE":
            if actor.stamina < 8:
                return self._record(turn, actor, "DODGE", target, 0, "Too exhausted to dodge")
            actor.stamina -= 8
            agility = _trait_value(actor, "agility")
            success = self.rng.random() < min(0.9, 0.2 + agility * 0.65)
            if success:
                actor.status_effects.append("dodging")
            return self._record(turn, actor, normalized, target, 0, "Dodged" if success else "Dodge failed")
        if normalized in {"REST", "RECOVER"}:
            actor.recover_stamina(12)
            actor.mana = min(actor.max_mana, actor.mana + 5)
            return self._record(turn, actor, normalized, target, 0, "Recovered resources")
        if normalized == "MAGIC":
            if actor.mana < 10:
                return self._record(turn, actor, normalized, target, 0, "Insufficient mana")
            actor.mana -= 10
            if target and target.is_alive and self.physics.is_in_range(actor.position, target.position, 3):
                damage = target.take_damage(8 + _trait_value(actor, "affinity") * 12 + actor.equipment_bonus("magic_power"))
                if not target.is_alive:
                    self._record_death(target, actor, turn, damage, False, "MAGIC")
                actor.statistics["damage_dealt"] = actor.statistics.get("damage_dealt", 0) + damage
                return self._record(turn, actor, normalized, target, damage, f"Magic hit for {damage:.1f}")
            return self._record(turn, actor, normalized, target, 0, "Magic cast without a target in range")
        if normalized in {"RETREAT", "SURVIVE", "SEEK_SAFETY"}:
            return self._record(turn, actor, normalized, target, 0, "Retreat requested")
        return self._record(turn, actor, normalized, target, 0, "No combat effect")

    def execute_attack(self, attacker: Warrior, target: Warrior, turn: Optional[int] = None) -> Dict[str, Any]:
        if not attacker.is_alive or not target.is_alive:
            return {"success": False, "damage": 0.0, "critical": False, "miss": True}
        if attacker.stamina < 5:
            self._record(turn if turn is not None else len(self.events), attacker, "ATTACK", target, 0, "Too exhausted to attack")
            return {"success": False, "damage": 0.0, "critical": False, "miss": True, "message": "Too exhausted"}
        if not self.physics.is_in_range(attacker.position, target.position, 1):
            return {"success": False, "damage": 0.0, "critical": False, "miss": True, "message": "Out of range"}
        attacker.stamina -= 5
        strength = _trait_value(attacker, "strength")
        agility = _trait_value(attacker, "agility")
        endurance = _trait_value(target, "endurance")
        critical = self.rng.random() < 0.04 + agility * 0.12
        weapon_bonus = attacker.equipment_bonus("damage")
        armor_bonus = target.equipment_bonus("defense")
        # Infections have real gameplay consequences: derived combat modifiers
        # (never genome-trait mutation). Latent stages give no edge.
        attacker_mods = combat_modifiers(attacker)
        target_mods = combat_modifiers(target)
        base = (4.0 + strength * 13.0 + weapon_bonus - endurance * 3.0 - armor_bonus
                + attacker_mods.get("strength", 0.0) - target_mods.get("defense", 0.0))
        if "dodging" in target.status_effects:
            dodge_chance = min(.85, .2 + _trait_value(target, "agility") * .5)
            if self.rng.random() < dodge_chance:
                target.status_effects.remove("dodging")
                self._record(turn if turn is not None else len(self.events), attacker, "ATTACK", target, 0, "Target dodged")
                return {"success": False, "damage": 0.0, "critical": False, "miss": True, "message": "Target dodged"}
            target.status_effects.remove("dodging")
        if "blocking" in target.status_effects:
            base *= 0.4
            target.status_effects.remove("blocking")
        damage = max(1.0, base * (1.75 if critical else 1.0) + self.rng.uniform(-1.5, 1.5))
        actual = target.take_damage(damage)
        # Flay Skin: reflect 50% of incoming MELEE damage to the attacker. The
        # reflection lands via take_damage (never re-entering execute_attack), so
        # it cannot recurse. Death resolution order: target damage first, then
        # reflection, then each side's death is recorded once.
        turn_no = turn if turn is not None else len(self.events)
        from CORE.cursed_effects import apply_reflection
        reflected = apply_reflection(target, attacker, actual, self, turn_no)
        if not target.is_alive:
            self._record_death(target, attacker, turn, actual, critical, "ATTACK")
        if reflected > 0 and not attacker.is_alive:
            self._record_death(attacker, target, turn_no, reflected, False, "REFLECT")
        attacker.statistics["damage_dealt"] = attacker.statistics.get("damage_dealt", 0.0) + actual
        attacker.statistics["attacks"] = attacker.statistics.get("attacks", 0) + 1
        target.statistics["times_hit"] = target.statistics.get("times_hit", 0) + 1
        self._record(turn if turn is not None else len(self.events), attacker, "ATTACK", target, actual,
                     f"{'Critical hit' if critical else 'Hit'} for {actual:.1f}")
        return {"success": True, "damage": actual, "critical": critical, "miss": False,
                "reflected": reflected}

    def execute_defense(self, defender: Warrior, attacker: Warrior) -> Dict[str, Any]:
        agility = _trait_value(defender, "agility")
        chance = min(0.9, 0.25 + agility * 0.55)
        dodged = self.rng.random() < chance
        if dodged:
            defender.status_effects.append("dodging")
        else:
            defender.status_effects.append("blocking")
        return {"success": True, "blocked": not dodged, "dodged": dodged, "parried": False}

    def execute_spell(self, caster: Warrior, spell_id: str, target: Optional[Warrior],
                      turn: Optional[int] = None) -> CombatEvent:
        """Apply a learned spell: costs are paid by CORE.spells.cast (tier-capped
        by base HP/stamina/mana), then the spell's effects land here. The legacy
        generic MAGIC path stays untouched."""
        from CORE.spells import SPELLS
        turn = turn if turn is not None else len(self.events)
        spell = SPELLS.get(spell_id)
        if spell is None:
            return self._record(turn, caster, "SPELL", target, 0, f"Unknown spell '{spell_id}'")
        if not caster.is_alive:
            return self._record(turn, caster, "SPELL", target, 0, "Caster is defeated")
        from CORE.spells import cast as _cast_spell
        outcome = _cast_spell(caster, spell_id)
        if not outcome.get("cast"):
            return self._record(turn, caster, "SPELL", target, 0,
                                f"{spell.name} not cast: {outcome.get('reason', 'gate failed')}")
        # Cursed spells: costs are paid, then the special mechanics (reflect,
        # drain, reanimate, AoE, devour, clone) are applied. The generic
        # damage/heal pipeline below is skipped for cursed spells.
        if spell.cursed:
            from CORE.cursed_effects import activate_cursed
            result = activate_cursed(caster, spell_id, self.sim, target)
            if result.get("activated"):
                dmg = float(result.get("damage", 0.0))
                if dmg and target is not None and not target.is_alive:
                    self._record_death(target, caster, turn, dmg, False, f"SPELL:{spell_id}")
                return self._record(turn, caster, "SPELL", target, dmg,
                                    result.get("message", f"{spell.name} activated"))
            return self._record(turn, caster, "SPELL", target, 0,
                                f"{spell.name} not activated: {result.get('reason', 'unknown')}")
        effects = spell.effects or {}
        damage = 0.0
        parts = [f"{spell.name} ({spell.school}/{spell.subgenre})"]
        if effects.get("self_target"):
            heal = float(effects.get("heal", 0.0))
            if heal:
                caster.health = min(caster.max_health, caster.health + heal)
                parts.append(f"healed {heal:.1f}")
            if effects.get("defense_buff"):
                caster.status_effects.append("blocking")
                parts.append("ward raised")
            relief = float(effects.get("infection_relief", 0.0))
            if relief:
                for record in (getattr(caster, "infections", {}) or {}).values():
                    if record.get("stage") not in (None, "cleared"):
                        record["severity"] = max(0.0, float(record.get("severity", 0.0)) - relief)
                        parts.append("infection eased")
        else:
            if target is None or not target.is_alive:
                return self._record(turn, caster, "SPELL", target, 0, "No living target")
            if not self.physics.is_in_range(caster.position, target.position, 3):
                return self._record(turn, caster, "SPELL", target, 0, "Target out of spell range")
            damage = float(effects.get("damage", 0.0))
            if damage:
                if effects.get("ignore_armor"):
                    armor_bonus = 0.0
                else:
                    armor_bonus = target.equipment_bonus("defense")
                damage = max(1.0, damage + _trait_value(caster, "affinity") * 6.0
                             - _trait_value(target, "endurance") * 2.0 - armor_bonus)
                actual = target.take_damage(damage)
                damage = actual
                if not target.is_alive:
                    self._record_death(target, caster, turn, actual, False, f"SPELL:{spell_id}")
                caster.statistics["damage_dealt"] = caster.statistics.get("damage_dealt", 0.0) + actual
                parts.append(f"hit for {actual:.1f}")
            drain = float(effects.get("stamina_drain", 0.0))
            if drain:
                target.stamina = max(0.0, target.stamina - drain)
                parts.append(f"drained {drain:.1f} stamina")
        return self._record(turn, caster, "SPELL", target, damage, " ".join(parts))

    def _record_death(self, victim: Warrior, killer: Warrior, turn, damage: float, critical: bool, cause: str) -> None:
        """Capture cause-of-death facts on the victim so dead-warrior management is truthful."""
        victim.statistics["death_info"] = {
            "killer_id": killer.id, "killer_name": killer.identity.name,
            "cause": cause, "turn": turn, "final_damage": float(damage), "critical": bool(critical),
        }
        victim.statistics.setdefault("losses", 0)
        victim.statistics["losses"] = victim.statistics.get("losses", 0) + 1

    def _record(self, turn, actor, action, target, damage, message):
        event = CombatEvent(turn, actor.id, action, target.id if target else None, float(damage), message)
        self.events.append(event)
        actor_history = actor.statistics.setdefault("combat_history", [])
        actor_history.append({"turn": turn, "action": action, "target_id": target.id if target else None,
                              "damage": float(damage), "message": message, "role": "actor"})
        del actor_history[:-500]
        if target is not None:
            target_history = target.statistics.setdefault("combat_history", [])
            target_history.append({"turn": turn, "action": action, "target_id": actor.id,
                                   "damage": float(damage), "message": message, "role": "target"})
            del target_history[:-500]
        return event

    def find_nearest_enemy(self, warrior: Warrior, enemies: List[Warrior]) -> Optional[Warrior]:
        candidates = [e for e in enemies if e.is_alive and e.id != warrior.id]
        return min(candidates, key=lambda e: self.arena.get_distance(*warrior.position, *e.position), default=None)

    def get_combat_log(self, limit: int = 20) -> List[Dict[str, Any]]:
        return [event.__dict__.copy() for event in self.events[-max(0, limit):]]

    def get_summary(self) -> str:
        return "\n".join(f"T{e.turn} | {e.warrior_id} | {e.action} | {e.message}" for e in self.events)
