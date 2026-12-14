"""Atomic persistence for the active world, Ludus roster, training pool, shared vault
and the deleted-Warrior lineage log.

Backward compatibility: ``load()`` still returns ``(simulation, ludus, training_pool)``
so existing callers and saves keep working. ``load_full()`` additionally returns the
shared vault and the deleted-Warrior log. Saves written before the vault existed load
with an empty vault and an empty deletion log.
"""
from __future__ import annotations
import json, os, tempfile
from pathlib import Path
from typing import Optional
from CORE.warrior import Warrior
from CORE.ludus import Ludus
from CORE.vault import SharedVault
from simulate import Simulation
from CORE.economy import LudusTreasury, STARTING_GOLD
from CORE.shop import LudusShop
from CORE.shop_spawn import ShopSpawnManager
from CORE.housing import HousingState
from CORE.social import SocialSim, SocialLog, RelationshipMap
from CORE.laboratory import LaboratoryRegistry
from CORE.dead_pool import DeadPool, MirrorBlackLight

class WorldStateStore:
    VERSION = 1

    @staticmethod
    def save(path: str | Path, simulation: Simulation, ludus: Ludus, training_pool: list[Warrior],
              vault: Optional[SharedVault] = None, deleted_log: Optional[list[dict]] = None,
              economy: Optional[dict] = None) -> Path:
        path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
        active = simulation.warriors + simulation.enemies
        active_ids = {w.id for w in active}
        data = {
            "format": "warrior_road_life/world", "version": WorldStateStore.VERSION,
            "arena": {"width": simulation.arena.width, "height": simulation.arena.height},
            "step": simulation.step, "generation": simulation.generation,
            "warriors": [w.to_dict() for w in simulation.warriors],
            "enemies": [w.to_dict() for w in simulation.enemies],
            "training_pool": [w.to_dict() for w in training_pool if w.id not in active_ids],
            "training_pool_ids": [w.id for w in training_pool],
            "ludus": ludus.to_dict(),
            "vault": vault.to_dict() if vault is not None else {"format": "warrior_road_life/vault", "version": 1, "items": {}},
            "deleted_warriors": deleted_log if deleted_log is not None else [],
            "economy": economy if isinstance(economy, dict) else LudusTreasury(gold=STARTING_GOLD).to_dict(),
            # Dead pool + Mirror Black Light state (additive; legacy saves load empty).
            "dead_pool": simulation.dead_pool.to_dict(),
            "mirror_black_light": simulation.mirror_black_light.to_dict(),
            "ecosystem": {
                "housing": simulation.housing.to_dict(),
                "shop_spawn": simulation.shop_spawn.to_dict(),
                "shop": simulation.shop.to_dict(),
                "social": {"log": simulation.social_sim.social_log.to_dict(),
                           "relationships": simulation.social_sim.relationships.to_dict()},
                "laboratories": simulation.laboratories.to_dict(),
                # Exposure history (phase 11): bounded global infection log.
                "infection": {"events": [e for e in simulation.infection_system.events][-200:]},
            },
        }
        fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name): os.unlink(temp_name)
        return path

    @staticmethod
    def _load(path: str | Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("format") != "warrior_road_life/world" or data.get("version") != WorldStateStore.VERSION:
            raise ValueError("Unsupported world-state format")
        arena = data.get("arena", {})
        simulation = Simulation(int(arena.get("width", 20)), int(arena.get("height", 20)))
        lookup: dict[str, Warrior] = {}
        for item in data.get("warriors", []):
            warrior = Warrior.from_dict(item); simulation.add_warrior(warrior); lookup[warrior.id] = warrior
        for item in data.get("enemies", []):
            warrior = Warrior.from_dict(item); simulation.add_enemy(warrior); lookup[warrior.id] = warrior
        for item in data.get("training_pool", []):
            warrior = Warrior.from_dict(item); lookup[warrior.id] = warrior
        pool_ids = data.get("training_pool_ids", [])
        missing_pool_ids = [wid for wid in pool_ids if wid not in lookup]
        if missing_pool_ids:
            raise ValueError(f"World state references missing training Warriors: {missing_pool_ids[:5]}")
        training_pool = [lookup[wid] for wid in pool_ids]
        ludus = Ludus.from_dict(data.get("ludus", {}), lookup)
        simulation.step = int(data.get("step", 0))
        simulation.generation = int(data.get("generation", 0))
        # Vault and deletion log are optional; legacy saves simply start empty.
        vault = SharedVault.from_dict(data.get("vault"))
        deleted_log = data.get("deleted_warriors", [])
        if not isinstance(deleted_log, list):
            deleted_log = []
        # Economy is optional; legacy saves keep the default treasury.
        economy_data = data.get("economy")
        if isinstance(economy_data, dict):
            simulation.treasury = LudusTreasury.from_dict(economy_data)
        # Dead pool + Mirror Black Light are optional; legacy saves start empty.
        simulation.dead_pool = DeadPool.from_dict(data.get("dead_pool"))
        simulation.mirror_black_light = MirrorBlackLight.from_dict(
            simulation.dead_pool, data.get("mirror_black_light"))
        # Ecosystem (housing/shop-spawn/social/laboratories) is optional; legacy
        # saves keep fresh defaults and existing saves keep working unchanged.
        eco = data.get("ecosystem")
        if isinstance(eco, dict):
            simulation.housing = HousingState.from_dict(eco.get("housing"))
            simulation.shop_spawn = ShopSpawnManager.from_dict(eco.get("shop_spawn"))
            social_data = eco.get("social")
            if isinstance(social_data, dict):
                simulation.social_sim = SocialSim(
                    social_log=SocialLog.from_dict(social_data.get("log")),
                    relationships=RelationshipMap.from_dict(social_data.get("relationships")))
            simulation.laboratories = LaboratoryRegistry.from_dict(eco.get("laboratories"))
            infection_data = eco.get("infection")
            if isinstance(infection_data, dict):
                events = infection_data.get("events")
                if isinstance(events, list):
                    simulation.infection_system.events = [e for e in events if isinstance(e, dict)][-200:]
        simulation.shop = LudusShop(simulation.treasury, simulation.inventory_manager,
                                    spawn=simulation.shop_spawn)
        if isinstance(eco, dict):
            # Whisperer unlock persists; legacy saves start locked.
            simulation.shop.whisper_unlocked = bool((eco.get("shop") or {}).get("whisper_unlocked", False))
        return simulation, ludus, training_pool, vault, deleted_log

    @staticmethod
    def load(path: str | Path) -> tuple[Simulation, Ludus, list[Warrior]]:
        """Backward-compatible loader: returns (simulation, ludus, training_pool)."""
        simulation, ludus, training_pool, _vault, _deleted = WorldStateStore._load(path)
        return simulation, ludus, training_pool

    @staticmethod
    def load_full(path: str | Path) -> tuple[Simulation, Ludus, list[Warrior], SharedVault, list[dict]]:
        """Full loader: returns (simulation, ludus, training_pool, vault, deleted_log)."""
        return WorldStateStore._load(path)