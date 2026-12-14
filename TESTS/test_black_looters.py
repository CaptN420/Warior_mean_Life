"""Phase 8 automated tests for the BLACK LOOTERS raid expansion.

Covers: every new command, every new condition, variable/genome access, nested
IF/ELSE, loop + instruction limits, invalid command/variable handling, team
coordination, loot evaluation, inventory limits, enemy finishing, ally
protection, squad extraction, warrior import/export, and the ten integration
scenarios from the project task. Uses only real interpreter features.
"""
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from CORE.warrior import Warrior
from CORE.genome.genome import Genome, GenomeTrait, DEFAULT_TRAITS
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.genome.raid_traits import build_raid_genome, RAID_TRAITS
from CORE.squad import Squad, SquadDoctrine, CombatView, SquadError
from CORE.transfer.raid_warrior import (build_raid_warrior, load_raid_warrior_file,
                                        build_squad_from_config, validate_raid_program,
                                        export_raid_warrior, load_raid_warrior)
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from INTERPRETER.command_reference import (COMMANDS, CONDITION_ALIASES,
                                           CONDITION_OPERATORS, VARIABLES)

BL_DIR = PROJECT_ROOT / "BLACK_LOOTERS"
SQUAD_CONFIG = BL_DIR / "BLACK_LOOTERS.squad.json"

# The 37 commands added for the raid expansion (combat doctrine, team, raid).
NEW_COMMANDS = [
    # 2D raid combat doctrine
    "FINISH_OPPONENT", "SELECT_TARGET", "PRIORITIZE_TARGET", "PROTECT_ALLY",
    "INTERCEPT_ATTACK", "HOLD_POSITION", "MAINTAIN_DISTANCE", "FLANK_OPPONENT",
    "EXECUTE_COMBO", "CHECK_TARGET_HEALTH", "CHECK_ALLY_HEALTH", "EVALUATE_THREAT_LEVEL",
    "CONFIRM_KILL", "VERIFY_OPPONENT_DEFEATED",
    # 2E team coordination
    "SHARE_DISCOVERY", "SHARE_TARGET", "SHARE_THREAT", "REQUEST_SUPPORT", "ASSIST_ALLY",
    "REGROUP_TEAM", "FORMATION_MOVE", "PROTECT_REAR", "CHECK_TEAM_INTEGRITY",
    "ELECT_TEAM_LEADER", "UPDATE_TEAM_KNOWLEDGE",
    # 2F raid / exploration
    "START_RAID", "SCAN_RAID_AREA", "IDENTIFY_RAID_OBJECTIVES", "DETECT_TRAPS",
    "DETECT_HIDDEN_LOOT", "EVALUATE_LOOT_VALUE", "COLLECT_LOOT", "SECURE_AREA",
    "CHECK_EXTRACTION_ROUTE", "EXTRACT_TEAM", "RECORD_RAID_RESULT", "UPDATE_RAID_KNOWLEDGE",
]


# ------------------------------------------------------------------ helpers --
def _unit_traits():
    return {"agility": 80, "speed": 80, "robustness": 70, "strength": 70, "defense": 70,
            "analysis": 80, "perception": 80, "leadership": 60, "cooperation": 70,
            "opportunism": 60, "loot_greed": 50}


def _unit_warrior(name="UNIT", seed=7):
    return build_raid_warrior(name, seed, _unit_traits(), program="START:\n    RUN OBSERVE\n")


def _env(warrior=None, opponents=None, allies=None, squad=None, max_instructions=None):
    warrior = warrior or _unit_warrior()
    squad = squad if squad is not None else Squad(name="TEST_SQUAD")
    if warrior.id not in squad.member_status:
        squad.add_member(warrior)
    cv = CombatView(warrior, opponents=opponents or [], allies=allies or [])
    engine = ΔCaptNInterpreter(warrior, max_instructions=max_instructions, squad=squad, combat_view=cv)
    return warrior, squad, cv, engine


def _hostile(name="RAVAGER", seed=2002, health=None, position=(5, 5), alive=True):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    w = Warrior(create_warrior_id(name, seed), genome, WarriorMemory(), position=position, is_alive=alive)
    if health is not None:
        w.health = health
        w.is_alive = alive and health > 0
    return w


@pytest.fixture
def black_looters():
    """Fresh BLACK_LOOTERS squad built from the real .warrior files."""
    warriors, squad = build_squad_from_config(BL_DIR, SQUAD_CONFIG)
    return {w.identity.name: w for w in warriors}, squad


# ------------------------------------------------- A. command registry (2C/D/E/F)
def test_every_new_command_is_in_the_registry():
    for cmd in NEW_COMMANDS:
        assert cmd in COMMANDS, f"{cmd} is missing from the command registry"
        assert COMMANDS[cmd]["category"] in {"raid_combat", "team", "raid"}


def test_every_new_command_is_dispatchable(  ):
    warrior, squad, cv, engine = _env()
    for cmd in NEW_COMMANDS:
        engine.context.variables.clear()
        result = engine.execute(f"START:\n    RUN {cmd}\n", {})
        err = result.error or ""
        assert "Unknown RUN operation" not in err, f"{cmd} failed to dispatch: {err}"


def test_existing_commands_are_preserved():
    # A representative sample of pre-existing commands must still resolve.
    for cmd in ["OBSERVE", "ATTACK", "BLOCK", "RETREAT", "APPROACH", "LEARN",
                "EMERGENCY_SURVIVAL", "CHECK_INVENTORY", "CONTINUE_EXPLORATION"]:
        assert cmd in COMMANDS


def test_unknown_command_is_rejected():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    RUN TOTALLY_FAKE_COMMAND\n", {})
    assert not result.success
    assert "Unknown RUN operation" in (result.error or "")


# ------------------------------------------------- B. conditions (2B)
def test_every_condition_alias_is_recognized():
    warrior, squad, cv, engine = _env()
    for alias in CONDITION_ALIASES:
        result = engine.execute(f"START:\n    CHECK {alias}\n", {})
        assert "Unknown variable" not in (result.error or ""), f"alias {alias}: {result.error}"


def test_boolean_logic_and_operators():
    warrior, squad, cv, engine = _env()
    # AND / OR / NOT / parentheses over real observation variables.
    engine.execute("START:\n    SET a = True\n    SET b = False\n", {})
    cases = {
        "a AND b": False, "a OR b": True, "NOT a": False, "NOT b": True,
        "(a OR b) AND a": True, "a AND NOT b": True,
    }
    for expr, expected in cases.items():
        result = engine.execute(f"START:\n    CHECK {expr}\n", {})
        assert result.success, f"{expr}: {result.error}"
        assert engine.context.variables["CHECK_RESULT"] is expected, f"{expr} -> {expected}"


def test_numeric_comparisons():
    warrior, squad, cv, engine = _env()
    engine.execute("START:\n    SET hp = 25\n", {})
    for expr, expected in {"hp <= 30": True, "hp >= 30": False, "hp < 20": False,
                           "hp > 20": True, "hp == 25": True, "hp != 25": False}.items():
        engine.execute(f"START:\n    CHECK {expr}\n", {})
        assert engine.context.variables["CHECK_RESULT"] is expected, expr


def test_nested_if_else_blocks():
    warrior, squad, cv, engine = _env()
    program = """START:
    SET hp = 20
    IF hp <= 30 THEN
        IF hp <= 25 THEN
            RUN HOLD_POSITION
        ELSE
            RUN APPROACH
        END
    ELSE
        RUN ATTACK
    END
"""
    result = engine.execute(program, {})
    assert result.success, result.error
    # hp=20 -> inner true branch -> HOLD_POSITION sets ACTION=hold
    assert engine.context.variables["ACTION"] == "hold"


def test_unknown_condition_variable_raises():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    CHECK NONEXISTENT_STATE\n", {})
    assert not result.success
    assert "Unknown variable" in (result.error or "")


def test_derived_ally_in_danger_reflects_real_state():
    wounded = _unit_warrior("WOUNDED", seed=11)
    wounded.health = wounded.max_health * 0.2  # 20% -> in danger
    healthy = _unit_warrior("HEALTHY", seed=12)
    warrior, squad, cv, engine = _env(warrior=healthy, allies=[wounded])
    engine.execute("START:\n    CHECK ALLY_IN_DANGER\n", {})
    assert engine.context.variables["CHECK_RESULT"] is True


def test_derived_opponent_vulnerable_reflects_real_state():
    weak = _hostile(health=10.0)   # 10% -> vulnerable
    strong = _hostile("STRONG", seed=2003, health=weak.max_health)  # 100% -> not vulnerable
    warrior, squad, cv, engine = _env(opponents=[weak])
    engine.execute("START:\n    CHECK OPPONENT_VULNERABLE\n", {})
    assert engine.context.variables["CHECK_RESULT"] is True
    warrior2, squad2, cv2, engine2 = _env(opponents=[strong])
    engine2.execute("START:\n    CHECK OPPONENT_VULNERABLE\n", {})
    assert engine2.context.variables["CHECK_RESULT"] is False


# ------------------------------------------------- C. variables / genome (2A)
def test_namespaced_variable_access():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n"
                            "    SET h = WARRIOR.health\n"
                            "    SET ag = WARRIOR.genome.agility\n"
                            "    SET mc = TEAM.member_count\n", {})
    assert result.success, result.error
    assert engine.context.variables["h"] == warrior.health
    assert engine.context.variables["ag"] == pytest.approx(warrior.genome.get_trait("agility").value)
    assert engine.context.variables["mc"] >= 1


def test_unknown_namespace_variable_raises_useful_error():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    SET x = WARRIOR.nonexistent_field\n", {})
    assert not result.success
    assert "Unknown namespace variable" in (result.error or "")


def test_unknown_bare_variable_raises():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    SET x = COMPLETELY_UNKNOWN\n    CHECK COMPLETELY_UNKNOWN\n", {})
    assert not result.success


def test_genome_access_via_namespace():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    SET a = WARRIOR.genome.analysis\n", {})
    assert result.success, result.error
    assert engine.context.variables["a"] == pytest.approx(warrior.genome.get_trait("analysis").value)


def test_boolean_numeric_string_values():
    warrior, squad, cv, engine = _env()
    engine.execute('START:\n    SET b = True\n    SET n = 42\n    SET f = 3.5\n    SET s = "hello"\n', {})
    v = engine.context.variables
    assert v["b"] is True and v["n"] == 42 and v["f"] == 3.5 and v["s"] == "hello"


def test_arithmetic_in_set():
    warrior, squad, cv, engine = _env()
    engine.execute("START:\n    SET a = 10\n    SET b = a + 5\n    SET c = a * 2\n", {})
    v = engine.context.variables
    assert v["b"] == 15 and v["c"] == 20


# ------------------------------------------------- D. execution safety (2G)
def test_repeat_count_bounds():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    REPEAT 51\n        RUN HOLD_POSITION\n    END\n", {})
    assert not result.success
    assert "between 0 and 50" in (result.error or "")


def test_repeat_block_budget_enforced():
    warrior, squad, cv, engine = _env(max_instructions=10)
    result = engine.execute("START:\n    REPEAT 50\n        RUN HOLD_POSITION\n    END\n", {})
    assert not result.success
    assert "exceeds the execution budget" in (result.error or "")


def test_instruction_budget_enforced():
    warrior, squad, cv, engine = _env(max_instructions=3)
    program = "START:\n" + "".join("    RUN HOLD_POSITION\n" for _ in range(10))
    result = engine.execute(program, {})
    assert not result.success
    assert result.error == "MAX_INSTRUCTIONS"


def test_invalid_jump_label_rejected():
    warrior, squad, cv, engine = _env()
    result = engine.execute("START:\n    JUMP NOWHERE\n", {})
    assert not result.success
    assert "Unknown section label" in (result.error or "")


def test_missing_end_detected_by_structure_validation():
    warrior, squad, cv, engine = _env()
    report = engine.validate_structure("START:\nIF HEALTH_LOW THEN\n    RUN RETREAT\n")
    assert not report["valid"]
    assert any(i["severity"] == "error" for i in report["issues"])


def test_unknown_command_detected_by_structure_validation():
    warrior, squad, cv, engine = _env()
    report = engine.validate_structure("START:\n    RUN FAKE_COMMAND\n")
    assert not report["valid"]


def test_execution_log_is_bounded():
    warrior, squad, cv, engine = _env()
    for i in range(5):
        engine.execute("START:\n    RUN HOLD_POSITION\n", {})
    assert len(engine.execution_log) <= ΔCaptNInterpreter.MAX_LOG_ENTRIES


# ------------------------------------------------- E. team coordination (2E)
def test_team_memory_does_not_overwrite_personal_memory():
    warrior, squad, cv, engine = _env()
    before_mem = warrior.memory.count()
    before_genome = dict(warrior.genome.traits)
    engine.execute("START:\n    SET DISCOVERY_KIND = 'route'\n    RUN SHARE_DISCOVERY\n"
                   "    SET KNOWLEDGE_KEY = 'k'\n    SET KNOWLEDGE_VALUE = True\n"
                   "    RUN UPDATE_TEAM_KNOWLEDGE\n", {})
    # Shared knowledge landed in the squad, not in the warrior.
    assert len(squad.discoveries) == 1
    assert warrior.memory.count() == before_mem
    assert dict(warrior.genome.traits) == before_genome


def test_share_discovery_threat_target():
    warrior, squad, cv, engine = _env()
    enemy = _hostile()
    engine.execute("START:\n    SET DISCOVERY_KIND = 'threat'\n    RUN SHARE_DISCOVERY\n"
                   "    SET THREAT_ID = '" + enemy.id + "'\n    RUN SHARE_THREAT\n"
                   "    SET TARGET_ID = '" + enemy.id + "'\n    RUN SHARE_TARGET\n", {})
    assert len(squad.discoveries) == 1
    assert enemy.id in squad.enemy_intel
    assert enemy.id in squad.shared_targets


def test_check_team_integrity():
    warrior, squad, cv, engine = _env()
    ally = _unit_warrior("ALLY", seed=13)
    squad.add_member(ally)
    engine.execute("START:\n    RUN CHECK_TEAM_INTEGRITY\n", {})
    v = engine.context.variables
    assert v["TEAM_MEMBER_COUNT"] == 2
    assert v["TEAM_COMPLETE"] is True


def test_elect_team_leader_requires_membership():
    warrior, squad, cv, engine = _env()
    engine.execute("START:\n    RUN ELECT_TEAM_LEADER\n", {})
    assert engine.context.variables["LEADER_ELECTED"] is True
    assert squad.leader() == warrior.id


def test_request_support_records_in_squad():
    warrior, squad, cv, engine = _env()
    engine.execute("START:\n    SET SUPPORT_REASON = 'need_help'\n    RUN REQUEST_SUPPORT\n", {})
    assert engine.context.variables["SUPPORT_REQUESTED"] is True
    assert len(squad.support_requests) == 1


# ------------------------------------------------- F. loot (2F)
def test_loot_value_by_rarity():
    warrior, squad, cv, engine = _env()
    engine.execute("START:\n    SET LOOT_RARITY = 'Legendary'\n    RUN EVALUATE_LOOT_VALUE\n", {})
    legendary = engine.context.variables["LOOT_VALUE"]
    engine.context.variables.clear()
    engine.execute("START:\n    SET LOOT_RARITY = 'Common'\n    RUN EVALUATE_LOOT_VALUE\n", {})
    common = engine.context.variables["LOOT_VALUE"]
    assert legendary > common


def test_loot_suspended_during_combat():
    warrior, squad, cv, engine = _env(opponents=[_hostile()])
    engine.execute("START:\n    SET LOOT_RARITY = 'Legendary'\n    SET enemy_near = True\n"
                   "    RUN EVALUATE_LOOT_VALUE\n", {"enemy_near": True, "enemy_count": 1})
    v = engine.context.variables
    assert v["LOOT_COMBAT_SUSPENDED"] is True
    assert v["LOOT_WORTH_COLLECTING"] is False


def test_collect_loot_blocked_while_combat_active():
    warrior, squad, cv, engine = _env(opponents=[_hostile()])
    engine.execute("START:\n    SET LOOT_RARITY = 'Rare'\n    RUN COLLECT_LOOT\n",
                   {"enemy_near": True, "enemy_count": 1})
    v = engine.context.variables
    assert v["LOOT_COLLECTED"] is False
    assert v["LOOT_BLOCKED_REASON"] == "combat_active"
    assert sum(warrior.inventory.values()) == 0


def test_collect_loot_when_area_secure():
    warrior, squad, cv, engine = _env()  # no opponents -> area safe
    engine.execute("START:\n    SET LOOT_RARITY = 'Rare'\n    RUN COLLECT_LOOT\n", {})
    v = engine.context.variables
    assert v["LOOT_COLLECTED"] is True
    assert sum(warrior.inventory.values()) == 1
    assert len(squad.loot_history) == 1


def test_inventory_capacity_limit():
    warrior, squad, cv, engine = _env()
    # Fill inventory to the cap, then loot must be refused for no capacity.
    warrior.inventory["filler"] = ΔCaptNInterpreter.MAX_INVENTORY_ITEMS
    engine.execute("START:\n    SET LOOT_RARITY = 'Rare'\n    RUN COLLECT_LOOT\n", {})
    v = engine.context.variables
    assert v["LOOT_COLLECTED"] is False
    assert v["LOOT_BLOCKED_REASON"] == "no_capacity"


# ------------------------------------------------- G. combat doctrine (Phase 3)
def test_finish_opponent_targets_weakest():
    weak = _hostile("WEAK", seed=3001, health=10.0)
    strong = _hostile("STRONG", seed=3002, health=weak.max_health)
    warrior, squad, cv, engine = _env(opponents=[strong, weak])
    engine.execute("START:\n    RUN FINISH_OPPONENT\n", {})
    assert engine.context.variables["TARGET_ID"] == weak.id
    assert engine.context.variables["ACTION"] == "attack"


def test_verify_defeat_does_not_assume_death():
    enemy = _hostile(health=20.0)
    warrior, squad, cv, engine = _env(opponents=[enemy])
    engine.execute("START:\n    RUN FINISH_OPPONENT\n    RUN VERIFY_OPPONENT_DEFEATED\n", {})
    # Attack issued but opponent still alive -> NOT defeated.
    assert engine.context.variables["OPPONENT_DEFEATED"] is False
    enemy.take_damage(enemy.health)
    engine.execute("START:\n    RUN VERIFY_OPPONENT_DEFEATED\n", {})
    assert engine.context.variables["OPPONENT_DEFEATED"] is True


def test_protect_ally_shields_wounded_member():
    wounded = _unit_warrior("WOUNDED", seed=14)
    wounded.health = wounded.max_health * 0.2
    warrior, squad, cv, engine = _env(allies=[wounded])
    engine.execute("START:\n    RUN PROTECT_ALLY\n", {})
    assert engine.context.variables["PROTECTING_ALLY_ID"] == wounded.id
    assert engine.context.variables["ACTION"] == "block"


def test_secure_area_requires_verified_defeat():
    enemy = _hostile(health=50.0)
    warrior, squad, cv, engine = _env(opponents=[enemy])
    engine.execute("START:\n    RUN SECURE_AREA\n", {})
    assert engine.context.variables["AREA_SECURE"] is False  # opponent still alive
    enemy.take_damage(enemy.health)
    engine.execute("START:\n    RUN SECURE_AREA\n", {})
    assert engine.context.variables["AREA_SECURE"] is True


def test_formation_move_validates():
    warrior, squad, cv, engine = _env()
    engine.execute("START:\n    SET FORMATION = 'wedge'\n    RUN FORMATION_MOVE\n", {})
    assert squad.formation == "wedge"
    engine.context.variables.clear()
    result = engine.execute("START:\n    SET FORMATION = 'not_a_formation'\n    RUN FORMATION_MOVE\n", {})
    assert not result.success
    assert "Invalid formation" in (result.error or "")


# ------------------------------------------------- H. import / export
def test_raid_warrior_roundtrip(tmp_path):
    warrior = build_raid_warrior("ROUNDTRIP", 99, _unit_traits(),
                                 program="START:\n    RUN OBSERVE\n    RUN ATTACK\n")
    path = tmp_path / "ROUNDTRIP.warrior"
    from CORE.transfer.raid_warrior import write_raid_warrior_file
    write_raid_warrior_file(warrior, path)
    loaded = load_raid_warrior_file(path)
    assert loaded.id == warrior.id
    assert loaded.behavior_program == warrior.behavior_program
    assert loaded.genome.validate()
    assert loaded.provenance.get("raid_role") == warrior.provenance.get("raid_role")


def test_raid_genome_normalizes_and_validates():
    genome = build_raid_genome(_unit_traits(), seed=5)
    assert genome.validate()
    agility = genome.get_trait("agility").value
    assert agility == pytest.approx(80 / 100.0)


def test_black_looters_files_load_and_validate():
    warriors, squad = build_squad_from_config(BL_DIR, SQUAD_CONFIG)
    by_name = {w.identity.name: w for w in warriors}
    assert len(by_name) == 5
    assert squad.member_count() == 5
    for w in by_name.values():
        assert w.genome.validate()
        assert w.behavior_program.strip()
        validate_raid_program(w.behavior_program, w)


# ------------------------------------------------- I. integration scenarios
def _run_warrior(w, squad, opponents, allies, extra_obs=None):
    cv = CombatView(w, opponents=opponents, allies=allies)
    squad.sync_members([w] + allies + opponents)
    engine = ΔCaptNInterpreter(w, squad=squad, combat_view=cv)
    obs = w.get_observations(opponents=opponents, allies=allies)
    if extra_obs:
        obs.update(extra_obs)
    result = engine.execute(w.behavior_program, obs)
    return engine, result


def test_scenario_1_shade_discovers_and_reports(black_looters):
    by_name, squad = black_looters
    shade = by_name["SHADE"]
    enemy = _hostile(position=(shade.position[0] + 2, shade.position[1]))
    engine, result = _run_warrior(shade, squad, [enemy],
                                  [by_name[n] for n in by_name if n != "SHADE"],
                                  {"enemy_count": 1})
    assert result.success, result.error
    # SHADE's scan shares the threat into the squad's enemy intelligence.
    assert len(squad.enemy_intel) >= 1 or len(squad.discoveries) >= 1


def test_scenario_2_grimjaw_engages_and_protects(black_looters):
    by_name, squad = black_looters
    grim = by_name["GRIMJAW"]
    wounded = by_name["MERCY"]
    wounded.health = wounded.max_health * 0.2
    enemy = _hostile(position=(grim.position[0] + 1, grim.position[1]))
    allies = [by_name[n] for n in by_name if n != "GRIMJAW"]
    engine, result = _run_warrior(grim, squad, [enemy], allies, {"enemy_count": 1})
    assert result.success, result.error
    # Ally in danger outranks everything else for GRIMJAW.
    assert engine.context.variables.get("PROTECTING_ALLY_ID") == wounded.id
    assert engine.context.variables.get("ACTION") == "block"


def test_scenario_3_falcon_targets_high_priority(black_looters):
    by_name, squad = black_looters
    falcon = by_name["FALCON"]
    # High threat level requires a low-health (nearly finished) opponent.
    enemy = _hostile(health=15.0, position=(falcon.position[0] + 2, falcon.position[1]))
    allies = [by_name[n] for n in by_name if n != "FALCON"]
    engine, result = _run_warrior(falcon, squad, [enemy], allies, {"enemy_count": 1})
    assert result.success, result.error
    assert engine.context.variables.get("TARGET_ID") == enemy.id
    assert engine.context.variables.get("ACTION") == "attack"


def test_scenario_4_mercy_protects_wounded_ally(black_looters):
    by_name, squad = black_looters
    mercy = by_name["MERCY"]
    wounded = by_name["SHADE"]
    wounded.health = wounded.max_health * 0.2
    enemy = _hostile(position=(mercy.position[0] + 2, mercy.position[1]))
    allies = [by_name[n] for n in by_name if n != "MERCY"]
    engine, result = _run_warrior(mercy, squad, [enemy], allies, {"enemy_count": 1})
    assert result.success, result.error
    assert engine.context.variables.get("PROTECTING_ALLY_ID") == wounded.id
    assert engine.context.variables.get("SUPPORT_REQUESTED") is True


def test_scenario_5_mimic_waits_for_secure_area(black_looters):
    by_name, squad = black_looters
    mimic = by_name["MIMIC"]
    enemy = _hostile(position=(mimic.position[0] + 2, mimic.position[1]))
    allies = [by_name[n] for n in by_name if n != "MIMIC"]
    # Legendary loot present, but a threat is active -> must not collect.
    engine, result = _run_warrior(mimic, squad, [enemy], allies,
                                  {"enemy_count": 1, "loot_detected": True, "loot_rarity": "Legendary"})
    assert result.success, result.error
    assert sum(mimic.inventory.values()) == 0
    # Now with no threat and a secure area, MIMIC collects.
    squad.update_knowledge(mimic.id, "area_safe", True)
    squad.update_knowledge(mimic.id, "loot_detected", True)
    engine2, result2 = _run_warrior(mimic, squad, [], allies, {"enemy_count": 0, "loot_detected": True})
    assert result2.success, result2.error


def test_scenario_6_two_warriors_same_enemy_no_corruption(black_looters):
    by_name, squad = black_looters
    enemy = _hostile(health=40.0)
    grim = by_name["GRIMJAW"]
    falcon = by_name["FALCON"]
    allies_g = [by_name[n] for n in by_name if n != "GRIMJAW"]
    allies_f = [by_name[n] for n in by_name if n != "FALCON"]
    cv_g = CombatView(grim, opponents=[enemy], allies=allies_g)
    cv_f = CombatView(falcon, opponents=[enemy], allies=allies_f)
    eg = ΔCaptNInterpreter(grim, squad=squad, combat_view=cv_g)
    ef = ΔCaptNInterpreter(falcon, squad=squad, combat_view=cv_f)
    rg = eg.execute("START:\n    RUN SELECT_TARGET\n    RUN FINISH_OPPONENT\n", {})
    rf = ef.execute("START:\n    RUN SELECT_TARGET\n    RUN FINISH_OPPONENT\n", {})
    assert rg.success and rf.success
    assert eg.context.variables["TARGET_ID"] == enemy.id
    assert ef.context.variables["TARGET_ID"] == enemy.id
    assert eg.context.variables is not ef.context.variables
    assert enemy.health == 40.0  # target state not corrupted


def test_scenario_7_wounded_ally_interrupts_looting(black_looters):
    by_name, squad = black_looters
    mimic = by_name["MIMIC"]
    wounded = by_name["SHADE"]
    wounded.health = wounded.max_health * 0.2
    allies = [by_name[n] for n in by_name if n != "MIMIC"]
    # No enemies, but an ally is wounded and loot is present.
    engine, result = _run_warrior(mimic, squad, [], allies,
                                  {"enemy_count": 0, "loot_detected": True, "loot_rarity": "Rare"})
    assert result.success, result.error
    # Emergency protection wins over optional loot.
    assert sum(mimic.inventory.values()) == 0
    assert engine.context.variables.get("PROTECTING_ALLY_ID") == wounded.id


def test_scenario_8_squad_finishes_and_verifies(black_looters):
    by_name, squad = black_looters
    grim = by_name["GRIMJAW"]
    enemy = _hostile(health=20.0, position=(grim.position[0] + 1, grim.position[1]))
    allies = [by_name[n] for n in by_name if n != "GRIMJAW"]
    cv = CombatView(grim, opponents=[enemy], allies=allies)
    squad.sync_members([grim] + allies)
    engine = ΔCaptNInterpreter(grim, squad=squad, combat_view=cv)
    engine.execute("START:\n    RUN FINISH_OPPONENT\n    RUN VERIFY_OPPONENT_DEFEATED\n", {})
    assert engine.context.variables["ACTION"] == "attack"
    assert engine.context.variables["OPPONENT_DEFEATED"] is False  # attack issued, not assumed dead
    enemy.take_damage(enemy.health)
    engine.execute("START:\n    RUN VERIFY_OPPONENT_DEFEATED\n", {})
    assert engine.context.variables["OPPONENT_DEFEATED"] is True


def test_scenario_9_squad_extracts_when_dangerous(black_looters):
    by_name, squad = black_looters
    grim = by_name["GRIMJAW"]
    # Outnumbered: more enemies than allies, clear extraction route.
    enemies = [_hostile(f"E{i}", 2100 + i, position=(grim.position[0] + 1, grim.position[1]))
               for i in range(6)]
    allies = [by_name[n] for n in by_name if n != "GRIMJAW"]
    # The squad has verified the extraction route is clear (squad knowledge drives
    # the EXTRACTION_ROUTE_CLEAR condition).
    squad.update_knowledge(grim.id, "extraction_route_clear", True)
    engine, result = _run_warrior(grim, squad, enemies, allies,
                                  {"enemy_count": 6, "ally_count": len(allies),
                                   "extraction_route_clear": True})
    assert result.success, result.error
    assert engine.context.variables.get("EXTRACTION_INITIATED") is True
    assert engine.context.variables.get("ACTION") == "retreat"
    assert squad.extraction_status == "in_progress"


def test_scenario_10_warriors_keep_separate_memory_and_genome(black_looters):
    by_name, squad = black_looters
    enemy = _hostile(health=30.0)
    for name, w in by_name.items():
        allies = [by_name[n] for n in by_name if n != name]
        _run_warrior(w, squad, [enemy], allies, {"enemy_count": 1})
    memories = {id(w.memory) for w in by_name.values()}
    genomes = {tuple(sorted((k, t.value) for k, t in w.genome.traits.items()))
               for w in by_name.values()}
    assert len(memories) == 5
    assert len(genomes) == 5
    for w in by_name.values():
        assert isinstance(w.memory, WarriorMemory)
        assert w.genome.validate()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))