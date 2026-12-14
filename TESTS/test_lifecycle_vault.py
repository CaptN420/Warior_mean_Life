"""Regression tests for the Warrior lifecycle, shared Ludus vault, death tracking,
recruitment, and the new REST endpoints.

Covers the gaps identified in the audit: warrior deletion with confirmation,
dead-warrior management, the shared vault (atomic, no duplication / no loss /
no negative quantities), explicit death-cause tracking, recruitment with unique
IDs, and backward-compatible world-state persistence.
"""
import json

import pytest

from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.persistence.world_state import WorldStateStore
from CORE.ludus import Ludus
from CORE.vault import SharedVault, VaultError
from CORE.warrior import Warrior
from EQUIPMENT.inventory.item import Item
from EQUIPMENT.loot.loot_system import LootSystem
from WORLD.arena.arena import Arena
from WORLD.arena.combat_engine import CombatEngine
from simulate import Simulation


def make_warrior(name="LIFE", seed=7):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def _give_item(warrior, name="Test Blade", item_type="WEAPON", damage=10.0):
    item = Item(name, item_type, damage=damage, current_owner_id=warrior.id)
    warrior.inventory_items[item.item_id] = item.to_dict()
    warrior.inventory[item.name] = warrior.inventory.get(item.name, 0) + 1
    return item


# ------------------------------------------------------------------ vault unit
def test_vault_store_withdraw_roundtrip_is_lossless_and_duplicate_safe():
    sim = Simulation(seed=11)
    warrior = sim.create_warrior("HOLDER", 1, "adaptive")
    sim.add_warrior(warrior)
    vault = SharedVault()
    item = _give_item(warrior, "Vault Sword")

    sim.vault_store(warrior, item.item_id, vault)
    assert item.item_id not in warrior.inventory_items
    assert warrior.inventory.get("Vault Sword", 0) == 0
    assert vault.contains(item.item_id) and vault.count() == 1

    # A duplicate item_id must be rejected, never silently doubled.
    with pytest.raises(VaultError):
        vault.store(item.to_dict())

    sim.vault_withdraw(warrior, item.item_id, vault)
    assert item.item_id in warrior.inventory_items
    assert warrior.inventory["Vault Sword"] == 1
    assert not vault.contains(item.item_id)

    # Withdrawing an absent item raises (no negative quantity, no silent loss).
    with pytest.raises(VaultError):
        sim.vault_withdraw(warrior, "does-not-exist", vault)


def test_vault_transfer_moves_item_between_warriors_and_updates_owner():
    sim = Simulation(seed=12)
    source = sim.create_warrior("SRC", 1, "adaptive")
    destination = sim.create_warrior("DST", 2, "adaptive")
    sim.add_warrior(source); sim.add_warrior(destination)
    vault = SharedVault()
    item = _give_item(source, "Transfer Blade", damage=8)

    sim.vault_transfer(source, destination, item.item_id, vault)
    assert item.item_id not in source.inventory_items
    assert item.item_id in destination.inventory_items
    assert not vault.contains(item.item_id)
    assert sim.inventory_manager.world_items[item.item_id].current_owner_id == destination.id


def test_vault_search_filter_and_sort_are_read_only():
    vault = SharedVault()
    vault.store({"item_id": "a", "name": "Alpha Blade", "item_type": "WEAPON", "rarity": "Rare", "damage": 10})
    vault.store({"item_id": "b", "name": "Beta Armor", "item_type": "ARMOR", "rarity": "Common", "damage": 5})
    vault.store({"item_id": "c", "name": "Gamma Staff", "item_type": "MAGIC", "rarity": "Epic", "damage": 20})

    assert [i["item_id"] for i in vault.list_items(search="alpha")] == ["a"]
    assert [i["item_id"] for i in vault.list_items(item_type="WEAPON")] == ["a"]
    assert [i["item_id"] for i in vault.list_items(rarity="epic")] == ["c"]
    assert vault.list_items(sort_by="damage", descending=True)[0]["item_id"] == "c"
    summary = vault.summary()
    assert summary["total"] == 3 and summary["by_type"]["WEAPON"] == 1
    # Listing must not mutate the vault.
    assert vault.count() == 3


# ------------------------------------------------------------------ deletion unit
def test_delete_warrior_disposes_items_to_vault_and_spares_unrelated_warriors():
    sim = Simulation(seed=13)
    doomed = sim.create_warrior("DOOMED", 1, "adaptive")
    spared = sim.create_warrior("SPARED", 2, "adaptive")
    sim.add_warrior(doomed); sim.add_warrior(spared)
    vault = SharedVault()
    item = _give_item(doomed, "Doomed Blade")

    result = sim.delete_warrior(doomed.id, vault=vault, disposal="vault")
    assert result is not None
    assert all(w.id != doomed.id for w in sim.warriors + sim.enemies)
    assert any(w.id == spared.id for w in sim.warriors)  # unrelated warrior untouched
    assert vault.contains(item.item_id)  # equipment preserved, never lost or gifted to an ally
    assert item.item_id not in doomed.inventory_items
    assert doomed.equipment == {} and doomed.inventory == {}


def test_delete_warrior_destroy_mode_removes_items_and_returns_none_for_unknown():
    sim = Simulation(seed=14)
    doomed = sim.create_warrior("DOOMED", 1, "adaptive")
    sim.add_warrior(doomed)
    item = _give_item(doomed, "Burned Blade")
    result = sim.delete_warrior(doomed.id, disposal="destroy")
    assert result["disposal"]["destroyed"] == [item.item_id]
    assert item.item_id not in sim.inventory_manager.world_items
    assert sim.delete_warrior("nobody-here") is None


# ------------------------------------------------------------------ death tracking
def test_death_cause_is_recorded_on_the_victim():
    engine = CombatEngine(Arena(10, 10), seed=5)
    attacker = make_warrior("KILLER", 1)
    victim = make_warrior("VICTIM", 2)
    attacker.position, victim.position = (2, 2), (3, 2)
    victim.health = 1.0  # any hit is lethal
    result = engine.execute_attack(attacker, victim)
    assert result["success"] and not victim.is_alive
    death = victim.statistics.get("death_info")
    assert death is not None
    assert death["killer_id"] == attacker.id
    assert death["cause"] == "ATTACK"


def test_death_does_not_give_equipment_to_an_ally():
    sim = Simulation(seed=21)
    fallen = sim.create_warrior("FALLEN", 1, "adaptive")
    ally = sim.create_warrior("ALLY", 2, "adaptive")
    sim.add_warrior(fallen); sim.add_warrior(ally)
    item = _give_item(fallen, "Fallen Blade")
    # Register in the world so ownership tracking is meaningful (owner already fallen.id).
    sim.inventory_manager.register_item(item)
    fallen.health = 0; fallen.is_alive = False
    loot = LootSystem(sim.inventory_manager, {"loot_on": True, "death_drop_pct": 1.0}, seed=22)
    dropped = loot.handle_death(fallen)
    assert item.item_id in dropped
    assert item.item_id not in ally.inventory_items  # never handed to an ally
    owner = sim.inventory_manager.world_items[item.item_id].current_owner_id
    assert owner == "WORLD" and owner != ally.id  # dropped to the world, not an ally


# ------------------------------------------------------------------ persistence
def test_world_state_persists_vault_and_deletion_log(tmp_path):
    sim = Simulation(seed=15)
    warrior = sim.create_warrior("PERSIST", 1, "adaptive")
    sim.add_warrior(warrior)
    ludus = Ludus(2); ludus.add(warrior, 1)
    vault = SharedVault()
    vault.store({"item_id": "x1", "name": "Stored Blade", "item_type": "WEAPON"})
    deleted = [{"warrior_id": "gone", "name": "GONE", "deleted_at": 0.0}]
    path = tmp_path / "world.json"
    WorldStateStore.save(path, sim, ludus, [], vault=vault, deleted_log=deleted)

    r_sim, r_ludus, r_pool, r_vault, r_deleted = WorldStateStore.load_full(path)
    assert r_vault.contains("x1")
    assert r_deleted == deleted
    # Backward-compatible loader still returns the original 3-tuple.
    b_sim, b_ludus, b_pool = WorldStateStore.load(path)
    assert b_sim.step == 0 and b_ludus.get(1).id == warrior.id


def test_legacy_save_without_vault_loads_empty_vault(tmp_path):
    sim = Simulation(seed=16)
    warrior = sim.create_warrior("LEGACY", 1, "adaptive")
    sim.add_warrior(warrior)
    ludus = Ludus(2); ludus.add(warrior, 1)
    legacy = {
        "format": "warrior_road_life/world", "version": 1,
        "arena": {"width": 20, "height": 20}, "step": 0, "generation": 0,
        "warriors": [warrior.to_dict()], "enemies": [], "training_pool": [],
        "training_pool_ids": [], "ludus": ludus.to_dict(),
    }
    path = tmp_path / "legacy.json"
    path.write_text(json.dumps(legacy))
    _sim, _ludus, _pool, vault, deleted = WorldStateStore.load_full(path)
    assert vault.count() == 0
    assert deleted == []


# ------------------------------------------------------------------ REST endpoints
def _reset_app(tmp_path, monkeypatch):
    pytest.importorskip("flask")
    import main as app_module
    monkeypatch.setattr(app_module, "DATA_FILE", tmp_path / "world.json")
    app_module.sim = None
    app_module.training_pool = []
    app_module.ludus = app_module.Ludus(initial_slots=5)
    app_module.vault = app_module.SharedVault()
    app_module.deleted_log = []
    return app_module, app_module.app.test_client()


def test_api_recruit_creates_unique_warriors_in_ludus(tmp_path, monkeypatch):
    _app, client = _reset_app(tmp_path, monkeypatch)
    first = client.post("/api/recruit", json={"name": "RECRUIT_A", "archetype": "guardian"})
    second = client.post("/api/recruit", json={"name": "RECRUIT_B", "archetype": "berserker"})
    assert first.status_code == 201, first.get_json()
    assert second.status_code == 201, second.get_json()
    id_a = first.get_json()["warrior"]["id"]
    id_b = second.get_json()["warrior"]["id"]
    assert id_a != id_b  # unique, stable IDs
    assert first.get_json()["warrior"]["name"] == "RECRUIT_A"
    bad = client.post("/api/recruit", json={"name": "X", "archetype": "not_a_real_archetype"})
    assert bad.status_code == 400


def test_api_delete_requires_confirmation_and_updates_roster(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    created = client.post("/api/recruit", json={"name": "TO_DELETE", "archetype": "adaptive"})
    wid = created.get_json()["warrior"]["id"]

    assert client.delete(f"/api/warriors/{wid}", json={}).status_code == 400  # no confirmation
    assert client.delete(f"/api/warriors/{wid}", json={"confirm": "wrong"}).status_code == 400
    ok = client.delete(f"/api/warriors/{wid}", json={"confirm": wid, "disposal": "vault"})
    assert ok.status_code == 200, ok.get_json()

    assert client.get(f"/api/warriors/{wid}").status_code == 404  # gone from roster
    assert any(entry["warrior_id"] == wid for entry in app_module.deleted_log)  # lineage log kept
    # An unrelated default warrior must survive the deletion.
    assert client.get("/api/warriors").get_json()["slots"]  # roster still populated


def test_api_dead_warriors_lists_deceased_with_death_facts(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    victim = current.warriors[0]
    victim.health = 0; victim.is_alive = False
    victim.statistics["death_info"] = {"killer_name": "RAVAGER", "cause": "ATTACK"}
    resp = client.get("/api/dead-warriors")
    assert resp.status_code == 200
    entries = resp.get_json()["dead_warriors"]
    match = next(e for e in entries if e["id"] == victim.id)
    assert match["death_info"]["killer_name"] == "RAVAGER"
    assert match["genome_valid"] is True


def test_api_vault_store_and_withdraw(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    warrior = current.warriors[0]
    item = _give_item(warrior, "Store Blade")

    store = client.post("/api/vault/store", json={"warrior_id": warrior.id, "item_id": item.item_id})
    assert store.status_code == 200, store.get_json()
    assert item.item_id not in warrior.inventory_items
    assert app_module.vault.contains(item.item_id)

    listing = client.get("/api/vault")
    assert listing.status_code == 200
    assert any(i["item_id"] == item.item_id for i in listing.get_json()["vault"])

    withdraw = client.post("/api/vault/withdraw", json={"warrior_id": warrior.id, "item_id": item.item_id})
    assert withdraw.status_code == 200
    assert item.item_id in warrior.inventory_items
    assert not app_module.vault.contains(item.item_id)

    missing = client.post("/api/vault/withdraw", json={"warrior_id": warrior.id, "item_id": "nope"})
    assert missing.status_code == 400


def test_api_vault_transfer_between_warriors(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    source, destination = current.warriors[0], current.warriors[1]
    item = _give_item(source, "Transfer Blade")

    transfer = client.post("/api/vault/transfer", json={
        "source_id": source.id, "destination_id": destination.id, "item_id": item.item_id})
    assert transfer.status_code == 200, transfer.get_json()
    assert item.item_id not in source.inventory_items
    assert item.item_id in destination.inventory_items
    assert not app_module.vault.contains(item.item_id)

    # Same source and destination is rejected.
    same = client.post("/api/vault/transfer", json={
        "source_id": source.id, "destination_id": source.id, "item_id": "whatever"})
    assert same.status_code == 400


def test_api_editor_returns_full_warrior_view(tmp_path, monkeypatch):
    _app, client = _reset_app(tmp_path, monkeypatch)
    current = _app.bootstrap()
    wid = current.warriors[0].id
    resp = client.get(f"/api/warriors/{wid}/editor")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["id"] == wid
    assert data["genome_valid"] is True
    for key in ("genome", "behavior_program", "memory", "statistics", "inventory_items", "equipment", "lineage"):
        assert key in data
    assert client.get("/api/warriors/nonexistent/editor").status_code == 404