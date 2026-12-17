"""Flask API and dashboard entry point for Warrior Road Life."""
from __future__ import annotations
import io, os, random, copy, logging, re, time, json
from datetime import timedelta
from pathlib import Path
from flask import Flask, jsonify, render_template, request, send_file, session
from simulate import Simulation
from CORE.ludus import Ludus
from CORE.vault import SharedVault, VaultError
from CORE.persistence.world_state import WorldStateStore
from CORE.transfer.warrior_package import WarriorPackageManager, WarriorPackageError
from TRAINING.factory import WarriorGenerationFactory, ARCHETYPES
from CORE.genome.genome import GenomeTrait, DEFAULT_TRAITS
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory, MemoryType
from CORE.warrior import Warrior
from WORLD.expedition import ExpeditionManager
from EVOLUTION.genetics import breed
from INTERPRETER.command_reference import COMMANDS, EXAMPLES, CONDITION_ALIASES, CONDITION_OPERATORS, VARIABLES
from CORE.squad import Squad, SquadDoctrine, SquadError
from CORE.economy import EconomyError, InsufficientGoldError
from CORE.recruitment import recruitment_price, get_recruit_config
from CORE.housing import CapacityError, TransferError
from CORE.genome_evolution import GenomeEvolution
from CORE.shop import ShopError, sell_price
from CORE.mining import MineExpedition, MineError
from CORE.transfer.raid_warrior import load_raid_warrior, load_raid_warrior_file, RaidWarriorError
from CORE.dead_pool import RevivalError

app = Flask(__name__, template_folder="UI/templates", static_folder="UI/static")
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024
# --- Permanent browser session via signed cookies ---
# secret_key signs the session cookie; override with WARRIOR_SECRET_KEY in production.
app.secret_key = os.environ.get("WARRIOR_SECRET_KEY", "warrior-road-life-dev-key-change-in-production")
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
app.config["SESSION_COOKIE_HTTPONLY"] = True   # JS cannot read the cookie
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"  # CSRF protection
sim: Simulation | None = None
ludus = Ludus(initial_slots=5)
training_pool = []
vault = SharedVault()
deleted_log: list[dict] = []
factory = WarriorGenerationFactory(seed=420)
expeditions = ExpeditionManager(seed=420)
DATA_FILE = Path(os.environ.get("WARRIOR_DATA_DIR", str(Path(__file__).resolve().parent / "data"))) / "world.json"
RAID_DIR = Path(__file__).resolve().parent / "BLACK_LOOTERS"
SQUADS_FILE = DATA_FILE.parent / "squads.json"
squads: dict[str, Squad] = {}
logger = logging.getLogger(__name__)


def load_squads():
    """Load persistent squads from a file separate from world.json."""
    global squads
    if squads or not SQUADS_FILE.exists():
        return squads
    try:
        data = json.loads(SQUADS_FILE.read_text(encoding="utf-8"))
        for entry in data.get("squads", []):
            squad = Squad.from_dict(entry)
            squads[squad.squad_id] = squad
    except Exception as exc:
        logger.exception("Could not load squads: %s", exc)
    return squads


def save_squads():
    """Persist squads; never touches world.json."""
    data = {"squads": [s.to_dict() for s in squads.values()]}
    SQUADS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def persist_world():
    if sim is not None:
        economy = sim.treasury.to_dict() if hasattr(sim, "treasury") else None
        WorldStateStore.save(DATA_FILE, sim, ludus, training_pool, vault=vault, deleted_log=deleted_log, economy=economy)


def bootstrap(reset: bool = False):
    global sim, ludus, training_pool, vault, deleted_log
    if sim is not None and not reset: return sim
    if not reset and DATA_FILE.exists():
        try:
            sim, ludus, training_pool, vault, deleted_log = WorldStateStore.load_full(DATA_FILE)
            return sim
        except Exception as exc:
            logger.exception("Could not load saved world state: %s", exc)
            raise RuntimeError(f"Saved world state is invalid; backup or inspect {DATA_FILE}: {exc}") from exc
    sim = Simulation(width=20, height=20, seed=420)
    if reset:
        ludus = Ludus(initial_slots=5)
        training_pool = []
        vault = SharedVault()
        deleted_log = []
    captn = sim.create_warrior("CAPTN", 1001, "adaptive")
    gladius = sim.create_warrior("GLADIUS", 1002, "tactician")
    sim.add_warrior(captn); sim.add_warrior(gladius)
    if not ludus.slots:
        ludus.add(captn, 1); ludus.add(gladius, 2)
    sim.add_enemy(sim.create_enemy("RAVAGER", 2001, "berserker"))
    sim.add_enemy(sim.create_enemy("SENTINEL", 2002, "guardian"))
    return sim


def all_warriors():
    current = bootstrap()
    by_id = {w.id: w for w in current.warriors + current.enemies}
    by_id.update({w.id: w for w in training_pool})
    by_id.update({w.id: w for w in ludus.slots.values()})
    return by_id

@app.get("/")
def index(): return render_template("index.html")

@app.get("/api/status")
def status():
    current = bootstrap()
    data = current.status()
    data["ludus"] = {"capacity": ludus.capacity, "slots": ludus.list_warriors()}
    data["training_pool"] = len(training_pool)
    return jsonify(data)

@app.post("/api/run")
def run_step():
    current = bootstrap(); result = current.run_step(); persist_world()
    return jsonify({"status": "step_completed", "step": current.step, **result})

@app.post("/api/simulate")
def simulate_steps():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    try: steps = int(body.get("steps", 10))
    except (TypeError, ValueError): return jsonify({"error": "steps must be an integer"}), 400
    if not 1 <= steps <= 10000: return jsonify({"error": "steps must be between 1 and 10000"}), 400
    for _ in range(steps): current.run_step()
    persist_world()
    return jsonify({"status": "simulation_complete", "steps": steps, "total_steps": current.step,
                    "warriors_alive": sum(w.is_alive for w in current.warriors),
                    "enemies_alive": sum(w.is_alive for w in current.enemies)})

@app.post("/api/evolve")
def evolve():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    try: rate = float(body.get("mutation_rate", 0.1))
    except (TypeError, ValueError): return jsonify({"error": "mutation_rate must be numeric"}), 400
    if not 0 <= rate <= 1: return jsonify({"error": "mutation_rate must be between 0 and 1"}), 400
    generation = current.evolve(rate); persist_world()
    return jsonify({"status": "evolved", "generation": generation})

@app.post("/api/reset")
def reset():
    bootstrap(reset=True); persist_world()
    return jsonify({"status": "reset", "ludus": ludus.list_warriors()})

@app.post("/api/add-enemy")
def add_enemy():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    archetype = body.get("archetype", "berserker")
    enemy = current.create_enemy(body.get("name", "ARENA_OPPONENT"), random.randint(1, 2**31-1), archetype)
    current.add_enemy(enemy); persist_world()
    return jsonify({"status": "enemy_added", "enemy": current._warrior_status(enemy)})

@app.post("/api/interpreter")
def interpreter():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    code = body.get("code", "")
    if not code: return jsonify({"error": "Code required"}), 400
    requested_id = body.get("warrior_id")
    warrior = all_warriors().get(requested_id) if requested_id else (current.warriors[0] if current.warriors else None)
    if warrior is None: return jsonify({"error": "Warrior not found"}), 404
    engine = current.interpreters.get(warrior.id)
    if engine is None:
        from INTERPRETER.dcaptn import ΔCaptNInterpreter
        engine = ΔCaptNInterpreter(warrior)
        current.interpreters[warrior.id] = engine
    result = engine.execute(code, warrior.last_observations or warrior.get_observations())
    persist_world()
    return jsonify({"success": result.success, "message": result.message, "data": result.data, "error": result.error})

@app.get("/api/studio/schema")
def studio_schema():
    """Metadata used by the graphical Warrior Studio; values come from the real engine."""
    traits = {name: {"category": spec["category"].value, "baseline": spec["baseline"],
                     "mutability": spec["mutability"]}
              for name, spec in DEFAULT_TRAITS.items()}
    return jsonify({"archetypes": list(ARCHETYPES), "traits": traits,
                    "commands": COMMANDS, "examples": EXAMPLES,
                    "conditions": {"aliases": CONDITION_ALIASES, "operators": CONDITION_OPERATORS},
                    "variables": VARIABLES})


@app.post("/api/studio/create")
def studio_create_warrior():
    """Create a persistent custom Warrior from the visual creator's safe fields."""
    current = bootstrap(); body = request.get_json(silent=True) or {}
    name = str(body.get("name", "CUSTOM_WARRIOR")).strip()[:40]
    archetype = str(body.get("archetype", "adaptive")).lower()
    if not name or not re.fullmatch(r"[A-Za-z0-9 _-]+", name):
        return jsonify({"error": "Name must use letters, numbers, spaces, _ or - (max 40)"}), 400
    if archetype not in ARCHETYPES:
        return jsonify({"error": f"Unknown archetype: {archetype}"}), 400
    try:
        warrior = factory.generate(1, mode="archetype", archetypes=[archetype],
                                   name_prefix="STUDIO")[0]
        warrior.identity = create_warrior_id(name, warrior.identity.seed)
        traits = body.get("traits", {})
        if not isinstance(traits, dict): raise ValueError("traits must be an object")
        unknown = sorted(set(traits) - set(DEFAULT_TRAITS))
        if unknown: raise ValueError("Unknown genome traits: " + ", ".join(unknown))
        for trait_name, raw_value in traits.items():
            value = float(raw_value)
            if not 0.0 <= value <= 1.0: raise ValueError(f"Trait {trait_name} must be between 0 and 1")
            warrior.genome.traits[trait_name].value = value
        warrior.genome._update_checksum()
        program = body.get("program")
        if program is not None:
            if not isinstance(program, str) or len(program) > 100000:
                raise ValueError("Program must be text under 100 KB")
            from INTERPRETER.dcaptn import ΔCaptNInterpreter
            probe = copy.deepcopy(warrior)
            result = ΔCaptNInterpreter(probe).execute(program, probe.get_observations())
            if not result.success: raise ValueError(f"Invalid ΔCaptN program: {result.error}")
            warrior.behavior_program = program
        slot = ludus.add(warrior)
        try: current.add_warrior(warrior)
        except Exception:
            ludus.remove(slot)
            raise
        current.interpreters[warrior.id] = __import__("INTERPRETER.dcaptn", fromlist=["ΔCaptNInterpreter"]).ΔCaptNInterpreter(warrior)
        persist_world()
        return jsonify({"status": "created", "slot": slot, "warrior": current._warrior_status(warrior),
                        "genome": warrior.genome.to_dict()}), 201
    except (ValueError, TypeError, OverflowError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/studio/validate")
def studio_validate_program():
    body = request.get_json(silent=True) or {}
    code = body.get("code", "")
    if not isinstance(code, str) or not code.strip() or len(code) > 100000:
        return jsonify({"valid": False, "error": "Program must be non-empty and under 100 KB"}), 400
    warrior_id = body.get("warrior_id")
    warrior = all_warriors().get(warrior_id) if warrior_id else bootstrap().warriors[0]
    if warrior is None: return jsonify({"valid": False, "error": "No Warrior available for validation"}), 404
    from INTERPRETER.dcaptn import ΔCaptNInterpreter
    probe = copy.deepcopy(warrior)
    result = ΔCaptNInterpreter(probe).execute(code, probe.get_observations())
    return jsonify({"valid": result.success, "error": result.error,
                    "message": result.message, "preview": result.data}), (200 if result.success else 400)


@app.get("/api/commands")
def get_commands(): return jsonify({"commands": COMMANDS})

@app.get("/api/examples")
def get_examples(): return jsonify({"examples": EXAMPLES})


# ------------------------------------------------ raid squad studio integration
@app.get("/api/studio/conditions")
def studio_conditions():
    """Condition browser: every alias and operator the interpreter evaluates."""
    return jsonify({"aliases": CONDITION_ALIASES, "operators": CONDITION_OPERATORS})


@app.get("/api/studio/variables")
def studio_variables():
    """Variable browser: namespaced variables and genome trait names."""
    return jsonify(VARIABLES)


@app.post("/api/studio/validate-structure")
def studio_validate_structure():
    """Static structural validation of a ΔCaptN program (no world execution)."""
    body = request.get_json(silent=True) or {}
    code = body.get("code", "")
    if not isinstance(code, str) or not code.strip() or len(code) > 100000:
        return jsonify({"valid": False, "error": "Program must be non-empty and under 100 KB"}), 400
    from INTERPRETER.dcaptn import ΔCaptNInterpreter
    report = ΔCaptNInterpreter().validate_structure(code)
    return jsonify({"valid": report["valid"], "issues": report["issues"], "labels": report["labels"]})


@app.get("/api/studio/raid-warriors")
def studio_raid_warriors():
    """List the .warrior files shipped with the project (BLACK_LOOTERS)."""
    result = []
    if RAID_DIR.exists():
        for path in sorted(RAID_DIR.glob("*.warrior")):
            try:
                warrior = load_raid_warrior_file(path)
                result.append({"file": path.name, "name": warrior.identity.name,
                               "role": warrior.provenance.get("raid_role", ""),
                               "weapon": warrior.provenance.get("raid_weapon", ""),
                               "armor": warrior.provenance.get("raid_armor", ""),
                               "squad": warrior.provenance.get("raid_squad", "")})
            except Exception as exc:
                result.append({"file": path.name, "error": str(exc)})
    return jsonify({"raid_dir": str(RAID_DIR), "warriors": result})


@app.post("/api/studio/import-raid-warrior")
def studio_import_raid_warrior():
    """Import a single .warrior file (upload or JSON body) into the world."""
    current = bootstrap()
    try:
        if "file" in request.files:
            data = json.loads(request.files["file"].read())
        else:
            data = request.get_json(silent=True) or {}
        warrior = load_raid_warrior(data)
        slot = ludus.add(warrior)
        try:
            current.add_warrior(warrior)
        except Exception:
            ludus.remove(slot)
            raise
        from INTERPRETER.dcaptn import ΔCaptNInterpreter
        current.interpreters[warrior.id] = ΔCaptNInterpreter(warrior)
        persist_world()
        return jsonify({"status": "imported", "slot": slot,
                        "warrior": current._warrior_status(warrior),
                        "raid_role": warrior.provenance.get("raid_role", "")}), 201
    except (RaidWarriorError, ValueError, KeyError, OverflowError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/studio/squads")
def studio_list_squads():
    load_squads()
    return jsonify({"squads": [{
        "squad_id": s.squad_id, "name": s.name, "member_count": s.member_count(),
        "alive_member_count": s.alive_member_count(), "leader_id": s.leader_id,
        "formation": s.formation, "extraction_status": s.extraction_status,
        "members": [{"warrior_id": m.warrior_id, "name": m.name, "role": m.role, "status": m.status}
                    for m in s.member_status.values()],
    } for s in squads.values()]})


@app.get("/api/studio/squads/<squad_id>")
def studio_squad_detail(squad_id):
    load_squads()
    squad = squads.get(squad_id)
    if not squad:
        return jsonify({"error": "Squad not found"}), 404
    return jsonify(squad.to_dict())


@app.post("/api/studio/squads/import")
def studio_import_squad():
    """Import a whole raid squad: warrior payloads + squad config -> persistent Squad."""
    body = request.get_json(silent=True) or {}
    squad_data = body.get("squad") or {}
    warrior_payloads = body.get("warriors") or []
    if not warrior_payloads:
        return jsonify({"error": "Provide a non-empty 'warriors' list of .warrior payloads"}), 400
    try:
        warriors = [load_raid_warrior(p) for p in warrior_payloads]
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
        current = bootstrap()
        for warrior in warriors:
            try:
                ludus.add(warrior)
                current.add_warrior(warrior)
            except Exception:
                pass  # already present; squad membership still recorded
        load_squads()
        squads[squad.squad_id] = squad
        save_squads()
        return jsonify({"status": "squad_imported", "squad_id": squad.squad_id, "name": squad.name,
                        "member_count": squad.member_count(),
                        "members": [{"id": w.id, "name": w.identity.name,
                                     "role": w.provenance.get("raid_role", "")} for w in warriors]}), 201
    except (RaidWarriorError, SquadError, ValueError, KeyError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.post("/api/studio/squads/<squad_id>/assign")
def studio_assign_member(squad_id):
    """Assign an existing warrior to a squad (team assignment)."""
    body = request.get_json(silent=True) or {}
    warrior_id = body.get("warrior_id")
    role = body.get("role", "")
    load_squads()
    squad = squads.get(squad_id)
    if not squad:
        return jsonify({"error": "Squad not found"}), 404
    warrior = all_warriors().get(warrior_id)
    if not warrior:
        return jsonify({"error": "Warrior not found"}), 404
    squad.add_member(warrior, role=role or warrior.provenance.get("raid_role", ""))
    save_squads()
    return jsonify({"status": "assigned", "squad_id": squad_id, "warrior_id": warrior_id,
                    "member_count": squad.member_count()})


@app.get("/api/studio/doctrine")
def studio_doctrine():
    """Raid doctrine defaults + per-squad doctrine for the editor."""
    load_squads()
    return jsonify({"defaults": SquadDoctrine().to_dict(),
                    "squads": [{"squad_id": s.squad_id, "name": s.name,
                                "doctrine": s.doctrine.to_dict()} for s in squads.values()]})


@app.post("/api/studio/doctrine")
def studio_update_doctrine():
    """Update a squad's raid doctrine."""
    body = request.get_json(silent=True) or {}
    squad_id = body.get("squad_id")
    load_squads()
    squad = squads.get(squad_id)
    if not squad:
        return jsonify({"error": "Squad not found"}), 404
    try:
        squad.doctrine = SquadDoctrine.from_dict(body.get("doctrine"))
        save_squads()
        return jsonify({"status": "doctrine_updated", "squad_id": squad_id,
                        "doctrine": squad.doctrine.to_dict()})
    except (TypeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 400

@app.get("/api/warriors")
def get_warriors():
    bootstrap()
    return jsonify({"capacity": ludus.capacity, "slots": ludus.list_warriors()})

@app.post("/api/ludus/expand")
def expand_ludus():
    bootstrap()
    body = request.get_json(silent=True) or {}
    try: capacity = ludus.expand(int(body.get("slots", 5)))
    except (ValueError, TypeError) as exc: return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({"capacity": capacity})

@app.post("/api/generate")
def generate_population():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    try:
        roster = all_warriors()
        target = roster.get(body.get("target_id")) if body.get("target_id") else None
        parent_ids = body.get("parent_ids", [])
        parents = [roster[pid] for pid in parent_ids if pid in roster]
        population = factory.generate(int(body.get("count", 20)), body.get("mode", "mixed"),
                                      body.get("archetypes"), float(body.get("mutation", .08)),
                                      body.get("name_prefix", "TRAIN"), target=target, parents=parents)
        active_limit = max(0, 200 - len(current.enemies))
        for index, warrior in enumerate(population):
            training_pool.append(warrior)
            if index < active_limit:
                current.add_enemy(warrior)
    except (ValueError, OverflowError, RuntimeError) as exc: return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({"generated": len(population), "active_in_arena": min(len(population), active_limit),
                    "training_pool": len(training_pool),
                    "warriors": [current._warrior_status(w) for w in population]})

@app.get("/api/export/<warrior_id>")
def export_warrior(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    export_format = request.args.get("format", "warriorpack").lower()
    if export_format == "warriorpack":
        data = WarriorPackageManager.export_bytes(warrior)
        return send_file(io.BytesIO(data), mimetype="application/zip", as_attachment=True,
                         download_name=f"{warrior.identity.name}.warriorpack")
    import json
    if export_format == "warrior":
        payload = WarriorPackageManager.export_json(warrior); extension = "warrior"
    elif export_format == "genome":
        payload = {"format": "warrior_road_life/genome", "version": 1, "genome": warrior.genome.to_dict()}
        extension = "genome"
    elif export_format == "lineage":
        payload = {"format": "warrior_road_life/lineage", "version": 1, "warrior_id": warrior.id,
                   "generation": warrior.genome.generation, "lineage": warrior.genome.lineage,
                   "provenance": warrior.provenance}
        extension = "lineage"
    else:
        return jsonify({"error": "format must be warriorpack, warrior, genome or lineage"}), 400
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    return send_file(io.BytesIO(raw), mimetype="application/json", as_attachment=True,
                     download_name=f"{warrior.identity.name}.{extension}")

@app.post("/api/import")
def import_warrior():
    bootstrap(); mode = request.args.get("mode", "clone")
    try:
        if "file" in request.files:
            upload = request.files["file"]
            raw = upload.read()
            if upload.filename.lower().endswith(".warriorpack"):
                warrior = WarriorPackageManager.import_bytes(raw, mode)
            else:
                import json
                warrior = WarriorPackageManager.import_json(json.loads(raw), mode)
        else:
            body = request.get_json(silent=True) or {}
            warrior = WarriorPackageManager.import_json(body, mode)
        slot = ludus.add(warrior)
        try:
            sim.add_warrior(warrior)
        except Exception:
            ludus.remove(slot)
            raise
        persist_world()
        return jsonify({"status": "imported", "slot": slot, "warrior": sim._warrior_status(warrior)})
    except (WarriorPackageError, ValueError, KeyError, OverflowError) as exc:
        return jsonify({"error": str(exc)}), 400


@app.get("/api/warriors/<warrior_id>")
def warrior_detail(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    return jsonify(warrior.to_dict())

@app.get("/api/warriors/<warrior_id>/genome")
def warrior_genome(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    return jsonify(warrior.genome.to_dict())

@app.get("/api/warriors/<warrior_id>/memory")
def warrior_memory(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    return jsonify(warrior.memory.to_dict())

@app.get("/api/warriors/<warrior_id>/inventory")
def warrior_inventory(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    return jsonify({"inventory": warrior.inventory, "items": list(warrior.inventory_items.values()),
                    "equipment": warrior.equipment})

@app.post("/api/warriors/<warrior_id>/equip")
def equip_warrior_item(warrior_id):
    current = bootstrap(); warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    body = request.get_json(silent=True) or {}
    if not current.equip_item(warrior, str(body.get("item_id", "")), str(body.get("slot", "")).upper()):
        return jsonify({"error": "Item is not owned by this Warrior or is incompatible with that slot"}), 400
    persist_world()
    return jsonify({"status": "equipped", "equipment": warrior.equipment})

@app.post("/api/warriors/<warrior_id>/unequip")
def unequip_warrior_item(warrior_id):
    current = bootstrap(); warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    body = request.get_json(silent=True) or {}
    slot = str(body.get("slot", "")).upper()
    if not current.unequip_item(warrior, slot): return jsonify({"error": "Equipment slot is empty"}), 400
    persist_world()
    return jsonify({"status": "unequipped", "equipment": warrior.equipment})

@app.post("/api/warriors/<warrior_id>/program")
def update_warrior_program(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    body = request.get_json(silent=True) or {}
    code = body.get("code", "")
    if not isinstance(code, str) or not code.strip() or len(code) > 100000:
        return jsonify({"error": "Program must be non-empty and under 100 KB"}), 400
    from INTERPRETER.dcaptn import ΔCaptNInterpreter
    probe = copy.deepcopy(warrior)
    validation = ΔCaptNInterpreter(probe).execute(code, probe.get_observations())
    if not validation.success: return jsonify({"error": validation.error, "valid": False}), 400
    warrior.behavior_program = code
    bootstrap().interpreters[warrior.id] = ΔCaptNInterpreter(warrior)
    persist_world()
    return jsonify({"status": "program_updated", "valid": True, "warrior_id": warrior.id})


# ------------------------------------------------ warrior lifecycle: deletion
@app.delete("/api/warriors/<warrior_id>")
def delete_warrior_endpoint(warrior_id):
    """Permanently delete a Warrior. Requires an explicit confirmation token."""
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    confirm = str(body.get("confirm", ""))
    if confirm != warrior_id:
        return jsonify({"error": "Deletion requires confirmation. Send JSON {\"confirm\": \"<warrior_id>\"}."}), 400
    disposal = str(body.get("disposal", "vault")).lower()
    if disposal not in {"vault", "world", "destroy"}:
        return jsonify({"error": "disposal must be one of: vault, world, destroy"}), 400
    warrior = all_warriors().get(warrior_id)
    if not warrior:
        return jsonify({"error": "Warrior not found"}), 404
    for slot, occupant in list(ludus.slots.items()):
        if occupant.id == warrior_id:
            ludus.remove(slot)
    training_pool[:] = [w for w in training_pool if w.id != warrior_id]
    result = current.delete_warrior(warrior_id, vault=vault, disposal=disposal)
    deleted_log.append({
        "warrior_id": warrior_id, "name": warrior.identity.name,
        "deleted_at": time.time(), "generation": warrior.genome.generation,
        "lineage": list(warrior.genome.lineage),
        "archetype": warrior.provenance.get("archetype", "custom"),
        "was_alive": warrior.is_alive, "disposal": disposal,
        "disposal_summary": result["disposal"] if result else {},
    })
    persist_world()
    return jsonify({"status": "deleted", "warrior_id": warrior_id, "disposal": disposal,
                    "disposal_summary": result["disposal"] if result else {}})


# ------------------------------------------------ dead warrior management
@app.get("/api/dead-warriors")
def dead_warriors():
    """List deceased Warriors with death facts, equipment and preserved genome/lineage."""
    current = bootstrap()
    seen: set[str] = set()
    dead: list[Warrior] = []
    for warrior in current.warriors + current.enemies + list(ludus.slots.values()) + training_pool:
        if not warrior.is_alive and warrior.id not in seen:
            seen.add(warrior.id)
            dead.append(warrior)
    ludus_ids = {w.id for w in ludus.slots.values()}
    pool_ids = {w.id for w in training_pool}
    return jsonify({"dead_warriors": [{
        "id": w.id, "name": w.identity.name,
        "archetype": w.provenance.get("archetype", "custom"),
        "generation": w.genome.generation, "lineage": list(w.genome.lineage),
        "death_info": w.statistics.get("death_info"),
        "equipment": dict(w.equipment),
        "inventory_items": list(w.inventory_items.values()),
        "genome_valid": w.genome.validate(),
        "in_ludus": w.id in ludus_ids, "in_training_pool": w.id in pool_ids,
    } for w in dead]})


# ------------------------------------------------ dead pool + Mirror Black Light
@app.get("/api/dead-pool")
def dead_pool():
    """List the graveyard (dead pool) and Mirror Black Light usage status."""
    current = bootstrap()
    mirror = current.mirror_black_light
    return jsonify({
        "dead_pool": [{
            "id": e.get("warrior_id"), "name": e.get("name"),
            "archetype": e.get("archetype"), "generation": e.get("generation"),
            "lineage": e.get("lineage", []), "death_info": e.get("death_info"),
            "died_at": e.get("died_at"), "revived": e.get("revived", False),
            "revived_at": e.get("revived_at"),
        } for e in current.dead_pool.entries.values()],
        "mirror_black_light": {
            "max_uses": mirror.max_uses,
            "window_hours": mirror.window_seconds / 3600,
            "uses_remaining": mirror.uses_remaining(),
            "can_revive": mirror.can_revive(),
        },
    })


@app.post("/api/mirror-black-light/revive")
def mirror_black_light_revive():
    """Revive a dead Warrior via the Mirror Black Light (reflection mutation).

    Body: {"warrior_id": "<id>"}. Rate-limited to 3 revives per 24-hour window.
    The revived Warrior wakes up with a mirrored genome — the opposite of its
    former build — and returns to active duty at full health.
    """
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    warrior_id = str(body.get("warrior_id", "")).strip()
    if not warrior_id:
        return jsonify({"error": "warrior_id is required"}), 400
    try:
        result = current.revive_warrior(warrior_id)
    except RevivalError as exc:
        return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({
        "status": "revived",
        "warrior_id": result["warrior_id"],
        "name": result["name"],
        "reflection": True,
        "uses_remaining": result["uses_remaining"],
        "genome": result["genome"],
    })


# ------------------------------------------------ recruitment
@app.get("/api/recruit/quote")
def recruit_quote():
    """Display the recruitment price before confirmation (base + active config).

    The exact price depends on the generated gladiator's stats; this returns the
    base price and the active pricing config so the UI can show the quote. The
    Generation Factory is never priced by this endpoint — recruitment only.
    """
    current = bootstrap()
    archetype = str(request.args.get("archetype", "adaptive")).lower()
    if archetype not in ARCHETYPES:
        return jsonify({"error": f"Unknown archetype: {archetype}"}), 400
    cfg = get_recruit_config()
    return jsonify({"base_price": cfg["base_price"], "config": cfg,
                    "gold": current.treasury.gold,
                    "note": "Final price adds bonuses for level, combat stats, special traits and generation."})


@app.post("/api/recruit")
def recruit_warrior():
    """Recruit a wild gladiator into the Ludus.

    Costs gold from the shared treasury (base 50 + bonuses for level, combat
    stats, special traits and bloodline generation). Gold is verified and
    deducted atomically before the warrior is committed; if the commitment fails
    the gold is refunded. The Generation Factory stays 100% free — only this
    wild recruitment charges gold.
    """
    current = bootstrap(); body = request.get_json(silent=True) or {}
    name = str(body.get("name", "RECRUIT")).strip()[:40]
    if not name or not re.fullmatch(r"[A-Za-z0-9 _-]+", name):
        return jsonify({"error": "Name must use letters, numbers, spaces, _ or - (max 40)"}), 400
    archetype = str(body.get("archetype", "adaptive")).lower()
    if archetype not in ARCHETYPES:
        return jsonify({"error": f"Unknown archetype: {archetype}"}), 400
    try:
        warrior = factory.generate(1, mode="archetype", archetypes=[archetype], name_prefix="RECRUIT")[0]
        warrior.identity = create_warrior_id(name, warrior.identity.seed)
        # Compute the recruitment price from the warrior's real stats.
        price = recruitment_price(warrior)
        cost = int(price["total"])
        # Verify + deduct gold atomically (InsufficientGoldError aborts cleanly,
        # leaving the treasury untouched and the warrior uncommitted).
        current.treasury.withdraw(cost, source="recruit",
                                  note=f"Recruit wild gladiator {name} ({archetype})",
                                  warrior_id=warrior.id)
        # Commit the warrior; refund the gold if the commitment fails.
        slot = ludus.add(warrior)
        try:
            current.add_warrior(warrior)
        except Exception:
            ludus.remove(slot)
            current.treasury.deposit(cost, source="recruit_refund",
                                     note=f"Refund failed recruitment {name}",
                                     warrior_id=warrior.id)
            raise
        from INTERPRETER.dcaptn import ΔCaptNInterpreter
        current.interpreters[warrior.id] = ΔCaptNInterpreter(warrior)
        # Record the recruitment event in the warrior's life history.
        warrior.statistics["recruited"] = True
        warrior.statistics["recruitment_cost"] = cost
        warrior.remember(MemoryType.DISCOVERY,
                         f"Recruited into the Ludus for {cost} gold (base {price['base']})",
                         0.8, ["recruitment", "economy"], "ludus")
        persist_world()
        return jsonify({"status": "recruited", "slot": slot, "cost": cost,
                        "price": price, "gold": current.treasury.gold,
                        "warrior": current._warrior_status(warrior)}), 201
    except InsufficientGoldError as exc:
        return jsonify({"error": str(exc), "gold": current.treasury.gold}), 400
    except (ValueError, OverflowError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 400


# ------------------------------------------------ shared Ludus vault
@app.get("/api/vault")
def vault_contents():
    """List, search, filter and sort shared vault items."""
    bootstrap()
    args = request.args
    items = vault.list_items(
        search=args.get("search"), item_type=args.get("type"), rarity=args.get("rarity"),
        sort_by=args.get("sort_by", "name"),
        descending=str(args.get("desc", "false")).lower() in {"1", "true", "yes"},
    )
    return jsonify({"vault": items, "summary": vault.summary()})


@app.post("/api/vault/store")
def vault_store_item():
    """Store an item a Warrior owns into the shared vault."""
    current = bootstrap(); body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(body.get("warrior_id"))
    if not warrior:
        return jsonify({"error": "Warrior not found"}), 404
    try:
        item = current.vault_store(warrior, str(body.get("item_id", "")), vault)
    except VaultError as exc:
        return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({"status": "stored", "item": item, "vault_count": vault.count()})


@app.post("/api/vault/withdraw")
def vault_withdraw_item():
    """Withdraw an item from the shared vault into a Warrior (optionally equipping it)."""
    current = bootstrap(); body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(body.get("warrior_id"))
    if not warrior:
        return jsonify({"error": "Warrior not found"}), 404
    try:
        item = current.vault_withdraw(warrior, str(body.get("item_id", "")), vault,
                                      equip_slot=body.get("equip_slot"))
    except VaultError as exc:
        return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({"status": "withdrawn", "item": item, "equipment": warrior.equipment})


@app.post("/api/vault/transfer")
def vault_transfer_item():
    """Transfer an item between two Warriors explicitly through the vault."""
    current = bootstrap(); body = request.get_json(silent=True) or {}
    source = all_warriors().get(body.get("source_id"))
    destination = all_warriors().get(body.get("destination_id"))
    if not source or not destination:
        return jsonify({"error": "Both source and destination Warriors must exist"}), 404
    if source.id == destination.id:
        return jsonify({"error": "Source and destination must be different Warriors"}), 400
    try:
        item = current.vault_transfer(source, destination, str(body.get("item_id", "")),
                                      vault, equip_slot=body.get("equip_slot"))
    except VaultError as exc:
        return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({"status": "transferred", "item": item, "destination_equipment": destination.equipment})


# ------------------------------------------------ unified warrior editor view
@app.get("/api/warriors/<warrior_id>/editor")
def warrior_editor(warrior_id):
    """Curated full-warrior view for the Warrior Studio editor."""
    warrior = all_warriors().get(warrior_id)
    if not warrior:
        return jsonify({"error": "Warrior not found"}), 404
    return jsonify({
        "id": warrior.id,
        "identity": warrior.identity.to_dict(),
        "class": warrior.provenance.get("archetype", "custom"),
        "status": "alive" if warrior.is_alive else "dead",
        "lineage": list(warrior.genome.lineage),
        "genome": warrior.genome.to_dict(),
        "genome_valid": warrior.genome.validate(),
        "behavior_program": warrior.behavior_program,
        "statistics": warrior.statistics,
        "health": warrior.health, "max_health": warrior.max_health,
        "stamina": warrior.stamina, "max_stamina": warrior.max_stamina,
        "mana": warrior.mana, "max_mana": warrior.max_mana,
        "inventory": warrior.inventory,
        "inventory_items": list(warrior.inventory_items.values()),
        "equipment": warrior.equipment,
        "memory": warrior.memory.to_dict(),
        "provenance": warrior.provenance,
    })


@app.get("/api/training-pool")
def get_training_pool():
    bootstrap()
    try: limit = min(200, max(1, int(request.args.get("limit", 50))))
    except ValueError: return jsonify({"error": "limit must be an integer"}), 400
    return jsonify({"total": len(training_pool), "warriors": [
        {"id": w.id, "name": w.identity.name, "archetype": w.provenance.get("archetype", "custom"),
         "generation": w.genome.generation, "alive": w.is_alive}
        for w in training_pool[:limit]
    ]})

@app.post("/api/ludus/adopt")
def adopt_training_warrior():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    warrior_id = body.get("warrior_id")
    warrior = next((w for w in training_pool if w.id == warrior_id), None)
    if not warrior: return jsonify({"error": "Training Warrior not found"}), 404
    try:
        slot = ludus.add(warrior)
        current.remove_warrior(warrior.id)
        try:
            current.add_warrior(warrior)
        except Exception:
            ludus.remove(slot)
            raise
        training_pool.remove(warrior)
        persist_world()
        return jsonify({"status": "adopted", "slot": slot, "warrior": current._warrior_status(warrior)})
    except (ValueError, OverflowError, RuntimeError) as exc: return jsonify({"error": str(exc)}), 400

@app.post("/api/warriors/<warrior_id>/genome")
def import_genome(warrior_id):
    from CORE.genome.genome import Genome
    import json
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    try:
        if "file" in request.files: payload = json.loads(request.files["file"].read())
        else: payload = request.get_json(silent=True) or {}
        genome_data = payload.get("genome", payload)
        genome = Genome.from_dict(genome_data)
        if not genome.validate(): raise ValueError("Genome checksum validation failed")
        warrior.genome = genome
        bootstrap().interpreters[warrior.id] = __import__("INTERPRETER.dcaptn", fromlist=["ΔCaptNInterpreter"]).ΔCaptNInterpreter(warrior)
        persist_world()
        return jsonify({"status": "genome_imported", "warrior_id": warrior.id, "generation": genome.generation})
    except Exception as exc: return jsonify({"error": str(exc)}), 400

@app.post("/api/warriors/<warrior_id>/lineage")
def import_lineage(warrior_id):
    import json
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    try:
        if "file" in request.files: payload = json.loads(request.files["file"].read())
        else: payload = request.get_json(silent=True) or {}
        if payload.get("format") != "warrior_road_life/lineage" or not isinstance(payload.get("lineage"), list):
            raise ValueError("Invalid lineage format")
        warrior.genome.lineage = [str(parent) for parent in payload["lineage"]]
        from CORE.identity.warrior_identity import WarriorIdentity
        warrior.identity = WarriorIdentity(warrior.identity.warrior_id, warrior.identity.name,
                                            warrior.identity.created_at, warrior.identity.seed,
                                            tuple(warrior.genome.lineage))
        warrior.genome.generation = max(0, int(payload.get("generation", warrior.genome.generation)))
        warrior.genome.record_evolution("lineage_import", {"source_warrior_id": payload.get("warrior_id")})
        persist_world()
        return jsonify({"status": "lineage_imported", "warrior_id": warrior.id, "lineage": warrior.genome.lineage})
    except Exception as exc: return jsonify({"error": str(exc)}), 400

@app.post("/api/breed")
def breed_warriors():
    current = bootstrap(); body = request.get_json(silent=True) or {}
    roster = all_warriors()
    parent_a, parent_b = roster.get(body.get("parent_a")), roster.get(body.get("parent_b"))
    if not parent_a or not parent_b: return jsonify({"error": "Both parents must exist"}), 404
    try:
        child = breed(parent_a, parent_b, body.get("name", "DESCENDANT"), mutation_rate=float(body.get("mutation_rate", .05)), evolution_mode=body.get("evolution_mode"), intensity=float(body.get("intensity", .5)))
        slot = ludus.add(child)
        try: current.add_warrior(child)
        except Exception:
            ludus.remove(slot)
            raise
        persist_world()
        return jsonify({"status": "born", "slot": slot, "warrior": current._warrior_status(child)})
    except (ValueError, OverflowError, RuntimeError) as exc: return jsonify({"error": str(exc)}), 400

@app.post("/api/expedition")
def launch_expedition():
    bootstrap(); body = request.get_json(silent=True) or {}
    ids = body.get("warrior_ids", [])
    roster = all_warriors()
    team = [roster.get(wid) for wid in ids]
    if any(w is None for w in team): return jsonify({"error": "Unknown Warrior in expedition team"}), 404
    expeditions.treasury = sim.treasury if sim is not None and hasattr(sim, "treasury") else None
    expeditions.infection_system = sim.infection_system if sim is not None and hasattr(sim, "infection_system") else None
    try: result = expeditions.launch(team, body.get("mission", "ancient_ruins"), int(body.get("steps", 30)))
    except (ValueError, TypeError) as exc: return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify(result)

# ------------------------------------------------ economy · shop · progression · viewer
@app.get("/api/economy")
def economy_status():
    current = bootstrap()
    return jsonify({"gold": current.treasury.gold, "snapshot": current.treasury.snapshot(recent=20)})

# ------------------------------------------------ ecosystem · safe hub · quarantine · social · labs
@app.get("/api/housing")
def housing_status():
    current = bootstrap()
    roster = all_warriors()
    evolution = GenomeEvolution()

    def slot_view(zone):
        slots = []
        for slot_id in sorted(zone.slots):
            warrior = roster.get(zone.slots[slot_id])
            if warrior is None:
                slots.append({"slot": slot_id, "empty": True})
            else:
                view = zone.status(warrior, genome_stability=round(evolution.stability(warrior), 3))
                view["slot"] = slot_id
                slots.append(view)
        return {"capacity": zone.capacity, "occupied": len(zone.slots),
                "free": max(0, zone.capacity - len(zone.slots)), "slots": slots}

    return jsonify({"safe_hub": slot_view(current.housing.safe_hub),
                    "quarantine": slot_view(current.housing.quarantine),
                    "containment_pending": current.housing.containment_pending,
                    "log": current.housing.log[-20:]})

@app.post("/api/housing/admit")
def housing_admit():
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(body.get("warrior_id"))
    if warrior is None:
        return jsonify({"error": "Warrior not found"}), 404
    zone = body.get("zone", "safe_hub")
    try:
        if zone == "quarantine":
            slot = current.housing.move_to_quarantine(warrior)
        else:
            slot = current.housing.move_to_safe_hub(warrior)
    except (CapacityError, TransferError) as exc:
        return jsonify({"error": str(exc)}), 409
    persist_world()
    return jsonify({"ok": True, "zone": zone, "slot": slot})

@app.post("/api/housing/release")
def housing_release():
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(body.get("warrior_id"))
    if warrior is None:
        return jsonify({"error": "Warrior not found"}), 404
    released = current.housing.safe_hub.release(warrior.id) is not None
    released = current.housing.quarantine.release(warrior.id) is not None or released
    if not released:
        return jsonify({"error": "Warrior is not housed"}), 409
    persist_world()
    return jsonify({"ok": True})

@app.get("/api/social_log")
def social_log():
    current = bootstrap()
    log = current.social_sim.social_log
    gladiator = request.args.get("gladiator")
    if gladiator:
        limit = min(200, max(1, int(request.args.get("limit", 50))))
        return jsonify({"entries": log.for_warrior(gladiator, limit=limit)})
    topic = request.args.get("topic")
    query = request.args.get("q")
    limit = min(200, max(1, int(request.args.get("limit", 50))))
    if query or topic:
        found = log.search(query or "", warrior_id=None, topic=topic)
        return jsonify({"entries": found[-limit:]})
    return jsonify({"entries": log.entries[-limit:],
                    "relationships": current.social_sim.relationships.to_dict()})

@app.get("/api/laboratories")
def laboratories():
    current = bootstrap()
    lab_id = request.args.get("lab_id")
    if lab_id:
        lab = current.laboratories.get(lab_id)
        if lab is None:
            return jsonify({"error": "Laboratory not found"}), 404
        return jsonify(lab.to_dict())
    return jsonify({"labs": current.laboratories.list()})

@app.post("/api/laboratories/create")
def laboratory_create():
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Laboratory name required"}), 400
    lab = current.laboratories.create(name, specialization=body.get("specialization", "unspecialized"))
    warrior_id = body.get("warrior_id")
    if warrior_id:
        warrior = all_warriors().get(warrior_id)
        if warrior is None:
            return jsonify({"error": "Warrior not found"}), 404
        current.laboratories.assign(warrior, lab.lab_id)
    persist_world()
    return jsonify({"ok": True, "lab": lab.to_dict()})
@app.post("/api/laboratories/<lab_id>/crossover")
def laboratory_crossover(lab_id):
    """Manual crossover performed inside a laboratory.

    Pick two parents and an evolution mode; the lab breeds the offspring,
    adds it to the Ludus, and records the experiment in the lab history.
    Body: {parent_a, parent_b, name?, evolution_mode?, intensity?, mutation_rate?}
    """
    current = bootstrap()
    lab = current.laboratories.get(lab_id)
    if lab is None:
        return jsonify({"error": "Laboratory not found"}), 404
    body = request.get_json(silent=True) or {}
    roster = all_warriors()
    parent_a = roster.get(body.get("parent_a"))
    parent_b = roster.get(body.get("parent_b"))
    if not parent_a or not parent_b:
        return jsonify({"error": "Both parents must exist"}), 404
    if parent_a.id == parent_b.id:
        return jsonify({"error": "A Warrior cannot crossover with itself"}), 400
    try:
        child = breed(parent_a, parent_b, body.get("name", "LAB_DESCENDANT"),
                      mutation_rate=float(body.get("mutation_rate", .05)),
                      evolution_mode=body.get("evolution_mode"),
                      intensity=float(body.get("intensity", .5)))
    except (ValueError, OverflowError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        slot = ludus.add(child)
    except (ValueError, OverflowError) as exc:
        return jsonify({"error": f"Offspring could not join the Ludus: {exc}"}), 400
    try:
        current.add_warrior(child)
    except Exception:
        ludus.remove(slot)
        raise
    entry = lab.record("manual_crossover", child.id, "offspring_created",
                       {"parent_a": parent_a.id, "parent_b": parent_b.id,
                        "parent_a_name": parent_a.identity.name,
                        "parent_b_name": parent_b.identity.name,
                        "evolution_mode": body.get("evolution_mode") or "default",
                        "intensity": float(body.get("intensity", .5)),
                        "child_name": child.identity.name},
                       genome_version=child.genome.version)
    persist_world()
    return jsonify({"status": "born", "slot": slot, "lab_id": lab_id,
                    "warrior": current._warrior_status(child), "lab_entry": entry})

@app.get("/api/shop")
def shop_overview():
    current = bootstrap()
    payload: dict = {"gold": current.treasury.gold, "stock": current.shop.stock(),
                     "whisper_unlocked": current.shop.whisper_unlocked}
    if current.shop.whisper_unlocked:
        payload["secret_stock"] = current.shop.secret_stock()
    warrior_id = request.args.get("warrior_id")
    if warrior_id:
        warrior = all_warriors().get(warrior_id)
        if not warrior: return jsonify({"error": "Warrior not found"}), 404
        sellable = []
        for item_id in current.shop.sellable_item_ids(warrior):
            data = warrior.inventory_items[item_id]
            value = int(data.get("value", 0) or 0)
            sellable.append({"item_id": item_id, "name": data.get("name", "Item"),
                            "rarity": data.get("rarity", "Common"), "value": value,
                            "category": data.get("category") or data.get("item_type"),
                            "stack_size": data.get("stack_size", 1), "sell_price": sell_price(value)})
        payload["sellable"] = sellable
    return jsonify(payload)

@app.post("/api/shop/buy")
def shop_buy():
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(str(body.get("warrior_id", "")))
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    try:
        quantity = int(body.get("quantity", 1))
        result = current.shop.buy(warrior, str(body.get("catalog_id", "")), quantity)
    except KeyError:
        return jsonify({"error": "Unknown catalog item"}), 404
    except (ShopError, EconomyError) as exc:
        return jsonify({"error": str(exc)}), 400
    except (TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid request: {exc}"}), 400
    persist_world()
    return jsonify(result)

@app.post("/api/shop/sell")
def shop_sell():
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(str(body.get("warrior_id", "")))
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    try:
        result = current.shop.sell(warrior, str(body.get("item_id", "")))
    except (ShopError, EconomyError) as exc:
        return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify(result)
# ------------------------------------------------ the whisperer (secret stock)
@app.post("/api/shop/whisper")
def shop_whisper():
    """Say the hidden passphrase to the hooded whisperer by the back wall.
    The correct words reveal the secret stock (Legendary items)."""
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    result = current.shop.whisper(str(body.get("passphrase", "")))
    persist_world()
    return jsonify(result)
@app.post("/api/shop/buy-secret")
def shop_buy_secret():
    """Buy from the secret stock. Requires the whisperer to be appeased."""
    current = bootstrap()
    if not current.shop.whisper_unlocked:
        return jsonify({"error": "The whisperer has not revealed the secret stock yet"}), 403
    body = request.get_json(silent=True) or {}
    warrior = all_warriors().get(str(body.get("warrior_id", "")))
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    try:
        quantity = int(body.get("quantity", 1))
        result = current.shop.buy_secret(warrior, str(body.get("catalog_id", "")), quantity)
    except KeyError:
        return jsonify({"error": "Unknown catalog item"}), 404
    except (ShopError, EconomyError) as exc:
        return jsonify({"error": str(exc)}), 400
    except (TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid request: {exc}"}), 400
    persist_world()
    return jsonify(result)
# ------------------------------------------------ mines
@app.post("/api/mine")
def launch_mine():
    """Send a crew of 1-5 Warriors down the mine shafts.

    Each dug step strikes an event: ore vein (gold value), empty rock, gas
    pocket (injury), cave-in (injury or death), rare gem. Ore value is
    deposited to the treasury with source="mining". Deterministic per call.
    """
    current = bootstrap()
    body = request.get_json(silent=True) or {}
    ids = body.get("warrior_ids", [])
    roster = all_warriors()
    team = [roster.get(wid) for wid in ids]
    if any(w is None for w in team):
        return jsonify({"error": "Unknown Warrior in mining crew"}), 404
    mining = MineExpedition(seed=current.rng.randrange(1, 2**31))
    try:
        result = mining.mine(team, int(body.get("depth", 20)))
    except MineError as exc:
        return jsonify({"error": str(exc)}), 400
    except (TypeError, ValueError) as exc:
        return jsonify({"error": f"Invalid request: {exc}"}), 400
    if result["gold_value"] > 0:
        current.treasury.deposit(result["gold_value"], source="mining",
                                 note=f"Mine haul: {len(result['survivors'])} survivor(s)")
    result["gold"] = current.treasury.gold
    persist_world()
    return jsonify(result)

@app.post("/api/warriors/<warrior_id>/use-item")
def use_warrior_item(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    body = request.get_json(silent=True) or {}
    result = warrior.use_potion(str(body.get("item_id", "")))
    if not result.get("success"): return jsonify(result), 400
    persist_world()
    return jsonify(result)

@app.get("/api/warriors/<warrior_id>/progression")
def warrior_progression(warrior_id):
    warrior = all_warriors().get(warrior_id)
    if not warrior: return jsonify({"error": "Warrior not found"}), 404
    return jsonify(warrior.progression_summary())

@app.get("/api/viewer/arena")
def arena_viewer():
    current = bootstrap()
    return jsonify({"ascii": current.render(), "step": current.step, "generation": current.generation,
                    "gold": current.treasury.gold,
                    "warriors_alive": sum(1 for w in current.warriors if w.is_alive),
                    "enemies_alive": sum(1 for e in current.enemies if e.is_alive)})

# --- Genome Discovery: isolated AI research mode ---------------------------
# Fully isolated from the live game: its own sandbox, its own storage file, and
# it never touches world.json / the Ludus roster / the Shared Vault. The single
# controlled bridge back to the real game is the explicit import-to-ludus route.
_genome_discovery_sandbox_instance = None


def _genome_discovery_sandbox():
    """Lazily create the isolated Genome Discovery sandbox (import kept lazy so the
    AI research module stays optional and isolated from the core app import graph)."""
    global _genome_discovery_sandbox_instance
    if _genome_discovery_sandbox_instance is None:
        from AI_RESEARCH import GenomeDiscoverySandbox
        _genome_discovery_sandbox_instance = GenomeDiscoverySandbox()
    return _genome_discovery_sandbox_instance


@app.get("/api/genome-discovery/status")
def genome_discovery_status():
    return jsonify(_genome_discovery_sandbox().status())


@app.get("/api/genome-discovery/results")
def genome_discovery_results():
    sandbox = _genome_discovery_sandbox()
    return jsonify({"genomes": sandbox.list_summaries(), "count": len(sandbox.discovered)})


@app.post("/api/genome-discovery/farm")
def genome_discovery_farm():
    from AI_RESEARCH import LLMUnavailable, SandboxError
    body = request.get_json(silent=True) or {}
    brief = str(body.get("brief", ""))
    try:
        count = int(body.get("count", 1))
    except (TypeError, ValueError):
        return jsonify({"error": "count must be an integer"}), 400
    provider = body.get("provider") or None          # optional override: lmstudio|openrouter|none
    deterministic = bool(body.get("deterministic", False))  # explicit option, not a fallback
    sandbox = _genome_discovery_sandbox()
    try:
        results = sandbox.discover(brief=brief, count=count, provider=provider,
                                   deterministic=deterministic)
    except LLMUnavailable as exc:
        # LLM offline/unconfigured and deterministic not enabled -> clear, honest error.
        return jsonify({"error": str(exc), "llm_offline": True}), 503
    except SandboxError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({"status": "farmed", "count": len(results),
                    "genomes": [r.summary() for r in results]})


@app.post("/api/genome-discovery/import-to-ludus")
def genome_discovery_import_to_ludus():
    """The ONE controlled bridge: import a discovered genome into the real Ludus.

    This is the only place AI research output crosses into the live game, and it is
    gated behind an explicit player action. The imported warrior carries its
    genome-discovery provenance so its isolated origin is recorded.
    """
    body = request.get_json(silent=True) or {}
    genome_id = str(body.get("genome_id", ""))
    sandbox = _genome_discovery_sandbox()
    record = sandbox.get(genome_id)
    if record is None:
        return jsonify({"error": "Discovered genome not found"}), 404
    if not record.genome_valid or not record.program_valid:
        return jsonify({"error": "Discovered genome failed validation; cannot import"}), 400
    # Rebuild the warrior deterministically from the stored spec (same seed -> same genome).
    try:
        from CORE.genome.raid_traits import build_raid_genome
        from CORE.identity.warrior_identity import create_warrior_id
        from CORE.memory.memory import WarriorMemory
        from CORE.warrior import Warrior
        genome = build_raid_genome(record.trait_spec, seed=record.seed, generation=record.generation)
        if not genome.validate():
            return jsonify({"error": "Rebuilt genome checksum invalid"}), 400
        warrior = Warrior(create_warrior_id(record.name.upper(), record.seed), genome,
                          WarriorMemory(), behavior_program=record.behavior_program)
        warrior.provenance = {
            "origin": "genome_discovery", "archetype": record.archetype,
            "genome_discovery_id": record.genome_id,
            "genome_discovery_source": record.source, "isolation": "genome_discovery",
        }
    except Exception as exc:
        return jsonify({"error": f"Could not rebuild warrior: {exc}"}), 400
    current = bootstrap()
    slot = None
    try:
        slot = ludus.add(warrior)
        current.add_warrior(warrior)
    except (ValueError, OverflowError, RuntimeError) as exc:
        if slot is not None:
            try:
                ludus.remove(slot)
            except Exception:
                pass
        return jsonify({"error": str(exc)}), 400
    persist_world()
    return jsonify({"status": "imported_to_ludus", "genome_id": record.genome_id,
                    "warrior_id": warrior.id, "slot": slot, "provenance": warrior.provenance})


# --- AI Arena: isolated combat-testing arena for the AI mode -----------------
# Lets you test combatants against bots or against each other while developing AI
# behavior. Fully isolated from the live game: its own Simulation per match, its
# own storage file, and it never touches world.json / the Ludus roster / the Vault.
_ai_arena_instance = None


def _ai_arena():
    """Lazily create the isolated AI arena (import kept lazy so the AI research
    module stays optional and isolated from the core app import graph)."""
    global _ai_arena_instance
    if _ai_arena_instance is None:
        from AI_RESEARCH import AIArena
        _ai_arena_instance = AIArena()
    return _ai_arena_instance


def _discovered_combatants() -> list:
    """Surface VALID discovered genomes as fieldable custom combatants so they can
    be tested in the arena. Invalid ones are skipped (they would fail to build)."""
    try:
        sandbox = _genome_discovery_sandbox()
    except Exception:
        return []
    out = []
    for record in sandbox.discovered:
        if not record.genome_valid or not record.program_valid:
            continue
        out.append({
            "kind": "custom", "name": record.name, "traits": record.trait_spec,
            "behavior_program": record.behavior_program, "source": "discovered",
            "genome_id": record.genome_id, "archetype": record.archetype,
        })
    return out


@app.get("/ai-arena")
def ai_arena_page():
    """The second-window AI arena page (opened from the main UI via window.open)."""
    return render_template("ai_arena.html")


@app.get("/api/ai-arena/status")
def ai_arena_status():
    arena = _ai_arena()
    return jsonify({
        "status": arena.status(),
        "bots": arena.bot_catalog(),
        "discovered": _discovered_combatants(),
    })


@app.get("/api/ai-arena/matches")
def ai_arena_matches():
    limit = request.args.get("limit", 50, type=int)
    return jsonify({"matches": _ai_arena().list_matches(limit=limit)})


@app.post("/api/ai-arena/match")
def ai_arena_match():
    """Fight combatant A vs combatant B (bots or custom combatants)."""
    from AI_RESEARCH import ArenaError
    body = request.get_json(silent=True) or {}
    spec_a = body.get("a") or {}
    spec_b = body.get("b") or {}
    if not spec_a or not spec_b:
        return jsonify({"error": "Provide combatant 'a' and 'b'"}), 400
    try:
        result = _ai_arena().run_match(
            spec_a, spec_b, seed=body.get("seed"), step_cap=body.get("step_cap"),
            include_ascii=bool(body.get("include_ascii", False)))
    except ArenaError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:  # defensive: never 500 on a bad match request
        return jsonify({"error": f"Match failed: {exc}"}), 400
    return jsonify(result)


@app.post("/api/ai-arena/round-robin")
def ai_arena_round_robin():
    """Round-robin tournament: every combatant fights every other once."""
    from AI_RESEARCH import ArenaError
    body = request.get_json(silent=True) or {}
    combatants = body.get("combatants") or []
    if not isinstance(combatants, list) or len(combatants) < 2:
        return jsonify({"error": "Provide at least 2 combatants"}), 400
    try:
        result = _ai_arena().run_round_robin(
            combatants, seed=body.get("seed"), step_cap=body.get("step_cap"))
    except ArenaError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return jsonify({"error": f"Tournament failed: {exc}"}), 400
    return jsonify(result)


@app.errorhandler(413)
def request_too_large(_error): return jsonify({"error": "Upload exceeds 50 MB"}), 413

if __name__ == "__main__":
    bootstrap()
    # Local-only by default; set WARRIOR_HOST explicitly if remote access is intended.
    app.run(host=os.environ.get("WARRIOR_HOST", "127.0.0.1"), port=int(os.environ.get("WARRIOR_PORT", "5000")), debug=False)
