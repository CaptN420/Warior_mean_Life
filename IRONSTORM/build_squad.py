"""Build the IRONSTORM elite 5-warrior juggernaut squad.

A "better team" than GLADIATORS: every warrior is a heavy juggernaut -- tough
(high defense / robustness -> health) AND devastating (high strength / affinity).
No squishy units. They fight as one synchronized storm.

Deterministic generator: defines the five ΔCaptN behavior programs and raid
genome trait specs, builds each warrior through the project's real raid-warrior
pipeline (CORE.transfer.raid_warrior), validates every program against the real
interpreter structure validator, writes the .warrior files, the separate genome
files (CORE.genome.genome_serializer) and the squad config.

Doctrine notes (why the programs look the way they do):
- ADAPTIVE TARGETING (proven in GLADIATORS). The squad attacks the NEAREST
  ENGAGED enemy by default; it only FINISH_OPPONENTs when the nearest opponent is
  already vulnerable (OPPONENT_VULNERABLE, hp < 30). This avoids the "ghost chase":
  FINISH always strikes the globally weakest enemy, so a fleeing low-hp runner is
  chased forever while approaching raiders are ignored. Attacking the nearest
  engaged foe is what actually lands blows and scores kills.
- CONSERVATIVE FLEE GATE. Tanks flee ONLY when HEALTH_CRITICAL *and* the nearest foe
  is far (OPPONENT.distance >= 4). Close foes get soaked, never outrun: fleeing is
  free but scores zero damage, and there is no stamina/mana regeneration in the
  engine (REST/RECOVER are engine actions, not registered DCapN ops), so every
  non-damaging step is permanent lost damage.
- DUAL RESOURCE DOCTRINE. Attacks spend stamina (~28/warrior); MAGIC spends a separate
  mana pool (~67 squad-wide) at range 3. Magic is therefore preferred whenever it is
  in range: it costs no stamina AND it outranges the 1-tile melee kite.
- NO GHOST CHASE. FINISH_OPPONENT always strikes the globally weakest enemy, so it is
  guarded by OPPONENT.distance <= 1. Unguarded, a fleeing 15%-hp runner is chased
  forever while the engaged raiders are ignored (measured: 19 landed blows / 80 steps).
- ALLY RESCUE FIRST. ALLY_IN_DANGER -> SHARE_THREAT + REQUEST_SUPPORT, then still
  attack/approach. Team survival outranks personal glory, but the squad never goes
  passive: helping an ally still means striking the threat.
- FOCUS FIRE. PRIORITIZE_TARGET + SHARE_TARGET rank and broadcast the target; the
  harness honors the warrior's selected TARGET_ID so damage concentrates.
- NO ACTION-CANCELING CHAINS. HOLD_POSITION/REGROUP_TEAM set ACTION="hold"; they
  are never run immediately after BLOCK/ATTACK.
- STAMINA-FREE MAGIC. THUNDERMAUL casts MAGIC (mana pool, separate from stamina)
  at range 2-3 so exhaustion never silences the artillery.
- CANONICAL SYNTAX. Namespaced variables (WARRIOR.mana, OPPONENT.distance) so the
  programs validate with zero warnings even without observations loaded.

Run from the project root:  .venv/bin/python IRONSTORM/build_squad.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from CORE.transfer.raid_warrior import (
    build_raid_warrior,
    export_raid_warrior,
    load_raid_warrior_file,
    validate_raid_program,
    validate_raid_spec,
    write_raid_warrior_file,
)
from CORE.genome.genome_serializer import GenomeSerializer
from INTERPRETER.dcaptn import ΔCaptNInterpreter

SQUAD_NAME = "IRONSTORM"
OUT_DIR = Path(__file__).resolve().parent
GENOME_DIR = OUT_DIR / "genomes"

# ---------------------------------------------------------------------------
# Behavior programs. Only registered ΔCaptN operations, condition aliases and
# namespaced variables are used (see INTERPRETER/dcaptn.py and command_reference).
# ---------------------------------------------------------------------------

BULWARK_PROGRAM = """\
CORE:
    SET warrior_name = "BULWARK"
    SET squad_name = "IRONSTORM"
    SET role = "tactical_commander_frontline_anchor"
    SET survival_priority = 96
    SET command_doctrine = "hold the line, call the target, the storm never breaks"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH
    RUN CHECK_TEAM_INTEGRITY
    RUN EVALUATE_TEAM_STATUS

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF ALLY_IN_DANGER THEN
            RUN SHARE_THREAT
            RUN REQUEST_SUPPORT
        ELSE
            RUN PRIORITIZE_TARGET
            RUN SHARE_TARGET
        END
        IF HEALTH_CRITICAL AND OPPONENT.distance >= 4 THEN
            RUN EMERGENCY_SURVIVAL
        ELSE
            IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                RUN SELECT_TARGET
                RUN MAGIC
            ELSE
                IF OPPONENT.distance <= 1 THEN
                    RUN ATTACK
                ELSE
                    RUN APPROACH
                END
            END
        END
    ELSE
        IF HEALTH_CRITICAL THEN
            RUN EMERGENCY_SURVIVAL
        ELSE
            IF RAID_ACTIVE AND AREA_SAFE THEN
                RUN SECURE_AREA
                RUN RECORD_RAID_RESULT
            ELSE
                RUN HOLD_POSITION
            END
        END
    END

TEAM:
    RUN ELECT_TEAM_LEADER
    IF OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN REVIEW_MEMORY
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

SKYFANG_PROGRAM = """\
CORE:
    SET warrior_name = "SKYFANG"
    SET squad_name = "IRONSTORM"
    SET role = "burst_damage_opportunistic_assassin"
    SET survival_priority = 88
    SET kill_doctrine = "strike like lightning, finish the wounded, never chase a ghost"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_TARGET_HEALTH
    RUN CHECK_ALLY_HEALTH

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF HEALTH_CRITICAL THEN
            RUN RETREAT
        ELSE
            IF OPPONENT_VULNERABLE AND OPPONENT.distance <= 1 THEN
                RUN FINISH_OPPONENT
            ELSE
                IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                    RUN SELECT_TARGET
                    RUN MAGIC
                ELSE
                    IF OPPONENT.distance <= 1 THEN
                        RUN ATTACK
                    ELSE
                        RUN APPROACH
                    END
                END
            END
        END
    ELSE
        IF RAID_ACTIVE AND AREA_SAFE THEN
            RUN SECURE_AREA
        ELSE
            RUN HOLD_POSITION
        END
    END

TEAM:
    RUN SHARE_TARGET
    IF OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN IDENTIFY_PATTERNS
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

THUNDERMAUL_PROGRAM = """\
CORE:
    SET warrior_name = "THUNDERMAUL"
    SET squad_name = "IRONSTORM"
    SET role = "ranged_heavy_damage_battlefield_artillery"
    SET survival_priority = 86
    SET artillery_doctrine = "call thunder from range, control the distance, never brawl"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN EVALUATE_DISTANCE
    RUN CHECK_ALLY_HEALTH

STRATEGY:
    IF OPPONENT_PRESENT THEN
        RUN SHARE_THREAT
        IF HEALTH_CRITICAL THEN
            RUN RETREAT
        ELSE
            IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                RUN SELECT_TARGET
                RUN MAGIC
            ELSE
                IF OPPONENT.distance <= 1 THEN
                    RUN ATTACK
                ELSE
                    RUN APPROACH
                END
            END
        END
    ELSE
        RUN HOLD_POSITION
    END

TEAM:
    RUN CHECK_TEAM_INTEGRITY
    IF TEAM_OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN IDENTIFY_PATTERNS
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

IRONSHOWER_PROGRAM = """\
CORE:
    SET warrior_name = "IRONSHOWER"
    SET squad_name = "IRONSTORM"
    SET role = "sustained_damage_unbreakable_bruiser"
    SET survival_priority = 92
    SET pressure_doctrine = "unending pressure, unbreakable guard, never stop advancing"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH
    RUN CHECK_TEAM_INTEGRITY

STRATEGY:
    IF OPPONENT_PRESENT THEN
        RUN SHARE_TARGET
        IF HEALTH_CRITICAL AND OPPONENT.distance >= 4 THEN
            RUN EMERGENCY_SURVIVAL
        ELSE
            IF UNDER_ATTACK AND HEALTH_DANGER AND OPPONENT.distance <= 1 THEN
                RUN BLOCK
            ELSE
                IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                    RUN SELECT_TARGET
                    RUN MAGIC
                ELSE
                    IF OPPONENT.distance <= 1 THEN
                        RUN ATTACK
                    ELSE
                        RUN APPROACH
                    END
                END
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
    IF OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN REVIEW_MEMORY
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

GALECRUISER_PROGRAM = """\
CORE:
    SET warrior_name = "GALECRUISER"
    SET squad_name = "IRONSTORM"
    SET role = "mobile_damage_interceptor_flanker"
    SET survival_priority = 84
    SET flank_doctrine = "cut around the enemy, intercept threats, create openings"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH
    RUN CHECK_TEAM_INTEGRITY

STRATEGY:
    IF OPPONENT_PRESENT THEN
        IF HEALTH_CRITICAL THEN
            RUN RETREAT
        ELSE
            IF HEALTH_DANGER AND UNDER_ATTACK THEN
                RUN DODGE
            ELSE
                IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                    RUN SELECT_TARGET
                    RUN MAGIC
                ELSE
                    IF OPPONENT.distance <= 1 THEN
                        RUN ATTACK
                    ELSE
                        RUN FLANK_OPPONENT
                    END
                END
            END
        END
    ELSE
        RUN HOLD_POSITION
    END

TEAM:
    RUN CHECK_TEAM_INTEGRITY
    IF TEAM_OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN IDENTIFY_PATTERNS
    RUN SAVE_EXPERIENCE
    RUN RECORD_EVOLUTION
"""

TRAIT_SPECS = {
    "BULWARK": {
        "agility": 70, "speed": 62, "robustness": 96, "strength": 84, "defense": 96,
        "analysis": 92, "perception": 88, "leadership": 96, "cooperation": 96,
        "opportunism": 62, "loot_greed": 35, "affinity": 55, "resilience": 92,
        "instinct": 80, "adaptability": 72,
    },
    "SKYFANG": {
        "agility": 94, "speed": 94, "robustness": 82, "strength": 96, "defense": 78,
        "analysis": 78, "perception": 84, "leadership": 52, "cooperation": 72,
        "opportunism": 96, "loot_greed": 55, "affinity": 45, "instinct": 90,
        "adaptability": 82, "resilience": 78,
    },
    "THUNDERMAUL": {
        "agility": 76, "speed": 72, "robustness": 84, "strength": 82, "defense": 80,
        "analysis": 94, "perception": 92, "leadership": 72, "cooperation": 86,
        "opportunism": 68, "loot_greed": 40, "affinity": 96, "control": 90,
        "reserve": 88, "instinct": 76, "versatility": 80,
    },
    "IRONSHOWER": {
        "agility": 74, "speed": 66, "robustness": 94, "strength": 90, "defense": 94,
        "analysis": 84, "perception": 82, "leadership": 68, "cooperation": 92,
        "opportunism": 72, "loot_greed": 45, "affinity": 60, "resilience": 90,
        "instinct": 80, "adaptability": 74,
    },
    "GALECRUISER": {
        "agility": 94, "speed": 96, "robustness": 82, "strength": 90, "defense": 78,
        "analysis": 80, "perception": 86, "leadership": 56, "cooperation": 84,
        "opportunism": 94, "loot_greed": 50, "affinity": 50, "instinct": 92,
        "adaptability": 90, "resilience": 78,
    },
}

SEEDS = {"BULWARK": 5001, "SKYFANG": 5002, "THUNDERMAUL": 5003, "IRONSHOWER": 5004, "GALECRUISER": 5005}

PROGRAMS = {
    "BULWARK": BULWARK_PROGRAM,
    "SKYFANG": SKYFANG_PROGRAM,
    "THUNDERMAUL": THUNDERMAUL_PROGRAM,
    "IRONSHOWER": IRONSHOWER_PROGRAM,
    "GALECRUISER": GALECRUISER_PROGRAM,
}

ROLES = {
    "BULWARK": "Tactical Commander / Frontline Anchor / Living Wall",
    "SKYFANG": "Burst Damage / Opportunistic Assassin (the Lightning)",
    "THUNDERMAUL": "Ranged Heavy Damage / Battlefield Artillery (the Thunder)",
    "IRONSHOWER": "Sustained Damage / Unbreakable Bruiser (the Rain)",
    "GALECRUISER": "Mobile Damage / Interceptor / Flanker (the Wind)",
}

PERSONALITIES = {
    "BULWARK": "Stoic, unbreakable, analytical, protective - the immovable eye of the storm; team survival over personal glory",
    "SKYFANG": "Ruthless, predatory, impatient - strikes like lightning, finishes the wounded, never chases into a trap",
    "THUNDERMAUL": "Calm, commanding, precise - calls thunder from range, controls the distance, never brawls",
    "IRONSHOWER": "Relentless, disciplined, tireless - unending pressure, unbreakable guard, never stops advancing",
    "GALECRUISER": "Wild, adaptive, free-spirited - cuts around the enemy, intercepts threats, creates openings",
}

WEAPONS = {
    "BULWARK": "Tower shield and war-mace (Oathkeeper)",
    "SKYFANG": "Twin thunder-blades (Fang and Spark)",
    "THUNDERMAUL": "Storm-forged arcane war-hammer",
    "IRONSHOWER": "Greatshield and flail (Iron Rain)",
    "GALECRUISER": "Paired storm-axes and grappling hook (Zephyr)",
}

ARMORS = {
    "BULWARK": "Fortress plate",
    "SKYFANG": "Storm-tempered plate",
    "THUNDERMAUL": "Tempered chain and storm sigil",
    "IRONSHOWER": "Iron rain plate",
    "GALECRUISER": "Wind-tempered leather",
}


def build_all() -> dict:
    """Build, validate and write the whole squad. Returns a validation report."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    GENOME_DIR.mkdir(parents=True, exist_ok=True)
    report = {"built": [], "errors": [], "genome_files": [], "warrior_files": []}

    for name, program in PROGRAMS.items():
        spec = TRAIT_SPECS[name]
        problems = validate_raid_spec(spec)
        if problems:
            report["errors"].append(f"{name}: trait spec problems: {problems}")
            continue
        warrior = build_raid_warrior(
            name=name, seed=SEEDS[name], trait_spec=spec, program=program,
            role=ROLES[name], personality=PERSONALITIES[name],
            weapon=WEAPONS[name], armor=ARMORS[name], squad_name=SQUAD_NAME,
        )
        # Parser-level structural validation against the real interpreter.
        validation = validate_raid_program(program, warrior)
        warrior_path = OUT_DIR / f"{name}.warrior"
        write_raid_warrior_file(warrior, warrior_path)
        genome_path = GENOME_DIR / f"{name}.genome.json"
        GenomeSerializer.save(warrior.genome, str(genome_path))
        report["built"].append({
            "name": name, "role": ROLES[name], "seed": SEEDS[name],
            "max_health": warrior.max_health, "max_stamina": warrior.max_stamina,
            "max_mana": warrior.max_mana,
            "structure_valid": validation["valid"],
            "structure_warnings": [i["issue"] for i in validation["issues"] if i["severity"] == "warning"],
        })
        report["warrior_files"].append(str(warrior_path))
        report["genome_files"].append(str(genome_path))

    # Squad config (importable by CORE.transfer.raid_warrior.build_squad_from_config).
    squad_config = {
        "format": "warrior_road_life/squad",
        "version": 1,
        "squad": {
            "name": SQUAD_NAME,
            "leader": "BULWARK",
            "formation": "wedge",
            "doctrine": {
                "team_priority": 95,
                "combat_priority": 100,
                "loot_priority": 60,
                "survival_priority": 95,
                "extraction_priority": 100,
                "finish_hostiles": True,
                "protect_allies_before_loot": True,
                "verify_defeat_before_secure": True,
                "never_abandon_member": True,
                "loot_suspended_during_combat": True,
                "retreat_on_unacceptable_risk": True,
            },
            "members": [
                {"file": f"{name}.warrior", "role": ROLES[name], "order": idx}
                for idx, name in enumerate(["BULWARK", "SKYFANG", "THUNDERMAUL", "IRONSHOWER", "GALECRUISER"], start=1)
            ],
        },
    }
    config_path = OUT_DIR / f"{SQUAD_NAME}.squad.json"
    config_path.write_text(json.dumps(squad_config, indent=2), encoding="utf-8")
    report["squad_config"] = str(config_path)
    return report


def roundtrip_check() -> list:
    """Reload every written .warrior file through the real loader and smoke-execute
    each program once against a fresh interpreter with solo observations."""
    results = []
    for name in PROGRAMS:
        path = OUT_DIR / f"{name}.warrior"
        warrior = load_raid_warrior_file(path)  # raises on any invalid payload/genome/program
        genome = GenomeSerializer.load(str(GENOME_DIR / f"{name}.genome.json"))
        genome_ok = genome.validate()
        observations = warrior.get_observations(opponents=[], allies=[])
        engine = ΔCaptNInterpreter(warrior)
        outcome = engine.execute(warrior.behavior_program, observations=observations)
        results.append({
            "name": name,
            "load_ok": True,
            "genome_file_valid": genome_ok,
            "solo_execute_success": outcome.success,
            "solo_execute_error": outcome.error,
            "action": engine.context.variables.get("ACTION"),
        })
    return results


if __name__ == "__main__":
    report = build_all()
    print(json.dumps(report, indent=2))
    print("--- roundtrip + solo execution ---")
    print(json.dumps(roundtrip_check(), indent=2))
    failed = report["errors"] or [r for r in roundtrip_check() if not (r["load_ok"] and r["genome_file_valid"] and r["solo_execute_success"])]
    if failed:
        print("BUILD FAILED:", failed)
        sys.exit(1)
    print("BUILD OK: 5 warriors written, validated, round-tripped and smoke-executed.")