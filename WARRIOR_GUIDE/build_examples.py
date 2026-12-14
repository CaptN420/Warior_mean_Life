#!/usr/bin/env python3
"""Build + validate the example warriors from BUILD_YOUR_WARRIOR.md.

Every example runs through the REAL pipeline (build_raid_warrior ->
validate_raid_program) and is written as a loadable .warrior file under
examples/. Nothing here is hand-written JSON; the guide's snippets are exactly
what this script compiles. Exit 0 only if every example validates cleanly.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from CORE.transfer.raid_warrior import (
    build_raid_warrior,
    validate_raid_program,
    validate_raid_spec,
    write_raid_warrior_file,
)

OUT = HERE / "examples"
OUT.mkdir(parents=True, exist_ok=True)


def spec(**over):
    """11 core raid traits (0-100). endurance<-robustness, intelligence<-analysis."""
    base = {
        "agility": 60, "speed": 60, "robustness": 60, "strength": 60, "defense": 60,
        "analysis": 60, "perception": 60, "leadership": 50, "cooperation": 60,
        "opportunism": 60, "loot_greed": 40,
    }
    base.update(over)
    return base


# ---------------------------------------------------------------------------
# LEVEL 1 — the noob attacker: walk up, swing. Nothing else.
# ---------------------------------------------------------------------------
LEVEL1 = """
CORE:
    SET warrior_name = "BASIC"
    SET role = "simple_attacker"

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF OPPONENT.distance <= 1 THEN
            RUN ATTACK
        ELSE
            RUN APPROACH
        END
    ELSE
        RUN HOLD_POSITION
    END
"""

# ---------------------------------------------------------------------------
# LEVEL 2 — survive: back off only when hurt AND the enemy is on top of you.
# ---------------------------------------------------------------------------
LEVEL2 = """
CORE:
    SET warrior_name = "SURVIVOR"

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF HEALTH_CRITICAL AND OPPONENT.distance <= 1 THEN
            RUN EMERGENCY_SURVIVAL
        ELSE
            IF OPPONENT.distance <= 1 THEN
                RUN ATTACK
            ELSE
                RUN APPROACH
            END
        END
    ELSE
        RUN HOLD_POSITION
    END
"""

# ---------------------------------------------------------------------------
# LEVEL 3 — fight as a team: protect allies, focus the weakest, call support.
# ---------------------------------------------------------------------------
LEVEL3 = """
CORE:
    SET warrior_name = "ALLIES"

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF ALLY_IN_DANGER THEN
            RUN SHARE_THREAT
            RUN REQUEST_SUPPORT
            IF OPPONENT.distance <= 1 THEN
                RUN ATTACK
            ELSE
                RUN APPROACH
            END
        ELSE
            RUN FINISH_OPPONENT
        END
    ELSE
        RUN HOLD_POSITION
    END

TEAM:
    IF TEAM_OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END
"""

# ---------------------------------------------------------------------------
# LEVEL 4 — learn: observe, then remember what worked.
# ---------------------------------------------------------------------------
LEVEL4 = """
CORE:
    SET warrior_name = "SCHOLAR"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH

STRATEGY:
    IF OPPONENT_PRESENT THEN
        RUN FINISH_OPPONENT
    ELSE
        RUN HOLD_POSITION
    END

LEARN:
    RUN LEARN
    RUN REVIEW_MEMORY
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

# ---------------------------------------------------------------------------
# LEVEL 5 — the juggernaut doctrine: engage by default, focus fire, survive.
# ---------------------------------------------------------------------------
LEVEL5 = """
CORE:
    SET warrior_name = "JUGGERNAUT"
    SET survival_priority = 100

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH
    RUN CHECK_TEAM_INTEGRITY

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF HEALTH_CRITICAL AND OPPONENT.distance <= 1 THEN
            RUN EMERGENCY_SURVIVAL
        ELSE
            IF ALLY_IN_DANGER THEN
                RUN SHARE_THREAT
                RUN REQUEST_SUPPORT
                IF OPPONENT.distance <= 1 THEN
                    RUN ATTACK
                ELSE
                    RUN APPROACH
                END
            ELSE
                RUN FINISH_OPPONENT
            END
        END
    ELSE
        IF RAID_ACTIVE AND AREA_SAFE THEN
            RUN SECURE_AREA
            RUN RECORD_RAID_RESULT
        ELSE
            RUN HOLD_POSITION
        END
    END

TEAM:
    RUN ELECT_TEAM_LEADER
    IF TEAM_OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN REVIEW_MEMORY
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

PROGRAMS = {"LEVEL1_BASIC": LEVEL1, "LEVEL2_SURVIVOR": LEVEL2, "LEVEL3_ALLIES": LEVEL3,
            "LEVEL4_SCHOLAR": LEVEL4, "LEVEL5_JUGGERNAUT": LEVEL5}

SPECS = {
    "LEVEL1_BASIC":     spec(),                                   # balanced, untrained
    "LEVEL2_SURVIVOR":  spec(robustness=78, defense=74, strength=64),
    "LEVEL3_ALLIES":    spec(cooperation=88, leadership=76, robustness=72),
    "LEVEL4_SCHOLAR":   spec(analysis=90, perception=84, intelligence=88),
    "LEVEL5_JUGGERNAUT": spec(robustness=96, defense=96, strength=88, leadership=96,
                              cooperation=96, analysis=90),
}


def main() -> int:
    report = {}
    for name, prog in PROGRAMS.items():
        s = SPECS[name]
        problems = validate_raid_spec(s)
        if problems:
            report[name] = {"spec_problems": problems}
            continue
        warrior = build_raid_warrior(
            name=name, seed=4242, trait_spec=s, program=prog,
            role="guide_example", personality="documentation example",
            weapon="Training sword", armor="Training plate", squad_name="GUIDE",
        )
        validation = validate_raid_program(prog, warrior)
        errors = [i["issue"] for i in validation["issues"] if i["severity"] == "error"]
        warnings = [i["issue"] for i in validation["issues"] if i["severity"] == "warning"]
        path = OUT / f"{name}.warrior"
        write_raid_warrior_file(warrior, path)
        report[name] = {
            "valid": validation["valid"], "errors": errors, "warnings": warnings,
            "max_health": warrior.max_health, "file": str(path),
        }

    print(json.dumps(report, indent=1))

    # Round-trip + solo execution: reload each written file through the real loader
    # and run its program once against a fresh interpreter (proves it RUNS, not just parses).
    from CORE.transfer.raid_warrior import load_raid_warrior_file
    from INTERPRETER.dcaptn import ΔCaptNInterpreter
    from CORE.squad import CombatView
    exec_report = {}
    for name in PROGRAMS:
        path = OUT / f"{name}.warrior"
        warrior = load_raid_warrior_file(path)
        observations = warrior.get_observations(opponents=[], allies=[])
        engine = ΔCaptNInterpreter(warrior)
        outcome = engine.execute(warrior.behavior_program, observations=observations)
        exec_report[name] = {
            "load_ok": True,
            "solo_execute_success": outcome.success,
            "solo_execute_error": outcome.error,
            "action": engine.context.variables.get("ACTION"),
        }
    print("--- solo execution ---")
    print(json.dumps(exec_report, indent=1))
    exec_ok = all(r["solo_execute_success"] for r in exec_report.values())
    print("ALL_SOLO_EXECUTES_OK =", exec_ok)

    # Combat smoke: give each example an ADJACENT enemy and confirm it engages
    # (proves the programs fight, not merely parse). Distance 1 => OPPONENT_VULNERABLE
    # / under_attack paths become reachable.
    enemy = build_raid_warrior(
        name="DUMMY_TARGET", seed=99,
        trait_spec=spec(strength=50, robustness=50, defense=50),
        program='CORE:\n    SET warrior_name = "DUMMY"\n\nSTRATEGY:\n    RUN HOLD_POSITION',
        role="dummy", personality="test target", weapon="Fists", armor="None",
        squad_name="GUIDE",
    )
    enemy.position = (11, 10)  # adjacent to the example at (10, 10) => distance 1
    combat_report = {}
    for name in PROGRAMS:
        warrior = load_raid_warrior_file(OUT / f"{name}.warrior")
        warrior.position = (10, 10)
        observations = warrior.get_observations(opponents=[enemy], allies=[])
        # FINISH_OPPONENT / SELECT_TARGET resolve targets through the CombatView,
        # so the interpreter must be given one (a lone warrior has no squad).
        cv = CombatView(warrior, [enemy], [])
        engine = ΔCaptNInterpreter(warrior, combat_view=cv)
        outcome = engine.execute(warrior.behavior_program, observations=observations)
        combat_report[name] = {
            "success": outcome.success,
            "error": outcome.error,
            "action": engine.context.variables.get("ACTION"),
            "enemy_distance": observations.get("enemy_distance"),
        }
    print("--- combat smoke (adjacent enemy) ---")
    print(json.dumps(combat_report, indent=1))
    combat_ok = all(r["success"] and r["action"] in ("attack", "approach", "block", "magic")
                    for r in combat_report.values())
    print("ALL_COMBAT_ENGAGES_OK =", combat_ok)

    all_ok = all(r.get("valid") and not r.get("errors") and not r.get("warnings")
                 for r in report.values()) and exec_ok and combat_ok
    print("ALL_EXAMPLES_VALID =", all_ok)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())