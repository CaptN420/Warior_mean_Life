"""Raid warrior (.warrior) file format: builder, loader, validator, exporter.

A raid warrior carries a raid genome (0-100 traits normalised to the project's
0.0-1.0 scale), a ΔCaptN behavior program, and raid metadata (role, personality,
weapon, armor, squad). Files are JSON in the project's warrior format so they
import through the existing /api/import route; the ΔCaptN program is validated
against the real interpreter before a warrior is accepted.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from CORE.warrior import Warrior
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.genome.raid_traits import build_raid_genome
from CORE.squad import Squad, SquadDoctrine

FORMAT = "warrior_road_life/warrior"          # importable via WarriorPackageManager.import_json
VERSION = 1
SQUAD_FORMAT = "warrior_road_life/squad"


class RaidWarriorError(ValueError):
    """Raised for invalid raid warrior definitions."""


# Traits the raid doctrine references. A raid file should define these; missing
# ones fall back to genome defaults but are reported by validate_raid_spec.
CORE_RAID_TRAITS = ("agility", "speed", "robustness", "strength", "defense", "analysis",
                    "perception", "leadership", "cooperation", "opportunism", "loot_greed")


def validate_raid_spec(trait_spec: Dict[str, float]) -> List[str]:
    """Return a list of missing/invalid raid trait names (empty = complete)."""
    problems = []
    if not isinstance(trait_spec, dict):
        return ["trait spec must be an object"]
    for name in CORE_RAID_TRAITS:
        if name not in trait_spec:
            problems.append(f"missing trait: {name}")
    for name, value in trait_spec.items():
        try:
            v = float(value)
        except (TypeError, ValueError):
            problems.append(f"trait {name} is not numeric")
            continue
        if not 0 <= v <= 100:
            problems.append(f"trait {name} out of 0..100 range: {v}")
    return problems


def build_raid_warrior(name: str, seed: int, trait_spec: Dict[str, float], program: str,
                       role: str = "", personality: str = "", weapon: str = "", armor: str = "",
                       squad_name: Optional[str] = None, lineage: Optional[List[str]] = None) -> Warrior:
    """Build a validated raid Warrior from its specification."""
    if not name or not str(name).strip():
        raise RaidWarriorError("Raid warrior name is required")
    if not program or not program.strip():
        raise RaidWarriorError(f"{name}: behavior program is empty")
    genome = build_raid_genome(trait_spec, seed=int(seed), lineage=lineage)
    if not genome.validate():
        raise RaidWarriorError(f"{name}: genome failed validation")
    warrior = Warrior(create_warrior_id(str(name).upper(), int(seed)), genome, WarriorMemory(),
                      behavior_program=program)
    warrior.provenance = {
        "raid_role": role, "raid_personality": personality, "raid_weapon": weapon,
        "raid_armor": armor, "raid_squad": squad_name, "raid_seed": int(seed),
        "raid_trait_spec": dict(trait_spec),
    }
    return warrior


def validate_raid_program(program: str, warrior: Optional[Warrior] = None) -> dict:
    """Validate a ΔCaptN program against the real interpreter WITHOUT executing it
    against live world state. Raises RaidWarriorError on structural errors."""
    from INTERPRETER.dcaptn import ΔCaptNInterpreter
    engine = ΔCaptNInterpreter(warrior)
    report = engine.validate_structure(program)
    errors = [i["issue"] for i in report["issues"] if i["severity"] == "error"]
    if errors:
        raise RaidWarriorError("Invalid ΔCaptN program: " + "; ".join(errors))
    return report


def export_raid_warrior(warrior: Warrior) -> dict:
    """Export a raid warrior as an importable .warrior JSON payload."""
    return {"format": FORMAT, "version": VERSION, "warrior": warrior.to_dict()}


def load_raid_warrior(data: dict) -> Warrior:
    """Load + validate a raid warrior from a parsed .warrior payload."""
    if not isinstance(data, dict):
        raise RaidWarriorError("Raid warrior payload must be an object")
    fmt = data.get("format")
    if fmt not in (FORMAT, "warrior_road_life/raid_warrior", None):
        raise RaidWarriorError(f"Unsupported raid warrior format: {fmt}")
    payload = data.get("warrior")
    if payload is None:
        payload = data
    if not isinstance(payload, dict):
        raise RaidWarriorError("Warrior payload is missing")
    try:
        warrior = Warrior.from_dict(payload)
    except Exception as exc:
        raise RaidWarriorError(f"Invalid raid warrior: {exc}") from exc
    if not warrior.genome.validate():
        raise RaidWarriorError("Imported raid genome checksum is invalid")
    program = warrior.behavior_program or ""
    if not program.strip():
        raise RaidWarriorError(f"{warrior.identity.name}: behavior program is empty")
    validate_raid_program(program, warrior)
    return warrior


def load_raid_warrior_file(path) -> Warrior:
    path = Path(path)
    if not path.exists():
        raise RaidWarriorError(f"Raid warrior file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RaidWarriorError(f"{path.name}: malformed JSON: {exc}") from exc
    warrior = load_raid_warrior(data)
    warrior.provenance = {**warrior.provenance, "raid_source_file": path.name}
    return warrior


def write_raid_warrior_file(warrior: Warrior, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(export_raid_warrior(warrior), ensure_ascii=False, indent=2),
                    encoding="utf-8")
    return path


# -- Squad assembly -----------------------------------------------------------
def build_squad_from_config(member_dir, squad_config_path) -> Tuple[List[Warrior], Squad]:
    """Load the raid warriors referenced by a squad config and assemble the squad."""
    config_path = Path(squad_config_path)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise RaidWarriorError("Squad config must be an object")
    squad_data = config.get("squad", config)
    members = squad_data.get("members", [])
    if not members:
        raise RaidWarriorError("Squad config lists no members")
    warriors: List[Warrior] = []
    for entry in members:
        fname = entry.get("file")
        if not fname:
            raise RaidWarriorError("Squad member entry missing 'file'")
        warrior = load_raid_warrior_file(Path(member_dir) / fname)
        role = entry.get("role") or warrior.provenance.get("raid_role", "")
        warrior.provenance = {**warrior.provenance, "raid_role": role, "raid_order": entry.get("order")}
        warriors.append(warrior)
    squad = Squad(name=squad_data.get("name", "SQUAD"),
                  doctrine=SquadDoctrine.from_dict(squad_data.get("doctrine")))
    for warrior in warriors:
        squad.add_member(warrior, role=warrior.provenance.get("raid_role", ""))
    leader_name = squad_data.get("leader")
    if leader_name:
        for warrior in warriors:
            if warrior.identity.name.upper() == str(leader_name).upper():
                squad.elect_leader(warrior.id)
                break
    squad.formation = squad_data.get("formation", "line")
    return warriors, squad