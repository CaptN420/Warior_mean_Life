"""Main Warrior Road Life simulation; every combatant uses the ΔCaptN runtime."""
from __future__ import annotations
import random, uuid
from typing import Any, List, Dict, Optional
from CORE.warrior import Warrior
from CORE.identity.warrior_identity import create_warrior_id
from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.memory.memory import WarriorMemory, MemoryType
from WORLD.arena.arena import Arena, ASCIRenderer
from WORLD.arena.combat_engine import CombatEngine
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from EQUIPMENT.inventory.manager import InventoryManager
from EQUIPMENT.inventory.item import Item
from EQUIPMENT.loot.loot_system import LootSystem
from CORE.vault import SharedVault, VaultError, VAULT_OWNER
from CORE.economy import LudusTreasury, STARTING_GOLD
from CORE.shop import LudusShop
from CORE.shop_spawn import ShopSpawnManager
from CORE.housing import HousingState
from CORE.infection import InfectionSystem, has_transmissible_infection
from CORE.social import SocialSim
from CORE.laboratory import LaboratoryRegistry
from CORE.dead_pool import DeadPool, MirrorBlackLight, RevivalError
from CORE import progression as _progression

DEFAULT_BEHAVIOR = """START:
PERCEPTION:
    RUN OBSERVE
    RUN ANALYZE
STRATEGY:
    IF stamina < 12 THEN
        RUN REST
    ELSE
        IF health_percent < 25 THEN
            RUN RETREAT
        ELSE
            IF enemy_distance <= 1 THEN
                RUN ATTACK
            ELSE
                RUN APPROACH
            END
        END
    END
LEARN:
    RUN LEARN
"""

ARCHETYPE_PROGRAMS = {
    "adaptive": """START:
RUN OBSERVE
RUN ANALYZE
IF stamina < 12 THEN
    RUN REST
ELSE
    IF health_percent < 25 THEN
        RUN RETREAT
    ELSE
        IF enemy_distance <= 1 THEN
            RUN ATTACK
        ELSE
            RUN NEURAL_DECIDE
        END
    END
END
RUN LEARN
""",
    "tactician": """START:
RUN OBSERVE
RUN ANALYZE_OPPONENT
IF enemy_distance <= 1 AND enemy_health < 35 THEN
    RUN ATTACK
ELSE
    IF under_attack THEN
        RUN DODGE
    ELSE
        RUN NEURAL_DECIDE
    END
END
RUN LEARN
""",
    "berserker": DEFAULT_BEHAVIOR.replace("IF health_percent < 25 THEN", "IF health_percent < 12 THEN"),
    "guardian": """START:\nRUN OBSERVE\nRUN ANALYZE\nIF under_attack THEN\n    RUN BLOCK\nELSE\n    IF enemy_distance <= 1 THEN\n        RUN ATTACK\n    ELSE\n        RUN APPROACH\n    END\nEND\nRUN LEARN\n""",
    "survivor": """START:\nRUN OBSERVE\nRUN ANALYZE\nIF health_percent < 45 THEN\n    RUN RETREAT\nELSE\n    IF enemy_distance <= 1 THEN\n        RUN ATTACK\n    ELSE\n        RUN APPROACH\n    END\nEND\nRUN LEARN\n""",
    "predator": """START:\nRUN OBSERVE\nRUN ANALYZE\nIF enemy_distance <= 1 THEN\n    RUN ATTACK\nELSE\n    RUN APPROACH\nEND\nRUN ANALYZE_OPPONENT\nRUN LEARN\n""",
}

# Arena biological exposure profile (low risk, matches RISK_LEVELS["LOW"]).
ARENA_RISK = {"vampire": 0.08, "werewolf": 0.08}

class Simulation:
    def __init__(self, width: int = 20, height: int = 20, seed: int = 42):
        self.rng = random.Random(seed)
        self.arena = Arena(width, height)
        self.renderer = ASCIRenderer(self.arena)
        self.combat = CombatEngine(self.arena, seed=seed)
        self.combat.sim = self  # cursed-spell mechanics need corpses/entities/distances
        self.inventory_manager = InventoryManager()
        self.loot_system = LootSystem(self.inventory_manager, seed=seed)
        self.treasury = LudusTreasury(gold=STARTING_GOLD)
        self.shop_spawn = ShopSpawnManager(seed=seed)
        self.shop = LudusShop(self.treasury, self.inventory_manager, spawn=self.shop_spawn)
        self.housing = HousingState()
        self.infection_system = InfectionSystem(seed=seed)
        self.social_sim = SocialSim()
        self.laboratories = LaboratoryRegistry()
        self.warriors: List[Warrior] = []
        self.enemies: List[Warrior] = []
        # Temporary cursed entities (Puppet Corpse puppets, Blood Mirror clones).
        # Additive; legacy worlds load with an empty list.
        self.cursed_entities: List[Any] = []
        self.generation = 0
        self.step = 0
        self.running = True
        self.decisions_log: List[Dict] = []
        self.interpreters: Dict[str, ΔCaptNInterpreter] = {}
        self._moved_this_step: set = set()  # per-step movement tracker (cursed penalties)
        # Dead pool + Mirror Black Light revival (master prompt extension).
        # Additive; legacy worlds load with empty pool and fresh mirror.
        self.dead_pool = DeadPool()
        self.mirror_black_light = MirrorBlackLight(self.dead_pool)

    def create_warrior(self, name: str = "CAPTN", seed: int = 1001, archetype: str = "adaptive", program: str | None = None) -> Warrior:
        identity = create_warrior_id(name=name, seed=seed)
        traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
        genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
        # A small archetype-specific genetic signature creates actual diversity.
        boosts = {"berserker": {"strength": .18, "aggression": .2}, "guardian": {"endurance": .2, "cooperation": .15},
                  "survivor": {"resilience": .2, "adaptability": .15}, "tactician": {"intelligence": .2, "focus": .15},
                  "predator": {"agility": .18, "instinct": .15}}
        for trait_name, amount in boosts.get(archetype.lower(), {}).items():
            if trait_name in genome.traits:
                genome.traits[trait_name].value = min(1.0, genome.traits[trait_name].value + amount)
        genome._update_checksum()
        position = self._random_walkable_position()
        warrior = Warrior(identity=identity, genome=genome, memory=WarriorMemory(), position=position,
                          behavior_program=program or ARCHETYPE_PROGRAMS.get(archetype.lower(), DEFAULT_BEHAVIOR),
                          provenance={"origin": "generated", "archetype": archetype})
        warrior.statistics.update({"wins": 0, "losses": 0, "battles": 0, "damage_dealt": 0.0, "damage_received": 0.0})
        return warrior

    def create_enemy(self, name: str = "ENEMY", seed: int = 2002, archetype: str = "berserker") -> Warrior:
        return self.create_warrior(name=name, seed=seed, archetype=archetype)

    def _random_walkable_position(self):
        occupied = {w.position for w in self.warriors + self.enemies if w.is_alive}
        for _ in range(100):
            pos = (self.rng.randint(1, self.arena.width - 2), self.rng.randint(1, self.arena.height - 2))
            if self.arena.is_walkable(*pos) and pos not in occupied: return pos
        for y in range(1, self.arena.height - 1):
            for x in range(1, self.arena.width - 1):
                if self.arena.is_walkable(x, y) and (x, y) not in occupied: return (x, y)
        raise RuntimeError("Arena has no free walkable spawn tile")

    def _ensure_free_position(self, warrior: Warrior):
        occupied = {w.position for w in self.warriors + self.enemies if w.is_alive and w.id != warrior.id}
        if (not self.arena.is_walkable(*warrior.position) or warrior.position in occupied):
            warrior.position = self._random_walkable_position()

    def add_warrior(self, warrior: Warrior):
        if any(w.id == warrior.id for w in self.warriors + self.enemies):
            raise ValueError("Warrior is already registered in this simulation")
        self._ensure_free_position(warrior)
        self.warriors.append(warrior)
        self._register_warrior_items(warrior)
        self.interpreters[warrior.id] = ΔCaptNInterpreter(warrior)

    def add_enemy(self, enemy: Warrior):
        if any(w.id == enemy.id for w in self.warriors + self.enemies):
            raise ValueError("Warrior is already registered in this simulation")
        self._ensure_free_position(enemy)
        self.enemies.append(enemy)
        self._register_warrior_items(enemy)
        self.interpreters[enemy.id] = ΔCaptNInterpreter(enemy)

    def _register_warrior_items(self, warrior: Warrior):
        remap = {}
        for old_id, item_data in list(warrior.inventory_items.items()):
            existing = self.inventory_manager.world_items.get(old_id)
            if existing and existing.current_owner_id not in (None, "WORLD", warrior.id):
                # A clone must own a distinct physical item; never steal another Warrior's item.
                item = Item.from_dict(item_data)
                new_id = str(uuid.uuid4())
                item.item_id = new_id
                previous_owner = item.current_owner_id
                item.current_owner_id = warrior.id
                item.owner_history.append({"from": previous_owner or "IMPORTED", "to": warrior.id, "timestamp": "clone-remap"})
                warrior.inventory_items.pop(old_id, None)
                warrior.inventory_items[new_id] = item.to_dict()
                remap[old_id] = new_id
                self.inventory_manager.register_item(item)
                continue
            if existing is None:
                item = Item.from_dict(item_data)
                self.inventory_manager.register_item(item)
            else:
                item = existing
            if item.current_owner_id != warrior.id:
                self.inventory_manager.transfer_ownership(item.item_id, warrior.id)
            warrior.inventory_items[item.item_id] = item.to_dict()
        if remap:
            warrior.equipment = {slot: remap.get(item_id, item_id) for slot, item_id in warrior.equipment.items()}
        if warrior.equipment:
            self.inventory_manager.equipped[warrior.id] = {slot: item_id for slot, item_id in warrior.equipment.items()
                                                            if item_id in self.inventory_manager.world_items}

    def equip_item(self, warrior: Warrior, item_id: str, slot_name: str) -> bool:
        self._register_warrior_items(warrior)
        item = self.inventory_manager.world_items.get(item_id)
        if item is not None and item.level_requirement > warrior.level:
            return False  # level requirement not met
        if self.inventory_manager.equip_item(warrior.id, item_id, slot_name):
            warrior.equipment[slot_name] = item_id
            return True
        return False

    def unequip_item(self, warrior: Warrior, slot_name: str) -> bool:
        if self.inventory_manager.unequip_item(warrior.id, slot_name):
            warrior.equipment.pop(slot_name, None)
            return True
        return False

    def _award_kill_loot(self, winner: Warrior, defeated: Warrior):
        if defeated.statistics.get("loot_processed"):
            return
        defeated.statistics["loot_processed"] = True
        if any(w is winner for w in self.warriors):
            bounty = 10 + 5 * defeated.level
            self.treasury.deposit(bounty, source="arena_kill",
                                  note=f"Kill bounty: {defeated.identity.name}", warrior_id=winner.id)
            winner.award_xp(25.0 + 5.0 * defeated.level, _progression.XP_SOURCE_KILL,
                            note=f"Defeated {defeated.identity.name}")
        if self.rng.random() < 0.65:
            item = self.loot_system.generate_item()
            self.loot_system.award(winner, item)
            winner.remember(MemoryType.DISCOVERY, f"Recovered {item.rarity} loot: {item.name}", 0.65,
                            ["loot", item.rarity.lower()], "arena")

    def remove_warrior(self, warrior_id: str) -> bool:
        before = len(self.warriors) + len(self.enemies)
        self.warriors = [w for w in self.warriors if w.id != warrior_id]
        self.enemies = [w for w in self.enemies if w.id != warrior_id]
        self.interpreters.pop(warrior_id, None)
        return len(self.warriors) + len(self.enemies) != before

    # ------------------------------------------------- shared vault transfer
    def _detach_item_from_warrior(self, warrior: Warrior, item_id: str) -> dict:
        """Remove an item record from a Warrior's inventory/equipment/counts."""
        item_data = warrior.inventory_items.pop(item_id)
        for slot, equipped in list(warrior.equipment.items()):
            if equipped == item_id:
                warrior.equipment.pop(slot, None)
        name = str(item_data.get("name") or "Unnamed Item")
        if name in warrior.inventory:
            warrior.inventory[name] = max(0, warrior.inventory[name] - 1)
            if warrior.inventory[name] == 0:
                warrior.inventory.pop(name, None)
        warrior_slots = self.inventory_manager.equipped.get(warrior.id, {})
        for slot, equipped in list(warrior_slots.items()):
            if equipped == item_id:
                warrior_slots.pop(slot, None)
        return item_data

    def vault_store(self, warrior: Warrior, item_id: str, vault: SharedVault) -> dict:
        """Move an item the Warrior owns into the shared vault. Atomic."""
        if item_id not in warrior.inventory_items:
            raise VaultError(f"Warrior '{warrior.identity.name}' does not own item '{item_id}'")
        item_data = self._detach_item_from_warrior(warrior, item_id)
        global_item = self.inventory_manager.world_items.get(item_id)
        if global_item is not None:
            global_item.current_owner_id = VAULT_OWNER
        vault.store(item_data)
        return item_data

    def vault_withdraw(self, warrior: Warrior, item_id: str, vault: SharedVault,
                       equip_slot: Optional[str] = None) -> dict:
        """Move an item from the shared vault into a Warrior. Atomic; auto-equips if requested."""
        item_data = vault.withdraw(item_id)  # raises VaultError when absent (no negative quantity)
        warrior.inventory_items[item_id] = item_data
        name = str(item_data.get("name") or "Unnamed Item")
        warrior.inventory[name] = warrior.inventory.get(name, 0) + 1
        global_item = self.inventory_manager.world_items.get(item_id)
        if global_item is None:
            try:
                global_item = Item.from_dict(item_data)
            except (KeyError, TypeError):
                global_item = Item(name=name or "Unknown Item",
                                   item_type=str(item_data.get("item_type", "ACCESSORY")).upper())
                global_item.item_id = item_id
            self.inventory_manager.register_item(global_item)
        self.inventory_manager.transfer_ownership(item_id, warrior.id)
        if equip_slot:
            slot = str(equip_slot).upper()
            allowed = self.inventory_manager.slot_definitions.get(slot)
            item_type = str(item_data.get("item_type", "")).upper()
            if allowed and item_type in allowed:
                self.inventory_manager.equip_item(warrior.id, item_id, slot)
                warrior.equipment[slot] = item_id
        return item_data

    def vault_transfer(self, source: Warrior, destination: Warrior, item_id: str,
                       vault: SharedVault, equip_slot: Optional[str] = None) -> dict:
        """Transfer an item Warrior-to-Warrior explicitly through the vault."""
        item_data = self.vault_store(source, item_id, vault)
        try:
            return self.vault_withdraw(destination, item_id, vault, equip_slot=equip_slot)
        except Exception:
            # Defensive rollback: the item was just stored, so restore it to the source.
            vault.items.pop(item_id, None)
            source.inventory_items[item_id] = item_data
            raise

    # ------------------------------------------------------- deletion / death
    def dispose_warrior_items(self, warrior: Warrior, vault: Optional[SharedVault] = None,
                              mode: str = "vault") -> dict:
        """Explicitly handle a Warrior's items on deletion. Never silently reassigns to an ally."""
        mode = (mode or "vault").lower()
        if mode not in {"vault", "world", "destroy"}:
            raise VaultError("disposal mode must be 'vault', 'world' or 'destroy'")
        summary = {"moved_to_vault": [], "dropped_to_world": [], "destroyed": []}
        for item_id in list(warrior.inventory_items):
            item_data = self._detach_item_from_warrior(warrior, item_id)
            global_item = self.inventory_manager.world_items.get(item_id)
            if mode == "vault" and vault is not None:
                if not vault.contains(item_id):
                    vault.store(item_data)
                summary["moved_to_vault"].append(item_id)
            elif mode == "world":
                if global_item is not None:
                    global_item.current_owner_id = "WORLD"
                summary["dropped_to_world"].append(item_id)
            else:
                self.inventory_manager.world_items.pop(item_id, None)
                summary["destroyed"].append(item_id)
        warrior.equipment = {}
        warrior.inventory = {}
        return summary

    def delete_warrior(self, warrior_id: str, vault: Optional[SharedVault] = None,
                       disposal: str = "vault") -> Optional[dict]:
        """Remove a Warrior from the simulation and explicitly dispose of its items."""
        warrior = next((w for w in self.warriors + self.enemies if w.id == warrior_id), None)
        if warrior is None:
            return None
        disposal_summary = self.dispose_warrior_items(warrior, vault=vault, mode=disposal)
        self.warriors = [w for w in self.warriors if w.id != warrior_id]
        self.enemies = [w for w in self.enemies if w.id != warrior_id]
        self.interpreters.pop(warrior_id, None)
        return {"warrior": warrior, "disposal": disposal_summary}

    def list_dead_warriors(self) -> List[Warrior]:
        """All deceased Warriors currently tracked by the simulation."""
        return [w for w in self.warriors + self.enemies if not w.is_alive]

    def _find_warrior(self, warrior_id: str) -> Optional[Warrior]:
        """Locate a Warrior in the active roster (warriors + enemies)."""
        for warrior in self.warriors + self.enemies:
            if warrior.id == warrior_id:
                return warrior
        return None

    def revive_warrior(self, warrior_id: str, now: Optional[float] = None) -> Dict[str, Any]:
        """Revive a dead Warrior via the Mirror Black Light.

        Applies the reflection mutation (genome mirrored around baseline, so the
        Warrior wakes up as the opposite of its former build), restores the
        Warrior to full health, and returns them to active duty. Rate-limited to
        3 revives per 24-hour window. Raises ``RevivalError`` on failure.
        """
        result = self.mirror_black_light.revive(warrior_id, now=now)
        warrior = self._find_warrior(warrior_id)
        if warrior is not None:
            # Swap in the reflected genome and wake the Warrior up.
            warrior.genome = Genome.from_dict(result["genome"])
            warrior.refresh_max_stats()
            warrior.health = warrior.max_health
            warrior.stamina = warrior.max_stamina
            warrior.mana = warrior.max_mana
            warrior.is_alive = True
            warrior.statistics["death_processed"] = False
            warrior.statistics["revived"] = True
            warrior.statistics["revival_count"] = int(warrior.statistics.get("revival_count", 0)) + 1
            warrior.statistics["last_revival"] = now or __import__("time").time()
        return result

    def _get_observations(self, warrior: Warrior, opponents: list[Warrior], allies: list[Warrior]) -> Dict:
        return warrior.get_observations(opponents=opponents, allies=allies)

    def run_step(self) -> Dict:
        self.step += 1
        self._moved_this_step = set()  # per-step movement tracker (Bone Shrapnel penalty)
        results = {"warriors": [], "enemies": [], "combat_log": [], "housed": [], "ecosystem": [], "cursed": []}
        housed_ids = set(self.housing.safe_hub.slots.values()) | set(self.housing.quarantine.slots.values())
        sides = [(self.warriors, self.enemies, "warriors"), (self.enemies, self.warriors, "enemies")]
        for team, opponents, result_key in sides:
            for warrior in list(team):
                if not warrior.is_alive: continue
                if warrior.id in housed_ids:
                    # Safe Hub / quarantine residents recover instead of fighting.
                    # The Hub also suppresses natural infection transmission.
                    warrior.recover_stamina(8)
                    warrior.mana = min(warrior.max_mana, warrior.mana + 4)
                    results["housed"].append(warrior.identity.name)
                    continue
                self._auto_consume(warrior)
                observations = self._get_observations(warrior, opponents, team)
                interpreter = self.interpreters.setdefault(warrior.id, ΔCaptNInterpreter(warrior))
                program = warrior.behavior_program or DEFAULT_BEHAVIOR
                interpreter.context.variables["ACTION"] = "observe"
                execution = interpreter.execute(program, observations=observations)
                action = str(interpreter.context.variables.get("ACTION", "")).lower()
                if not execution.success or not action:
                    action = warrior.think(observations)
                    self.decisions_log.append({"step": self.step, "warrior": warrior.identity.name,
                                                "fallback": True, "error": execution.error})
                target = self.combat.find_nearest_enemy(warrior, opponents)
                self._execute_action(warrior, action, target, opponents)
                record = {"name": warrior.identity.name, "health": warrior.health, "position": warrior.position,
                          "alive": warrior.is_alive, "action": action}
                results[result_key].append(record)
                self.decisions_log.append({"step": self.step, "warrior": warrior.identity.name, "action": action,
                                            "alive": warrior.is_alive})
        # Cursed effects tick after warriors act (so effects cast this step drain/expire
        # correctly) and before the death cleanup (so puppet kills are processed once).
        results["cursed"] = self._cursed_step()
        for group in (self.warriors, self.enemies):
            for warrior in group:
                warrior.status_effects = [s for s in warrior.status_effects if s not in {"blocking", "dodging"}]
                if not warrior.is_alive and not warrior.statistics.get("death_processed"):
                    self.loot_system.handle_death(warrior)
                    warrior.statistics["death_processed"] = True
                    # Preserve the dead Warrior in the graveyard for Mirror Black Light.
                    self.dead_pool.add(warrior)
        results["combat_log"] = self.combat.get_combat_log(20)
        results["ecosystem"] = self._ecosystem_step()
        return results

    def _ecosystem_step(self) -> List[Dict]:
        """Optional ecosystem work per step: infection stage progression and
        grounded social conversations. Nothing here is mandatory. Housed
        warriors are skipped (Safe Hub protection, quarantine containment)."""
        events: List[Dict] = []
        housed_ids = set(self.housing.safe_hub.slots.values()) | set(self.housing.quarantine.slots.values())
        for warrior in self.warriors + self.enemies:
            if not warrior.is_alive or warrior.id in housed_ids:
                continue
            if warrior.infections:
                events.extend(self.infection_system.advance(self.rng, warrior, context="arena"))
        conversation = self.social_sim.maybe_converse(self.warriors, self.rng,
                                                      laboratories=self.laboratories)
        if conversation:
            events.append({"event": "conversation", "entry": conversation})
        return events

    def _auto_consume(self, warrior: Warrior) -> bool:
        """AI auto-use: drink a healing consumable when critically wounded (<30% HP)."""
        if not warrior.is_alive or warrior.max_health <= 0:
            return False
        if warrior.health / warrior.max_health >= 0.30:
            return False
        for item_id, data in list(warrior.inventory_items.items()):
            category = data.get("category") or data.get("item_type")
            if category != "CONSUMABLE" or not (data.get("effect") or {}).get("heal"):
                continue
            return bool(warrior.use_potion(item_id).get("success"))
        return False

    def _execute_action(self, warrior: Warrior, action: str, target: Optional[Warrior], opponents: list[Warrior]):
        action = (action or "observe").lower()
        if action == "adapt": action = "attack" if target and self.arena.get_distance(*warrior.position, *target.position) <= 1 else "approach"
        if action == "counter": action = "attack"
        if action in {"attack", "execute_attack"}:
            if target and self.arena.get_distance(*warrior.position, *target.position) <= 1:
                event = self.combat.execute_action(warrior, "ATTACK", target, self.step)
                # Melee contact with a transmissible carrier can expose the warrior.
                if target.is_alive and has_transmissible_infection(target):
                    self.infection_system.roll_exposure(
                        self.rng, warrior, ARENA_RISK, enemy_affinity=0.2, context="combat")
                if event is not None and event.damage > 0 and any(w is warrior for w in self.warriors):
                    warrior.award_xp(event.damage, _progression.XP_SOURCE_COMBAT,
                                     note=f"Hit {target.identity.name}")
                if not target.is_alive: self._award_kill_loot(warrior, target)
            else:
                self._approach(warrior, target)
        elif action in {"block", "defend", "execute_defense"}:
            self.combat.execute_action(warrior, "BLOCK", target, self.step)
        elif action == "dodge":
            self.combat.execute_action(warrior, "DODGE", target, self.step)
        elif action == "magic":
            if warrior.known_spells:
                # Learned spells go through the school/subgenre system; costs are
                # gated by base HP/stamina/mana. Legacy MAGIC stays for unknown casters.
                spell_id = (warrior.active_spell
                            if warrior.active_spell in warrior.known_spells
                            else warrior.known_spells[0])
                event = self.combat.execute_spell(warrior, spell_id, target, self.step)
            else:
                event = self.combat.execute_action(warrior, "MAGIC", target, self.step)
            if event is not None and event.damage > 0 and any(w is warrior for w in self.warriors):
                warrior.award_xp(event.damage, _progression.XP_SOURCE_COMBAT,
                                 note=f"Spell hit {target.identity.name}")
            if target and not target.is_alive: self._award_kill_loot(warrior, target)
        elif action in {"retreat", "survive", "seek_safety"}:
            self._move_away(warrior, target)
        elif action == "approach":
            self._approach(warrior, target)
        elif action in {"move_up", "move_down", "move_left", "move_right"}:
            self._move(warrior, action)
        elif action == "explore":
            self._move(warrior, self.rng.choice(["move_up", "move_down", "move_left", "move_right"]))
        elif action in {"rest", "recover"}:
            self.combat.execute_action(warrior, "REST", target, self.step)
        warrior.statistics["battles"] = warrior.statistics.get("battles", 0) + (1 if target else 0)

    def _move(self, warrior: Warrior, direction: str):
        x, y = warrior.position
        delta = {"move_up": (0, -1), "move_down": (0, 1), "move_left": (-1, 0), "move_right": (1, 0)}.get(direction, (0, 0))
        nx, ny = x + delta[0], y + delta[1]
        if self.arena.is_walkable(nx, ny) and not any(w.is_alive and w.position == (nx, ny) for w in self.warriors + self.enemies):
            warrior.position = (nx, ny)
            self._moved_this_step.add(warrior.id)

    def _approach(self, warrior: Warrior, target: Optional[Warrior]):
        if not target or not target.is_alive: return
        x, y = warrior.position
        candidates = [(x + dx, y + dy) for dx, dy in [(0,-1),(0,1),(-1,0),(1,0)]]
        candidates = [p for p in candidates if self.arena.is_walkable(*p) and not any(w.is_alive and w.position == p for w in self.warriors + self.enemies)]
        if candidates:
            best = min(candidates, key=lambda p: self.arena.get_distance(*p, *target.position))
            warrior.position = best
            self._moved_this_step.add(warrior.id)

    def _move_away(self, warrior: Warrior, target: Optional[Warrior]):
        if not target or not target.is_alive: return
        x, y = warrior.position
        candidates = [(x + dx, y + dy) for dx, dy in [(0,-1),(0,1),(-1,0),(1,0)]]
        candidates = [p for p in candidates if self.arena.is_walkable(*p) and not any(w.is_alive and w.position == p for w in self.warriors + self.enemies)]
        if candidates:
            best = max(candidates, key=lambda p: self.arena.get_distance(*p, *target.position))
            warrior.position = best
            self._moved_this_step.add(warrior.id)

    def _cursed_step(self) -> List[Dict]:
        """Advance cursed-spell effects and temporary entities each step.

        - Parasite Link drains mana/stamina from a linked target at contact range.
        - Puppets attack the nearest valid target; clones share the owner's HP.
        - Bone Shrapnel: 2 self-damage per ACTUAL movement (no double application).
        - Cannibalism: forced movement toward the nearest corpse when HP < 30%.
        """
        from CORE.cursed_effects import tick_cursed, forced_move_to_corpse
        events = tick_cursed(self)
        # Bone Shrapnel self-damage on real movement (once per warrior per step).
        for warrior in self.warriors + self.enemies:
            if warrior.id not in self._moved_this_step:
                continue
            effect = warrior.spell_effects.get("bone_shrapnel")
            if not effect:
                continue
            per_move = float(effect.get("params", {}).get("self_damage_per_move", 2.0))
            warrior.take_damage(per_move)
            events.append({"event": "bone_shrapnel_self_damage", "warrior_id": warrior.id, "damage": per_move})
        # Cannibalism forced movement: warriors who know the spell and are critically
        # wounded are compelled toward the nearest corpse (no loop when none exists).
        for warrior in self.warriors + self.enemies:
            if not warrior.is_alive or "cannibalism" not in warrior.known_spells:
                continue
            outcome = forced_move_to_corpse(warrior, self)
            if outcome.get("moved"):
                events.append({"event": "cannibalism_forced_move", "warrior_id": warrior.id,
                               "position": list(outcome["position"])})
        return events

    def evolve(self, mutation_rate: float = 0.1):
        self.generation += 1
        for warrior in self.warriors + self.enemies:
            warrior.genome = warrior.genome.mutate(mutation_rate=mutation_rate)
            warrior.health, warrior.stamina, warrior.mana = warrior.max_health, warrior.max_stamina, warrior.max_mana
            warrior.is_alive = True
            warrior.statistics["death_processed"] = False
            warrior.statistics["loot_processed"] = False
            warrior.statistics["generation"] = self.generation
        return self.generation

    def render(self) -> str:
        return self.renderer.render(self.warriors, self.enemies)

    def run(self, steps: int = 100, render: bool = False, render_interval: int = 10):
        results = {"warriors": [], "enemies": [], "combat_log": []}
        for i in range(max(0, steps)):
            results = self.run_step()
            if render and i % max(1, render_interval) == 0:
                print(self.render())
            if not any(w.is_alive for w in self.warriors) or not any(e.is_alive for e in self.enemies):
                break
        return results

    def status(self) -> Dict:
        return {"ascii": self.render(), "step": self.step, "generation": self.generation,
                "gold": self.treasury.gold,
                "warriors": [self._warrior_status(w) for w in self.warriors],
                "enemies": [self._warrior_status(w) for w in self.enemies]}

    @staticmethod
    def _warrior_status(w):
        prog = w.progression_summary()
        return {"id": w.id, "name": w.identity.name, "hp": w.health, "max_hp": w.max_health,
                "stamina": w.stamina, "max_stamina": w.max_stamina, "mana": w.mana,
                "position": list(w.position), "alive": w.is_alive, "generation": w.genome.generation,
                "archetype": w.provenance.get("archetype", "custom"),
                "level": prog["level"], "xp": prog["xp"], "xp_to_next": prog["xp_to_next"],
                "progress_pct": prog["progress_pct"]}


def main():
    sim = Simulation()
    sim.add_warrior(sim.create_warrior("CAPTN", 1001, "adaptive"))
    sim.add_warrior(sim.create_warrior("GLADIUS", 1002, "tactician"))
    sim.add_enemy(sim.create_enemy("RAVAGER", 2001, "berserker"))
    sim.add_enemy(sim.create_enemy("SENTINEL", 2002, "guardian"))
    sim.run(steps=50, render=True, render_interval=5)

if __name__ == "__main__": main()
