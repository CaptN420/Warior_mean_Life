"""Expeditions reuse the arena's Warrior and ΔCaptN execution pipeline."""
from __future__ import annotations
import random
from typing import Any, Dict, List
from CORE.warrior import Warrior
from CORE.memory.memory import MemoryType
from simulate import Simulation
from CORE import progression as _progression
from CORE.zones import zone_profile, ENEMY_AFFINITY
from EQUIPMENT.loot.loot_system import LootSystem
from EQUIPMENT.inventory.item import Item

MISSIONS = {
    "ancient_ruins": {"name": "Ancient Ruins", "risk": 0.45, "loot": ["forgotten_genome", "ancient_relic", "iron_shard"]},
    "cursed_forest": {"name": "Cursed Forest", "risk": 0.60, "loot": ["rare_mutation", "herbal_essence", "wolf_fang"]},
    "vampire_dungeon": {"name": "Vampire Dungeon", "risk": 0.75, "loot": ["vampiric_essence", "blood_crystal", "obsidian_blade"]},
    "wolf_territory": {"name": "Wolf Territory", "risk": 0.55, "loot": ["shapeshifter_gene", "wolf_fang", "hide"]},
    "lost_city": {"name": "Lost City", "risk": 0.85, "loot": ["legendary_relic", "ancient_genome", "gold"]},
}

class ExpeditionManager:
    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.loot_system = LootSystem(seed=seed)
        self.treasury = None  # bound to the main Ludus treasury by the API before launch
        self.infection_system = None  # bound by the API before launch; None keeps legacy behaviour

    def launch(self, team: List[Warrior], mission: str = "ancient_ruins", steps: int = 30) -> dict:
        if not 3 <= len(team) <= 5: raise ValueError("An expedition requires a team of 3 to 5 Warriors")
        if len({w.id for w in team}) != len(team): raise ValueError("Expedition team contains duplicate Warriors")
        if any(not w.is_alive for w in team): raise ValueError("All expedition Warriors must be alive")
        if mission not in MISSIONS: raise ValueError(f"Unknown mission: {mission}")
        if not 1 <= steps <= 500: raise ValueError("Expedition steps must be between 1 and 500")
        spec = MISSIONS[mission]
        sim = Simulation(width=24, height=24, seed=self.rng.randrange(1, 2**31))
        for warrior in team: sim.add_warrior(warrior)
        enemy_count = max(2, min(5, len(team)))
        for i in range(enemy_count):
            enemy = sim.create_enemy(f"{mission.upper()}_GUARD_{i+1}", self.rng.randrange(1, 2**31),
                                     self.rng.choice(["berserker", "guardian", "predator"]))
            sim.add_enemy(enemy)
        # ASCII exploration visuals: captured at start, midpoint and end so the
        # player can watch the team move through the zone, not just read a log.
        ascii_frames: List[Dict[str, Any]] = []
        def _capture(step_no: int) -> None:
            ascii_frames.append({"step": step_no, "map": sim.renderer.render(sim.warriors, sim.enemies)})
        _capture(0)
        frames = []
        midpoint = max(1, steps // 2)
        for step_no in range(1, steps + 1):
            frames.append(sim.run_step())
            if step_no == midpoint:
                _capture(step_no)
            if not any(w.is_alive for w in team) or not any(e.is_alive for e in sim.enemies): break
        _capture(len(frames))
        survivors = [w for w in team if w.is_alive]
        # Phase 4: biological exposure risk in expedition zones. Deterministic
        # rolls through the bound InfectionSystem (exposure != acquisition);
        # skipped entirely when no system is bound, preserving legacy behaviour.
        exposure_events: List[Dict[str, Any]] = []
        if self.infection_system is not None:
            profile = zone_profile(mission)
            affinities = {"vampire": 0.0, "werewolf": 0.0}
            for enemy in sim.enemies:
                aff = ENEMY_AFFINITY.get((getattr(enemy, "provenance", None) or {}).get("archetype", ""), {})
                for key in affinities:
                    affinities[key] = max(affinities[key], aff.get(key, 0.0))
            enemy_affinity = max(affinities.values())
            action_factor = min(3.0, 1.0 + 0.02 * len(frames))  # longer expeditions mean more contact
            for warrior in team:
                if not warrior.is_alive:
                    continue
                exposure_events.extend(self.infection_system.roll_exposure(
                    self.rng, warrior, profile,
                    enemy_affinity=enemy_affinity,
                    action_factor=action_factor, context=f"expedition:{mission}"))
        for warrior in team:
            # run_step already drops loot for deaths during the run; never process twice.
            if not warrior.is_alive and not warrior.statistics.get("death_processed"):
                sim.loot_system.handle_death(warrior)
                warrior.statistics["death_processed"] = True
        success = bool(survivors) and (not any(e.is_alive for e in sim.enemies) or self.rng.random() > spec["risk"])
        loot = []
        if success:
            loot_count = self.rng.randint(1, max(1, len(survivors)))
            for i in range(loot_count):
                item_name = self.rng.choice(spec["loot"])
                recipient = survivors[i % len(survivors)]
                if any(k in item_name for k in ("blade", "fang")):
                    item_type = "WEAPON"
                elif any(k in item_name for k in ("hide", "armor")):
                    item_type = "ARMOR"
                elif any(k in item_name for k in ("essence", "genome", "gene", "crystal")):
                    item_type = "MAGIC"
                else:
                    item_type = "ACCESSORY"
                item = Item(name=item_name.replace("_", " ").title(), item_type=item_type,
                            rarity=self.rng.choices(["Common", "Uncommon", "Rare", "Epic", "Legendary"], [45, 28, 17, 8, 2])[0],
                            damage=self.rng.uniform(2, 12) if item_type == "WEAPON" else 0.0,
                            defense=self.rng.uniform(2, 12) if item_type == "ARMOR" else 0.0,
                            magic_power=self.rng.uniform(2, 12) if item_type == "MAGIC" else 0.0)
                self.loot_system.award(recipient, item)
                loot.append(item.to_dict())
        gold_reward = 0
        xp_awarded: dict = {}
        if success:
            xp_amount = 25.0 + 5.0 * len(frames)
            if self.treasury is not None:
                gold_reward = 20 * len(survivors) + self.rng.randint(0, 30)
                self.treasury.deposit(gold_reward, source="expedition",
                                      note=f"{spec['name']} reward: {len(survivors)} survivor(s)")
            for warrior in survivors:
                xp_awarded[warrior.id] = warrior.award_xp(xp_amount, _progression.XP_SOURCE_EXPEDITION,
                                                          note=f"Expedition {spec['name']}")
        else:
            for warrior in survivors:
                xp_awarded[warrior.id] = warrior.award_xp(10.0 + 2.0 * len(frames),
                                                          _progression.XP_SOURCE_EXPEDITION,
                                                          note=f"Expedition {spec['name']} (survival)")
        for warrior in team:
            warrior.statistics.setdefault("expeditions", []).append({"mission": mission, "success": success,
                "survived": warrior.is_alive, "step_count": len(frames), "loot": [item["name"] for item in loot] if warrior in survivors else []})
            warrior.remember(MemoryType.DISCOVERY if success else MemoryType.SURVIVAL,
                             f"Expedition {spec['name']}: {'success' if success else 'failure'}; loot={loot}",
                             0.7 if success else 0.6, ["expedition", mission], "expedition")
        return {"mission": mission, "mission_name": spec["name"], "success": success,
                "survivors": [w.id for w in survivors], "defeated": [w.id for w in team if not w.is_alive],
                "loot": loot, "steps": len(frames), "gold_reward": gold_reward,
                "exposure": exposure_events,
                "ascii_frames": ascii_frames,
                "ascii_legend": "Legend: @ warrior   E enemy   . floor   # wall   X obstacle",
                "xp_awarded": xp_awarded, "combat_log": sim.combat.get_combat_log(50)}
