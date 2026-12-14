import json
import pytest

from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.memory.memory import WarriorMemory
from CORE.identity.warrior_identity import create_warrior_id
from CORE.warrior import Warrior, ACTIONS
from CORE.ludus import Ludus
from CORE.persistence.world_state import WorldStateStore
from CORE.transfer.warrior_package import WarriorPackageManager, WarriorPackageError
from EVOLUTION.genetics import breed
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from TRAINING.factory import WarriorGenerationFactory
from WORLD.arena.arena import Arena
from WORLD.arena.combat_engine import CombatEngine
from WORLD.expedition import ExpeditionManager
from simulate import Simulation
from EQUIPMENT.inventory.item import Item
from EQUIPMENT.inventory.manager import InventoryManager
from EQUIPMENT.loot.loot_system import LootSystem


def make_warrior(name="TEST", seed=7):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def test_genome_roundtrip_and_mutation():
    warrior = make_warrior()
    assert warrior.genome.validate()
    restored = Genome.from_dict(warrior.genome.to_dict())
    assert restored.validate()
    child = restored.mutate(.25)
    assert child.generation == 1
    assert child.validate()
    assert child.checksum != restored.checksum
    assert child.original_genome == restored.original_genome
    assert child.lineage == restored.lineage
    assert child.version == restored.version + 1


def test_warrior_stats_are_not_overwritten_and_defaults_are_genetic():
    explicit = make_warrior()
    explicit.health = 47
    explicit.max_health = 100
    explicit.__post_init__()
    assert explicit.health == 47
    generated = make_warrior("DEFAULT", 8)
    assert generated.max_health > 0 and generated.health == generated.max_health


def test_neural_decision_returns_valid_action():
    warrior = make_warrior()
    obs = {"enemy_distance": 2, "enemy_health": 30, "own_health": 80, "health_percent": 80,
           "stamina": 50, "mana": 20, "ally_count": 1, "enemy_count": 1, "position_x": 2, "position_y": 3}
    assert warrior.think(obs) in ACTIONS


def test_dcaptn_set_if_else_and_run_action():
    warrior = make_warrior()
    code = '''START:\nCORE:\n    SET identity = "CAPTN"\n    IF enemy_distance <= 1 THEN\n        RUN ATTACK\n    ELSE\n        RUN APPROACH\n    END\n    RUN LEARN'''
    engine = ΔCaptNInterpreter(warrior)
    result = engine.execute(code, {"enemy_distance": 1, "enemy_near": True, "under_attack": False,
                                   "health_percent": 100, "enemy_count": 1})
    assert result.success, result.error
    assert engine.context.variables["identity"] == "CAPTN"
    assert engine.context.variables["ACTION"] == "attack"
    assert warrior.memory.count() == 1


def test_dcaptn_legacy_if_and_unknown_command():
    warrior = make_warrior()
    engine = ΔCaptNInterpreter(warrior)
    result = engine.execute("START:\nIF ENEMY_NEAR\n    RUN ATTACK", {"enemy_near": True})
    assert result.success and engine.context.variables["ACTION"] == "attack"
    bad = engine.execute("RUN THIS_DOES_NOT_EXIST")
    assert not bad.success


def test_dcaptn_jump_resumes_next_execution():
    engine = ΔCaptNInterpreter(make_warrior())
    program = "START:\nCORE:\n    SET count = 1\nLOOP:\n    SET count = count + 1\n    JUMP LOOP"
    first = engine.execute(program)
    assert first.success and first.data["resume_label"] == "LOOP"
    second = engine.execute(program)
    assert second.success and engine.context.variables["count"] == 3


def test_simulation_uses_dcaptn_for_both_sides():
    sim = Simulation(seed=2)
    a = sim.create_warrior("A", 11, "tactician")
    b = sim.create_enemy("B", 12, "guardian")
    sim.add_warrior(a); sim.add_enemy(b)
    assert a.id in sim.interpreters and b.id in sim.interpreters
    for _ in range(12): sim.run_step()
    assert sim.step == 12
    assert len(sim.decisions_log) >= 12
    assert all("action" in row for row in sim.decisions_log)


def test_generation_factory_creates_diverse_unique_warriors():
    population = WarriorGenerationFactory(42).generate(40, "mixed")
    assert len(population) == 40
    assert len({w.id for w in population}) == 40
    assert len({w.provenance["archetype"] for w in population}) > 1
    assert all(w.genome.validate() and w.behavior_program for w in population)


def test_warriorpack_roundtrip_and_checksum_rejection():
    warrior = make_warrior()
    warrior.behavior_program = "START:\nRUN OBSERVE"
    package = WarriorPackageManager.export_bytes(warrior)
    clone = WarriorPackageManager.import_bytes(package)
    assert clone.id != warrior.id
    assert clone.provenance["imported_from"] == warrior.id
    assert clone.identity.lineage == warrior.identity.lineage
    assert clone.genome.validate()
    corrupted = bytearray(package); corrupted[-10] ^= 0x01
    with pytest.raises(WarriorPackageError): WarriorPackageManager.import_bytes(bytes(corrupted))


def test_ludus_slots_expand_and_prevent_duplicate():
    ludus = Ludus(1)
    warrior = make_warrior()
    assert ludus.add(warrior) == 1
    with pytest.raises(OverflowError): ludus.add(make_warrior("OTHER", 8))
    ludus.expand(2)
    other = make_warrior("OTHER", 8)
    assert ludus.add(other) == 2
    with pytest.raises(ValueError): ludus.add(warrior)


def test_breeding_preserves_parent_lineage():
    a, b = make_warrior("PARENT_A", 1), make_warrior("PARENT_B", 2)
    child = breed(a, b, "CHILD", seed=3)
    assert child.genome.generation == 1
    assert child.genome.lineage == [a.id, b.id]
    assert list(child.identity.lineage) == [a.id, b.id]
    assert child.provenance["parents"] == [a.id, b.id]
    assert child.genome.validate()


def test_expedition_requires_three_to_five_and_runs_shared_brains():
    manager = ExpeditionManager(seed=9)
    team = [make_warrior(f"TEAM_{i}", i + 20) for i in range(3)]
    result = manager.launch(team, "ancient_ruins", steps=3)
    assert result["mission"] == "ancient_ruins"
    assert result["steps"] <= 3
    assert all(w.statistics.get("expeditions") for w in team)
    with pytest.raises(ValueError): manager.launch(team[:2], "ancient_ruins")


def test_inventory_equipment_slots_are_per_warrior():
    manager = InventoryManager()
    a, b = make_warrior("A", 101), make_warrior("B", 102)
    item_a = Item("Sword A", "WEAPON", current_owner_id=a.id)
    item_b = Item("Sword B", "WEAPON", current_owner_id=b.id)
    manager.register_item(item_a); manager.register_item(item_b)
    assert manager.equip_item(a.id, item_a.item_id, "MAIN_HAND")
    assert manager.equip_item(b.id, item_b.item_id, "MAIN_HAND")
    assert manager.get_equipped_items(a.id)["MAIN_HAND"].name == "Sword A"
    assert manager.get_equipped_items(b.id)["MAIN_HAND"].name == "Sword B"


def test_arena_handles_small_maps_and_combat_range():
    arena = Arena(8, 8)
    engine = CombatEngine(arena, seed=1)
    a, b = make_warrior("A", 301), make_warrior("B", 302)
    a.position, b.position = (2, 2), (3, 2)
    result = engine.execute_attack(a, b)
    assert result["success"] and result["damage"] > 0


def test_world_state_persists_simulation_ludus_and_training_pool(tmp_path):
    sim = Simulation(seed=401)
    a = sim.create_warrior("PERSIST_A", 401, "adaptive")
    b = sim.create_enemy("PERSIST_B", 402, "guardian")
    sim.add_warrior(a); sim.add_enemy(b)
    a.remember(__import__("CORE.memory.memory", fromlist=["MemoryType"]).MemoryType.LEARNING, "persist me")
    ludus = Ludus(4); ludus.add(a, 1)
    pool = [b, make_warrior("UNACTIVE_POOL", 403)]
    sim.step = 12; sim.generation = 3
    path = tmp_path / "world.json"
    WorldStateStore.save(path, sim, ludus, pool)
    restored_sim, restored_ludus, restored_pool = WorldStateStore.load(path)
    assert restored_sim.step == 12 and restored_sim.generation == 3
    assert restored_ludus.get(1).id == a.id
    assert len(restored_pool) == 2
    assert restored_sim.warriors[0].memory.count() == 1
    assert restored_sim.warriors[0].genome.validate()


def test_loot_award_persists_item_metadata():
    warrior = make_warrior("LOOT", 501)
    loot = LootSystem(seed=502)
    item = loot.award(warrior)
    assert item is not None
    assert item.item_id in warrior.inventory_items
    assert warrior.inventory[item.name] == 1
    restored = Warrior.from_dict(warrior.to_dict())
    assert item.item_id in restored.inventory_items


def test_legacy_flat_warrior_json_import():
    warrior = make_warrior("LEGACY", 601)
    flat = {
        "format": "warrior_road_life/warrior", "version": 1,
        "identity": warrior.identity.to_dict(), "genome": warrior.genome.to_dict(),
        "memory": warrior.memory.to_dict(), "stats": {"wins": 2},
        "lineage": [],
    }
    imported = WarriorPackageManager.import_json(flat)
    assert imported.id != warrior.id
    assert imported.provenance["imported_from"] == warrior.id


def test_all_shipped_warrior_templates_execute():
    from pathlib import Path
    template_dir = Path(__file__).resolve().parents[1] / "TEMPLATES"
    for path in list(template_dir.glob("*.warrior")) + list((template_dir / ".." / "INTERPRETER" / "script").glob("*.warrior")):
        warrior = make_warrior(path.stem.upper(), 700 + len(path.name))
        result = ΔCaptNInterpreter(warrior).execute(path.read_text(), {
            "enemy_distance": 2, "enemy_health": 70, "own_health": 100, "health_percent": 100,
            "stamina": 100, "mana": 50, "enemy_near": True, "under_attack": False,
            "weapon_available": True, "enemy_count": 1, "ally_count": 0,
        })
        assert result.success, f"{path.name}: {result.error}"


def test_simulation_equipment_bonus_changes_combat_damage():
    sim = Simulation(seed=801)
    attacker = sim.create_warrior("EQUIPPED", 801, "berserker")
    defender = sim.create_enemy("TARGET", 802, "guardian")
    sim.add_warrior(attacker); sim.add_enemy(defender)
    item = Item("Training Blade", "WEAPON", damage=25.0, current_owner_id=attacker.id)
    attacker.inventory_items[item.item_id] = item.to_dict()
    attacker.inventory[item.name] = 1
    sim._register_warrior_items(attacker)
    assert sim.equip_item(attacker, item.item_id, "MAIN_HAND")
    assert attacker.equipment_bonus("damage") == 25.0
    assert sim.unequip_item(attacker, "MAIN_HAND")
    assert attacker.equipment_bonus("damage") == 0.0


def test_death_loot_drop_removes_equipped_item_from_warrior():
    warrior = make_warrior("DROPPER", 901)
    manager = InventoryManager()
    loot = LootSystem(manager, {"loot_on": True, "death_drop_pct": 1.0}, seed=902)
    item = Item("Drop Sword", "WEAPON")
    loot.award(warrior, item)
    warrior.equipment["MAIN_HAND"] = item.item_id
    assert item.item_id in warrior.inventory_items
    dropped = loot.handle_death(warrior)
    assert dropped == [item.item_id]
    assert item.item_id not in warrior.inventory_items
    assert "MAIN_HAND" not in warrior.equipment


def test_neural_decide_instruction_uses_warrior_network():
    warrior = make_warrior("NEURAL", 1001)
    warrior.think = lambda observations: "magic"
    engine = ΔCaptNInterpreter(warrior)
    result = engine.execute("RUN NEURAL_DECIDE", {"enemy_distance": 2})
    assert result.success
    assert engine.context.variables["ACTION"] == "magic"


def test_public_command_reference_matches_registered_runtime():
    from INTERPRETER.command_reference import COMMANDS
    syntax = {"START", "SET", "RUN", "CHECK", "IF", "ELSE", "END", "REPEAT", "JUMP"}
    assert set(COMMANDS) - syntax == set(ΔCaptNInterpreter()._ops)


def test_adversarial_and_evolutionary_population_modes():
    factory = WarriorGenerationFactory(1002)
    target = make_warrior("TARGET", 1003)
    adversaries = factory.generate(6, mode="adversarial", target=target)
    assert len(adversaries) == 6
    assert all(w.provenance["adversarial_target"] == target.id for w in adversaries)
    parent_a, parent_b = make_warrior("A", 1004), make_warrior("B", 1005)
    descendants = factory.generate(5, mode="evolutionary", parents=[parent_a, parent_b])
    assert len(descendants) == 5
    assert all(len(w.genome.lineage) == 2 and w.genome.validate() for w in descendants)


def test_cloned_warrior_gets_independent_owned_equipment():
    original = make_warrior("ITEM_OWNER", 1101)
    item = Item("Bound Blade", "WEAPON", damage=7, current_owner_id=original.id)
    original.inventory_items[item.item_id] = item.to_dict()
    original.inventory[item.name] = 1
    original.equipment["MAIN_HAND"] = item.item_id
    clone = WarriorPackageManager.import_bytes(WarriorPackageManager.export_bytes(original))
    clone_item_id = next(iter(clone.inventory_items))
    assert clone_item_id != item.item_id
    assert clone.inventory_items[clone_item_id]["current_owner_id"] == clone.id
    assert clone.equipment["MAIN_HAND"] == clone_item_id
    sim = Simulation(seed=1102)
    sim.add_warrior(original); sim.add_warrior(clone)
    assert sim.equip_item(clone, clone_item_id, "MAIN_HAND")
    assert sim.inventory_manager.world_items[item.item_id].current_owner_id == original.id
    assert sim.inventory_manager.world_items[clone_item_id].current_owner_id == clone.id


def test_specialist_population_reseals_mutated_genomes():
    population = WarriorGenerationFactory(1201).generate(12, mode="specialist")
    assert all(w.genome.validate() for w in population)


def test_dcaptn_repeat_check_and_false_branch():
    engine = ΔCaptNInterpreter(make_warrior("CONTROL", 1301))
    program = """START:
SET counter = 0
REPEAT 3
    SET counter = counter + 1
CHECK counter == 3
IF enemy_distance <= 1 THEN
    RUN ATTACK
ELSE
    RUN APPROACH
END
"""
    result = engine.execute(program, {"enemy_distance": 5})
    assert result.success, result.error
    assert engine.context.variables["counter"] == 3
    assert engine.context.variables["CHECK_RESULT"] is True
    assert engine.context.variables["ACTION"] == "approach"
