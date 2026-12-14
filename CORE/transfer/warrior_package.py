"""Portable, integrity-checked Warrior import/export packages."""
from __future__ import annotations
import hashlib, json, zipfile, io, uuid
from CORE.warrior import Warrior
from CORE.identity.warrior_identity import create_warrior_id, WarriorIdentity

FORMAT = "warrior_road_life/warriorpack"
VERSION = 1

class WarriorPackageError(ValueError): pass

class WarriorPackageManager:
    @staticmethod
    def _remap_cloned_items(warrior: Warrior) -> None:
        remap = {}
        new_records = {}
        for old_id, original in warrior.inventory_items.items():
            record = dict(original)
            new_id = str(uuid.uuid4())
            remap[old_id] = new_id
            record["item_id"] = new_id
            previous_owner = record.get("current_owner_id")
            record["current_owner_id"] = warrior.id
            record.setdefault("owner_history", []).append({"from": previous_owner or "IMPORTED", "to": warrior.id, "timestamp": "clone-import"})
            new_records[new_id] = record
        warrior.inventory_items = new_records
        warrior.equipment = {slot: remap.get(item_id, item_id) for slot, item_id in warrior.equipment.items()}

    @staticmethod
    def export_bytes(warrior: Warrior) -> bytes:
        payload = json.dumps(warrior.to_dict(), sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest = {"format": FORMAT, "version": VERSION, "warrior_id": warrior.id,
                    "files": {"warrior.json": hashlib.sha256(payload).hexdigest()}}
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))
            archive.writestr("warrior.json", payload)
        return buffer.getvalue()

    @staticmethod
    def import_bytes(data: bytes, mode: str = "clone") -> Warrior:
        if len(data) > 50 * 1024 * 1024: raise WarriorPackageError("Package exceeds 50 MB limit")
        try:
            with zipfile.ZipFile(io.BytesIO(data), "r") as archive:
                member_names = archive.namelist()
                names = set(member_names)
                if len(member_names) != 2 or names != {"manifest.json", "warrior.json"}:
                    raise WarriorPackageError("Unexpected or missing package members")
                if archive.getinfo("manifest.json").file_size > 1024 * 1024 or archive.getinfo("warrior.json").file_size > 50 * 1024 * 1024:
                    raise WarriorPackageError("Uncompressed package member exceeds size limit")
                manifest = json.loads(archive.read("manifest.json"))
                payload = archive.read("warrior.json")
        except (zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
            raise WarriorPackageError(f"Invalid Warrior package: {exc}") from exc
        if not isinstance(manifest, dict):
            raise WarriorPackageError("Malformed package manifest")
        if manifest.get("format") != FORMAT or manifest.get("version") != VERSION:
            raise WarriorPackageError("Unsupported Warrior package format/version")
        files = manifest.get("files")
        if not isinstance(files, dict):
            raise WarriorPackageError("Malformed package manifest file map")
        expected = files.get("warrior.json")
        if not expected or hashlib.sha256(payload).hexdigest() != expected:
            raise WarriorPackageError("Warrior package checksum mismatch")
        try: warrior = Warrior.from_dict(json.loads(payload))
        except Exception as exc: raise WarriorPackageError(f"Invalid Warrior data: {exc}") from exc
        if not warrior.genome.validate(): raise WarriorPackageError("Imported genome checksum is invalid")
        if manifest.get("warrior_id") != warrior.id: raise WarriorPackageError("Manifest identity does not match Warrior payload")
        if mode not in {"clone", "restore"}: raise WarriorPackageError("mode must be clone or restore")
        source_id = warrior.id
        if mode == "clone":
            new_identity = create_warrior_id(warrior.identity.name, warrior.identity.seed)
            warrior.identity = WarriorIdentity(new_identity.warrior_id, new_identity.name, new_identity.created_at,
                                               new_identity.seed, tuple(warrior.identity.lineage))
            WarriorPackageManager._remap_cloned_items(warrior)
            warrior.provenance = {**warrior.provenance, "imported_from": source_id, "import_mode": "clone"}
        else:
            warrior.provenance = {**warrior.provenance, "imported_from": source_id, "import_mode": "restore"}
        return warrior

    @staticmethod
    def export_json(warrior: Warrior) -> dict:
        return {"format": "warrior_road_life/warrior", "version": 1, "warrior": warrior.to_dict()}

    @staticmethod
    def import_json(data: dict, mode: str = "clone") -> Warrior:
        if not isinstance(data, dict):
            raise WarriorPackageError("Warrior JSON payload must be an object")
        if data.get("format") != "warrior_road_life/warrior" or data.get("version") != 1:
            raise WarriorPackageError("Unsupported Warrior JSON format")
        # Support both the current nested export and the original flat UI export.
        payload = data.get("warrior")
        if payload is None and "identity" in data and "genome" in data:
            payload = {
                "identity": data["identity"], "genome": data["genome"],
                "memory": data.get("memory", {}), "statistics": data.get("stats", {}),
                "health": data.get("health", 100), "max_health": data.get("max_health", 100),
                "inventory_items": data.get("inventory_items", {}),
                "stamina": data.get("stamina", 100), "max_stamina": data.get("max_stamina", 100),
                "mana": data.get("mana", 50), "max_mana": data.get("max_mana", 50),
                "position": data.get("position", [1, 1]), "inventory": data.get("inventory", {}),
                "equipment": data.get("equipment", {}), "is_alive": data.get("is_alive", True),
                "lineage": data.get("lineage", []),
            }
        if not isinstance(payload, dict): raise WarriorPackageError("Warrior payload is missing")
        warrior = Warrior.from_dict(payload)
        if not warrior.genome.validate(): raise WarriorPackageError("Imported genome checksum is invalid")
        source_id = warrior.id
        if mode == "clone":
            new_identity = create_warrior_id(warrior.identity.name, warrior.identity.seed)
            warrior.identity = WarriorIdentity(new_identity.warrior_id, new_identity.name, new_identity.created_at,
                                               new_identity.seed, tuple(warrior.identity.lineage))
            WarriorPackageManager._remap_cloned_items(warrior)
        elif mode != "restore": raise WarriorPackageError("mode must be clone or restore")
        warrior.provenance = {**warrior.provenance, "imported_from": source_id, "import_mode": mode}
        return warrior
