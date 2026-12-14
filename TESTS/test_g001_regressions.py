"""Round G001 regression tests — one test per demonstrated bug fix.

Bugs covered:
1. ΔCaptN documented AND/OR/NOT condition operators raise a syntax error.
2. simulate.ARCHETYPE_PROGRAMS has a duplicate "tactician" key that silently
   replaces the intended program with DEFAULT_BEHAVIOR.
3. Simulation.run(steps<0) raises NameError (results never bound).
4. A false "IF ... THEN" without ELSE/END still executes its indented body.
5. Corrupt Warrior packages (non-dict manifest or files map) raise AttributeError
   instead of WarriorPackageError.
6. CombatEngine crashes on genomes that lack the standard combat traits.
7. Expedition death loot is processed twice for Warriors that die during steps.
"""
import io
import json
import zipfile

import pytest

from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait, TraitCategory
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.transfer.warrior_package import WarriorPackageManager, WarriorPackageError
from CORE.warrior import Warrior
from EQUIPMENT.inventory.item import Item
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from TRAINING.factory import PROGRAMS
from WORLD.arena.arena import Arena
from WORLD.arena.combat_engine import CombatEngine
from WORLD.expedition import ExpeditionManager
from simulate import Simulation, ARCHETYPE_PROGRAMS, DEFAULT_BEHAVIOR

OBS = {"enemy_distance": 2, "enemy_health": 70, "own_health": 100, "health_percent": 100,
       "stamina": 100, "mana": 50, "enemy_near": True, "under_attack": False,
       "weapon_available": True, "enemy_count": 1, "ally_count": 0}


def make_warrior(name="G001", seed=7):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def test_dcaptn_condition_and_or_not_operators():
    """Bug 1: AND/OR/NOT are documented condition operators; they must evaluate."""
    engine = ΔCaptNInterpreter(make_warrior("COND", 1301))
    program = ("START:\nIF enemy_distance <= 1 AND enemy_health < 35 THEN\n"
               "    RUN ATTACK\nELSE\n    RUN APPROACH\nEND\n")
    result = engine.execute(program, {"enemy_distance": 1, "enemy_health": 20})
    assert result.success, result.error
    assert engine.context.variables["ACTION"] == "attack"

    engine_or = ΔCaptNInterpreter(make_warrior("COND_OR", 1302))
    result_or = engine_or.execute("START:\nCHECK enemy_near OR under_attack\n",
                                  {"enemy_near": False, "under_attack": True})
    assert result_or.success, result_or.error
    assert engine_or.context.variables["CHECK_RESULT"] is True

    engine_not = ΔCaptNInterpreter(make_warrior("COND_NOT", 1303))
    result_not = engine_not.execute("START:\nCHECK NOT enemy_near\n", {"enemy_near": False})
    assert result_not.success, result_not.error
    assert engine_not.context.variables["CHECK_RESULT"] is True


def test_factory_tactician_and_opportunist_programs_execute():
    """Bug 1 impact: shipped factory programs using AND must run, not fall back."""
    for archetype in ("tactician", "opportunist"):
        warrior = make_warrior(archetype.upper(), 1304)
        result = ΔCaptNInterpreter(warrior).execute(PROGRAMS[archetype], OBS)
        assert result.success, f"{archetype}: {result.error}"


def test_archetype_programs_have_no_duplicate_key_overwrite():
    """Bug 2: the duplicate "tactician" key must not replace the intended program."""
    assert "ANALYZE_OPPONENT" in ARCHETYPE_PROGRAMS["tactician"]
    assert ARCHETYPE_PROGRAMS["tactician"] != DEFAULT_BEHAVIOR
    assert len(set(ARCHETYPE_PROGRAMS.values())) == len(ARCHETYPE_PROGRAMS) == 6


def test_simulation_run_with_non_positive_steps_returns_empty_results():
    """Bug 3: run(steps<=0) must return empty results, never raise NameError."""
    sim = Simulation(seed=1311)
    empty = {"warriors": [], "enemies": [], "combat_log": []}
    assert sim.run(steps=-1) == empty
    assert sim.run(steps=0) == empty


def test_dcaptn_false_if_then_without_end_skips_body():
    """Bug 4: a false IF...THEN with no ELSE/END must not execute its body."""
    engine = ΔCaptNInterpreter(make_warrior("IFX", 1312))
    result = engine.execute("START:\nIF health_percent < 0 THEN\n    RUN ATTACK\n",
                            {"health_percent": 100})
    assert result.success, result.error
    assert not any(d.get("action") == "attack" for d in engine.context.decisions)

    # Control: a true condition still executes the body.
    engine_true = ΔCaptNInterpreter(make_warrior("IFY", 1313))
    engine_true.execute("START:\nIF health_percent > 0 THEN\n    RUN ATTACK\n",
                        {"health_percent": 100})
    assert any(d.get("action") == "attack" for d in engine_true.context.decisions)


def _pack_with_manifest(manifest_text: str, warrior: Warrior) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("manifest.json", manifest_text)
        archive.writestr("warrior.json", json.dumps(warrior.to_dict()))
    return buffer.getvalue()


def test_corrupt_package_manifest_raises_package_error():
    """Bug 5: malformed manifests/files maps must raise WarriorPackageError."""
    warrior = make_warrior("PACK", 1321)
    with pytest.raises(WarriorPackageError):
        WarriorPackageManager.import_bytes(_pack_with_manifest("[]", warrior))
    with pytest.raises(WarriorPackageError):
        WarriorPackageManager.import_bytes(_pack_with_manifest(
            json.dumps({"format": "warrior_road_life/warriorpack", "version": 1, "files": []}),
            warrior))
    with pytest.raises(WarriorPackageError):
        WarriorPackageManager.import_json(["not", "a", "dict"])
    # Valid packages still import.
    clone = WarriorPackageManager.import_bytes(WarriorPackageManager.export_bytes(warrior))
    assert clone.id != warrior.id


def test_combat_handles_genomes_missing_standard_traits():
    """Bug 6: a valid genome lacking agility/affinity/endurance must not crash combat."""
    partial = {"strength": {"category": TraitCategory.PHYSICAL, "value": 0.6,
                            "mutability": 0.1, "baseline": 0.5}}
    genome = Genome(traits={k: GenomeTrait(name=k, **v) for k, v in partial.items()},
                    seed=1331, generation=0, lineage=[])
    assert genome.validate()
    attacker = Warrior(create_warrior_id("PARTIAL", 1331), genome, WarriorMemory())
    defender = make_warrior("FULL", 1332)
    attacker.position, defender.position = (2, 2), (3, 2)
    engine = CombatEngine(Arena(10, 10), seed=1333)
    result = engine.execute_attack(attacker, defender)
    assert result["success"] and result["damage"] > 0
    # The DODGE action path reads the same traits and must not raise either.
    dodge_event = engine.execute_action(attacker, "DODGE", defender, 1)
    assert dodge_event is not None


def test_expedition_processes_death_loot_once(monkeypatch):
    """Bug 7: handle_death must run at most once per Warrior per expedition."""
    import WORLD.expedition as expedition_mod

    calls = []

    class SpySimulation(Simulation):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            original = self.loot_system.handle_death

            def spy(warrior):
                calls.append(warrior.id)
                return original(warrior)

            self.loot_system.handle_death = spy

        def add_enemy(self, enemy):
            super().add_enemy(enemy)
            # Park an enemy next to the first team Warrior so combat starts at once.
            if self.warriors:
                wx, wy = self.warriors[0].position
                occupied = {w.position for w in self.warriors + self.enemies
                            if w.is_alive and w.id != enemy.id}
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = wx + dx, wy + dy
                    if self.arena.is_walkable(nx, ny) and (nx, ny) not in occupied:
                        enemy.position = (nx, ny)
                        break

    monkeypatch.setattr(expedition_mod, "Simulation", SpySimulation)
    manager = ExpeditionManager(seed=9)
    team = [make_warrior(f"T{i}", 20 + i) for i in range(3)]
    item = Item("Probe Blade", "WEAPON", damage=5.0)
    team[0].inventory_items[item.item_id] = item.to_dict()
    team[0].inventory[item.name] = 1
    team[0].health = 1.0  # Any hit kills; guarantees a death inside the run.
    result = manager.launch(team, "ancient_ruins", steps=10)
    assert result["defeated"], "test setup must produce a death"
    for warrior_id in result["defeated"]:
        assert calls.count(warrior_id) == 1, \
            f"{warrior_id}: handle_death called {calls.count(warrior_id)} times"

def test_health_critical_condition_is_a_derived_alias():
    warrior = make_warrior("CRITICAL", 1401)
    engine = ΔCaptNInterpreter(warrior)
    result = engine.execute(
        "START:\nIF HEALTH_CRITICAL THEN\n    RUN RETREAT\nELSE\n    RUN ATTACK\nEND\n",
        {"health_percent": 20},
    )
    assert result.success, result.error
    assert engine.context.variables["ACTION"] == "retreat"

    safe_engine = ΔCaptNInterpreter(make_warrior("SAFE", 1402))
    safe = safe_engine.execute(
        "START:\nIF HEALTH_CRITICAL THEN\n    RUN RETREAT\nELSE\n    RUN ATTACK\nEND\n",
        {"health_percent": 90},
    )
    assert safe.success, safe.error
    assert safe_engine.context.variables["ACTION"] == "attack"

    # A freshly derived uppercase health value must override a stale raw snapshot.
    mixed = ΔCaptNInterpreter(make_warrior("MIXED_HEALTH", 1403))
    mixed_result = mixed.execute(
        "START:\nIF HEALTH_CRITICAL THEN\n RUN RETREAT\nELSE\n RUN ATTACK\nEND\n",
        {"health_percent": 100, "HEALTH_PERCENT": 10},
    )
    assert mixed_result.success, mixed_result.error
    assert mixed.context.variables["ACTION"] == "retreat"


def test_graphical_studio_create_and_validate_api(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    import main as app_module
    monkeypatch.setattr(app_module, "DATA_FILE", tmp_path / "world.json")
    app_module.sim = None
    app_module.training_pool = []
    app_module.ludus = app_module.Ludus(initial_slots=5)
    client = app_module.app.test_client()
    created = client.post("/api/studio/create", json={
        "name": "VISUAL_TEST", "archetype": "guardian",
        "traits": {"strength": 0.91, "cooperation": 0.88},
        "program": "START:\nRUN OBSERVE\nIF HEALTH_CRITICAL THEN\n RUN RETREAT\nELSE\n RUN BLOCK\nEND\n"
    })
    assert created.status_code == 201, created.get_json()
    payload = created.get_json()
    assert payload["warrior"]["name"] == "VISUAL_TEST"
    assert payload["genome"]["traits"]["strength"]["value"] == 0.91
    warrior_id = payload["warrior"]["id"]
    valid = client.post("/api/studio/validate", json={
        "warrior_id": warrior_id,
        "code": "START:\nRUN OBSERVE\nIF HEALTH_CRITICAL THEN\n RUN RETREAT\nEND\n"
    })
    assert valid.status_code == 200, valid.get_json()
    invalid = client.post("/api/studio/validate", json={
        "warrior_id": warrior_id, "code": "START:\nRUN NOT_A_REAL_COMMAND\n"
    })
    assert invalid.status_code == 400
