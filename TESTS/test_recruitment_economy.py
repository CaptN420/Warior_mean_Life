"""Money-system tests (master prompt economy section).

Covers the economic split: recruiting a wild gladiator costs gold (base 50 +
bonuses for level/combat stats/special traits/generation), while the Generation
Factory (crossover, breeding, genetic experiments) stays 100% free. Also
verifies atomic gold handling, ledger recording, the recruitment life-history
event, and that existing gladiators/genomes remain intact.
"""
import pytest

from CORE.economy import InsufficientGoldError
from CORE.recruitment import recruitment_price, get_recruit_config, DEFAULT_CONFIG
from EVOLUTION.crossover import CROSSOVER_MODES
from simulate import Simulation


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


# ---------------------------------------------------------------- pricing unit
def test_recruitment_price_base_and_itemized_breakdown():
    sim = Simulation(seed=31)
    warrior = sim.create_warrior("PRICE", 1, "adaptive")
    price = recruitment_price(warrior)
    assert price["base"] == DEFAULT_CONFIG["base_price"] == 50
    assert price["total"] == price["base"] + sum(price["bonuses"].values())
    assert price["total"] >= price["base"]
    # Breakdown always opens with the base entry and is internally consistent.
    assert price["breakdown"][0]["reason"] == "Base recruitment"
    assert sum(b["amount"] for b in price["breakdown"]) == price["total"]


def test_recruitment_price_reflects_configured_bonuses():
    sim = Simulation(seed=32)
    warrior = sim.create_warrior("BONUS", 1, "adaptive")
    # Boost combat + special traits so both bonuses trigger.
    warrior.genome.get_trait("strength").value = 1.0
    warrior.genome.get_trait("agility").value = 0.9
    cfg = dict(DEFAULT_CONFIG)
    cfg["base_price"] = 100
    cfg["stat_bonus"] = 10
    cfg["trait_bonus"] = 20
    price = recruitment_price(warrior, config=cfg)
    assert price["base"] == 100
    assert price["bonuses"].get("combat_stats", 0) > 0
    assert price["bonuses"].get("special_traits", 0) > 0
    assert price["total"] == price["base"] + sum(price["bonuses"].values())


def test_recruitment_config_is_env_overridable(monkeypatch):
    monkeypatch.setenv("RECRUIT_BASE_PRICE", "77")
    cfg = get_recruit_config()
    assert cfg["base_price"] == 77
    # Non-numeric override falls back to the default, never crashes.
    monkeypatch.setenv("RECRUIT_LEVEL_BONUS", "not-a-number")
    cfg = get_recruit_config()
    assert cfg["level_bonus"] == DEFAULT_CONFIG["level_bonus"]


# ---------------------------------------------------------------- recruitment cost
def test_api_recruit_deducts_gold_and_records_transaction(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    gold_before = current.treasury.gold
    resp = client.post("/api/recruit", json={"name": "PAID_RECRUIT", "archetype": "guardian"})
    assert resp.status_code == 201, resp.get_json()
    data = resp.get_json()
    cost = data["cost"]
    assert cost >= DEFAULT_CONFIG["base_price"]
    # Gold was deducted exactly by the computed cost.
    assert current.treasury.gold == gold_before - cost
    assert data["gold"] == current.treasury.gold
    # The transaction is recorded in the ledger with a running balance.
    recruit_entries = [e for e in current.treasury.ledger if e["source"] == "recruit"]
    assert len(recruit_entries) == 1
    assert recruit_entries[0]["amount"] == cost
    assert recruit_entries[0]["balance"] == current.treasury.gold
    # The recruitment event is recorded in the warrior's life history.
    wid = data["warrior"]["id"]
    warrior = next(w for w in current.warriors if w.id == wid)
    assert warrior.statistics.get("recruited") is True
    assert warrior.statistics.get("recruitment_cost") == cost


def test_api_recruit_insufficient_gold_blocks_recruitment(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    current.treasury.gold = 10  # below any recruitment cost (base 50)
    warriors_before = len(current.warriors)
    ledger_before = len(current.treasury.ledger)
    resp = client.post("/api/recruit", json={"name": "BROKE", "archetype": "adaptive"})
    assert resp.status_code == 400
    assert "gold" in resp.get_json()
    # No warrior added, gold untouched, no ledger entry written.
    assert len(current.warriors) == warriors_before
    assert current.treasury.gold == 10
    assert len(current.treasury.ledger) == ledger_before


def test_api_recruit_quote_shows_base_price_before_confirmation(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    app_module.bootstrap()
    resp = client.get("/api/recruit/quote", query_string={"archetype": "guardian"})
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["base_price"] == DEFAULT_CONFIG["base_price"]
    assert data["config"]["base_price"] == DEFAULT_CONFIG["base_price"]
    # A bad archetype is rejected.
    bad = client.get("/api/recruit/quote", query_string={"archetype": "nope"})
    assert bad.status_code == 400


# ---------------------------------------------------------------- factory is free
def test_api_generate_factory_modes_are_free(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    gold_before = current.treasury.gold
    # Non-parent generation modes must never charge gold.
    for mode in ("mixed", "random", "archetype", "specialist"):
        resp = client.post("/api/generate", json={"count": 3, "mode": mode, "name_prefix": "FREE"})
        assert resp.status_code == 200, (mode, resp.get_json())
    assert current.treasury.gold == gold_before


def test_api_breed_crossover_modes_are_free(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    # Expand capacity so every crossover breed fits in the Ludus.
    client.post("/api/ludus/expand", json={"slots": 20})
    gold_before = current.treasury.gold
    parent_a, parent_b = current.warriors[0], current.warriors[1]
    for mode in CROSSOVER_MODES:
        resp = client.post("/api/breed", json={
            "parent_a": parent_a.id, "parent_b": parent_b.id,
            "name": f"FREE_{mode}", "evolution_mode": mode})
        assert resp.status_code == 200, (mode, resp.get_json())
    # Breeding/crossover never spends gold.
    assert current.treasury.gold == gold_before


def test_repeated_genetic_experiments_never_deduct_gold(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    client.post("/api/ludus/expand", json={"slots": 50})
    gold_before = current.treasury.gold
    parent_a, parent_b = current.warriors[0], current.warriors[1]
    # Repeated experiments (breed + generate) must never move the treasury.
    for i in range(5):
        breed = client.post("/api/breed", json={
            "parent_a": parent_a.id, "parent_b": parent_b.id,
            "name": f"EXP_{i}", "evolution_mode": "interleave"})
        assert breed.status_code == 200, breed.get_json()
        gen = client.post("/api/generate", json={"count": 4, "mode": "mixed", "name_prefix": "EXP"})
        assert gen.status_code == 200, gen.get_json()
    assert current.treasury.gold == gold_before
    # No recruit-sourced ledger entries were created by factory activity.
    assert not [e for e in current.treasury.ledger if e["source"] == "recruit"]


# ---------------------------------------------------------------- integrity
def test_existing_gladiators_and_genomes_remain_intact(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    originals = {w.id: (w.genome.to_dict(), w.identity.name) for w in current.warriors}
    # Factory + recruitment activity must not mutate existing genomes/identities.
    client.post("/api/generate", json={"count": 3, "mode": "mixed", "name_prefix": "KEEP"})
    client.post("/api/recruit", json={"name": "KEEP_RECRUIT", "archetype": "scout"})
    for wid, (genome, name) in originals.items():
        warrior = next((w for w in current.warriors if w.id == wid), None)
        assert warrior is not None, f"original warrior {wid} disappeared"
        assert warrior.genome.to_dict() == genome
        assert warrior.identity.name == name
    # Treasury never goes negative across all this activity.
    assert current.treasury.gold >= 0