"""Build the GLADIATORS elite 5-warrior tactical squad.

Deterministic generator: defines the five ΔCaptN behavior programs and raid
genome trait specs, builds each warrior through the project's real raid-warrior
pipeline (CORE.transfer.raid_warrior), validates every program against the real
interpreter structure validator, writes the .warrior files, the separate genome
files (CORE.genome.genome_serializer) and the squad config.

Doctrine notes (why the programs look the way they do):
- ENGAGE BY DEFAULT. A hunting unit commits: it attacks the nearest / finishes
  the weakest. Retreat, hold and block are conditional survival gates, never the
  default. (Older drafts let OUTNUMBERED force retreat/hold, which made the whole
  squad passive exactly when outnumbered.)
- FOCUS FIRE. PRIORITIZE_TARGET + SHARE_TARGET rank and broadcast the target;
  FINISH_OPPONENT strikes the weakest living enemy. The simulation harness
  honors the warrior's selected TARGET_ID so these actually concentrate damage.
- NO ACTION-CANCELING CHAINS. HOLD_POSITION/REGROUP_TEAM set ACTION="hold"; they
  are never run immediately after BLOCK/ATTACK.
- SURVIVAL GATES. HEALTH_CRITICAL -> emergency survival; HEALTH_DANGER +
  under attack -> block/dodge; the squad disengages only when it cannot win.

Run from the project root:  .venv/bin/python GLADIATORS/build_squad.py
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

SQUAD_NAME = "GLADIATORS"
OUT_DIR = Path(__file__).resolve().parent
GENOME_DIR = OUT_DIR / "genomes"

# ---------------------------------------------------------------------------
# Behavior programs. Only registered ΔCaptN operations, condition aliases and
# namespaced variables are used (see INTERPRETER/dcaptn.py and command_reference).
# ---------------------------------------------------------------------------

WARLORD_PROGRAM = """\
CORE:
    SET warrior_name = "WARLORD"
    SET squad_name = "GLADIATORS"
    SET role = "tactical_commander_frontline_tank"
    SET survival_priority = 100
    SET command_doctrine = "hold the line, focus fire, never let the squad wipe"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH
    RUN CHECK_TEAM_INTEGRITY
    RUN EVALUATE_TEAM_STATUS

STRATEGY:
    IF HEALTH_CRITICAL THEN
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
            IF OPPONENT_PRESENT THEN
                RUN PRIORITIZE_TARGET
                RUN SHARE_TARGET
                IF OPPONENT_VULNERABLE THEN
                    RUN FINISH_OPPONENT
                ELSE
                    IF UNDER_ATTACK AND HEALTH_DANGER THEN
                        RUN BLOCK
                    ELSE
                        IF STAMINA_LOW AND WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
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

EXECUTIONER_PROGRAM = """\
CORE:
    SET warrior_name = "EXECUTIONER"
    SET squad_name = "GLADIATORS"
    SET role = "heavy_damage_opportunistic_assassin"
    SET survival_priority = 90
    SET kill_doctrine = "patient until vulnerable, brutal when exposed, never chase into a trap"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_TARGET_HEALTH
    RUN CHECK_ALLY_HEALTH

STRATEGY:
    IF HEALTH_CRITICAL THEN
        RUN RETREAT
    ELSE
        IF ALLY_IN_DANGER THEN
            IF OPPONENT_VULNERABLE THEN
                RUN FINISH_OPPONENT
            ELSE
                RUN EXECUTE_COMBO
            END
        ELSE
            IF OPPONENT_PRESENT THEN
                IF OPPONENT_VULNERABLE THEN
                    RUN FINISH_OPPONENT
                ELSE
                    IF STAMINA_LOW AND WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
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

WARDEN_PROGRAM = """\
CORE:
    SET warrior_name = "WARDEN"
    SET squad_name = "GLADIATORS"
    SET role = "support_combat_medic_defensive_specialist"
    SET survival_priority = 95
    SET medic_doctrine = "protect the endangered, mitigate threats, never waste power on a safe ally"

PERCEPTION:
    RUN OBSERVE
    RUN CHECK_ALLY_HEALTH
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_TEAM_INTEGRITY

STRATEGY:
    IF HEALTH_CRITICAL THEN
        RUN RETREAT
    ELSE
        IF ALLY_IN_DANGER THEN
            RUN SHARE_THREAT
            RUN REQUEST_SUPPORT
            IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                RUN SELECT_TARGET
                RUN MAGIC
            ELSE
                RUN BLOCK
            END
        ELSE
            IF OPPONENT_PRESENT THEN
                IF UNDER_ATTACK AND HEALTH_DANGER THEN
                    RUN DODGE
                ELSE
                    IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                        RUN SELECT_TARGET
                        RUN MAGIC
                    ELSE
                        IF OPPONENT_VULNERABLE AND OPPONENT.distance <= 1 THEN
                            RUN FINISH_OPPONENT
                        ELSE
                            IF OPPONENT.distance <= 1 THEN
                                RUN RETREAT
                            ELSE
                                RUN APPROACH
                            END
                        END
                    END
                END
            ELSE
                RUN HOLD_POSITION
            END
        END
    END

TEAM:
    RUN SHARE_THREAT
    IF TEAM_OUTNUMBERED THEN
        RUN REQUEST_SUPPORT
    END

LEARN:
    RUN LEARN
    RUN REVIEW_MEMORY
    RUN SAVE_EXPERIENCE
"""

HUNTER_PROGRAM = """\
CORE:
    SET warrior_name = "HUNTER"
    SET squad_name = "GLADIATORS"
    SET role = "long_range_damage_battlefield_control"
    SET survival_priority = 85
    SET hunter_doctrine = "control the range, remove high threats, never brawl"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN EVALUATE_DISTANCE
    RUN CHECK_ALLY_HEALTH

STRATEGY:
    IF HEALTH_CRITICAL THEN
        RUN RETREAT
    ELSE
        IF ALLY_IN_DANGER THEN
            RUN SHARE_THREAT
            IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                RUN SELECT_TARGET
                RUN MAGIC
            ELSE
                RUN REQUEST_SUPPORT
            END
        ELSE
            IF OPPONENT_PRESENT THEN
                RUN SHARE_THREAT
                IF OPPONENT_VULNERABLE THEN
                    IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                        RUN SELECT_TARGET
                        RUN MAGIC
                    ELSE
                        IF OPPONENT.distance <= 1 THEN
                            RUN FINISH_OPPONENT
                        ELSE
                            RUN APPROACH
                        END
                    END
                ELSE
                    IF OPPONENT.distance <= 1 THEN
                        RUN RETREAT
                    ELSE
                        IF WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                            RUN SELECT_TARGET
                            RUN MAGIC
                        ELSE
                            IF OPPONENT.distance <= 2 THEN
                                RUN RETREAT
                            ELSE
                                RUN APPROACH
                            END
                        END
                    END
                END
            ELSE
                RUN HOLD_POSITION
            END
        END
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
"""

VANGUARD_PROGRAM = """\
CORE:
    SET warrior_name = "VANGUARD"
    SET squad_name = "GLADIATORS"
    SET role = "mobile_bruiser_interceptor_flanker"
    SET survival_priority = 90
    SET vanguard_doctrine = "intercept, flank, create openings, never break formation"

PERCEPTION:
    RUN OBSERVE
    RUN EVALUATE_THREAT_LEVEL
    RUN CHECK_ALLY_HEALTH
    RUN CHECK_TEAM_INTEGRITY

STRATEGY:
    IF HEALTH_CRITICAL THEN
        RUN RETREAT
    ELSE
        IF ALLY_IN_DANGER THEN
            RUN INTERCEPT_ATTACK
            RUN ASSIST_ALLY
            RUN REQUEST_SUPPORT
            IF OPPONENT.distance <= 1 THEN
                RUN ATTACK
            ELSE
                RUN APPROACH
            END
        ELSE
            IF UNDER_ATTACK THEN
                IF HEALTH_DANGER THEN
                    RUN DODGE
                ELSE
                    RUN BLOCK
                END
            ELSE
                IF OPPONENT_PRESENT THEN
                    IF OPPONENT_VULNERABLE THEN
                        RUN FINISH_OPPONENT
                    ELSE
                        IF STAMINA_LOW AND WARRIOR.mana >= 10 AND OPPONENT.distance <= 3 THEN
                            RUN SELECT_TARGET
                            RUN MAGIC
                        ELSE
                            IF OPPONENT.distance >= 2 THEN
                                RUN FLANK_OPPONENT
                            ELSE
                                RUN ATTACK
                            END
                        END
                    END
                ELSE
                    RUN HOLD_POSITION
                END
            END
        END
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

# ---------------------------------------------------------------------------
# Raid genome trait specs (0-100 scale; normalized by CORE.genome.raid_traits).
# endurance is derived from robustness, intelligence from analysis.
# ---------------------------------------------------------------------------

TRAIT_SPECS = {
    "WARLORD": {
        "agility": 55, "speed": 55, "robustness": 85, "strength": 72, "defense": 82,
        "analysis": 88, "perception": 90, "leadership": 92, "cooperation": 85,
        "opportunism": 60, "loot_greed": 40, "affinity": 50, "empathy": 70,
        "resilience": 80, "adaptability": 70, "instinct": 75,
    },
    "EXECUTIONER": {
        "agility": 85, "speed": 88, "robustness": 60, "strength": 92, "defense": 55,
        "analysis": 72, "perception": 70, "leadership": 50, "cooperation": 62,
        "opportunism": 95, "loot_greed": 60, "affinity": 40, "instinct": 80,
        "resilience": 55, "adaptability": 65,
    },
    "WARDEN": {
        "agility": 62, "speed": 60, "robustness": 72, "strength": 45, "defense": 76,
        "analysis": 90, "perception": 86, "leadership": 72, "cooperation": 95,
        "opportunism": 48, "loot_greed": 30, "affinity": 92, "control": 88,
        "reserve": 85, "versatility": 78, "empathy": 90, "resilience": 75,
        "adaptability": 70, "instinct": 78,
    },
    "HUNTER": {
        "agility": 82, "speed": 86, "robustness": 56, "strength": 82, "defense": 46,
        "analysis": 92, "perception": 96, "leadership": 55, "cooperation": 76,
        "opportunism": 82, "loot_greed": 55, "affinity": 66, "focus": 85,
        "instinct": 78, "resilience": 55, "adaptability": 72,
    },
    "VANGUARD": {
        "agility": 88, "speed": 92, "robustness": 76, "strength": 76, "defense": 74,
        "analysis": 74, "perception": 80, "leadership": 62, "cooperation": 90,
        "opportunism": 85, "loot_greed": 50, "affinity": 52, "instinct": 85,
        "resilience": 70, "adaptability": 80,
    },
}

SEEDS = {"WARLORD": 3001, "EXECUTIONER": 3002, "WARDEN": 3003, "HUNTER": 3004, "VANGUARD": 3005}

PROGRAMS = {
    "WARLORD": WARLORD_PROGRAM,
    "EXECUTIONER": EXECUTIONER_PROGRAM,
    "WARDEN": WARDEN_PROGRAM,
    "HUNTER": HUNTER_PROGRAM,
    "VANGUARD": VANGUARD_PROGRAM,
}

ROLES = {
    "WARLORD": "Tactical Commander / Frontline Tank",
    "EXECUTIONER": "Heavy Damage / Opportunistic Assassin",
    "WARDEN": "Support / Combat Medic / Defensive Specialist",
    "HUNTER": "Long-Range Damage / Battlefield Control",
    "VANGUARD": "Mobile Bruiser / Interceptor / Flanker",
}

PERSONALITIES = {
    "WARLORD": "Extremely analytical, aggressive leadership, prioritizes team survival over personal glory",
    "EXECUTIONER": "Ruthless, patient until the right opportunity, extremely aggressive on vulnerable targets",
    "WARDEN": "Protective, highly observant, survival-oriented, aggression only when necessary",
    "HUNTER": "Extremely analytical, patient, strategic, prefers controlled engagements",
    "VANGUARD": "Aggressive, opportunistic, adaptive, strong protective instincts",
}

WEAPONS = {
    "WARLORD": "Heavy shield and mace",
    "EXECUTIONER": "Greatsword",
    "WARDEN": "Mace and sacred focus",
    "HUNTER": "Longbow and arcane bolts",
    "VANGUARD": "Twin axes",
}

ARMORS = {
    "WARLORD": "Heavy plate",
    "EXECUTIONER": "Reinforced leather",
    "WARDEN": "Chain and talisman",
    "HUNTER": "Light hardened leather",
    "VANGUARD": "Medium plate",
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
            "leader": "WARLORD",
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
                for idx, name in enumerate(["WARLORD", "EXECUTIONER", "WARDEN", "HUNTER", "VANGUARD"], start=1)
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