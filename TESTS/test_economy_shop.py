"""Extended tests for the gold economy, Ludus shop, XP/level progression,
expedition rewards, potion consumption, world-state persistence and the new
REST endpoints.

Design guarantees under test (economy & progression brief):
- Gold is an integer and can never go negative; every mutation is validated.
- Buying withdraws gold atomically; selling refunds floor(value / 2) and never
  profits on its own.
- Level progression NEVER mutates genome trait values; bonuses are additive.
- The simulation is deterministic: a fixed seed replays identically.
- These tests are ADDITIVE — they never remove or replace existing behaviour.
"""
import json

import pytest

from CORE import progression as _progression
from CORE.economy import (EconomyError, InsufficientGoldError, LudusTreasury,
                          MAX_LEDGER_ENTRIES, STARTING_GOLD)
from CORE.genome.genome import DEFAULT_TRAITS, Genome, GenomeTrait
from CORE.identity.warrior_identity import create_warrior_id
from CORE.ludus import Ludus
from CORE.memory.memory import WarriorMemory
from CORE.persistence.world_state import WorldStateStore
from CORE.shop import LudusShop, ShopError, sell_price
from CORE.vault import SharedVault
from CORE.warrior import Warrior
from EQUIPMENT.items import catalog as _catalog
from simulate import Simulation
from WORLD.expedition import ExpeditionManager, MISSIONS


# --------------------------------------------------------------------- helpers
def make_warrior(name="TEST", seed=7):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def _sim(seed=5, with_enemy=True):
    sim = Simulation(seed=seed)
    warrior = sim.create_warrior("ECO", 1, "adaptive")
    sim.add_warrior(warrior)
    if with_enemy:
        sim.add_enemy(sim.create_enemy("FOE", 2, "guardian"))
    return sim, warrior


def _team(size=3, seed=9):
    """Build `size` programmed warriors (not added to any sim) for expeditions."""
    sim = Simulation(seed=seed)
    return [sim.create_warrior(f"EXP{i}", 10 + i, "adaptive") for i in range(size)]


# =============================================================== 1. Treasury
def test_treasury_deposit_withdraw_and_never_negative():
    t = LudusTreasury(gold=STARTING_GOLD)
    assert t.gold == STARTING_GOLD
    t.deposit(100, source="test")
    assert t.gold == STARTING_GOLD + 100
    t.withdraw(50, source="test")
    assert t.gold == STARTING_GOLD + 50
    with pytest.raises(InsufficientGoldError):
        t.withdraw(t.gold + 1, source="test")
    assert t.gold >= 0  # invariant: gold never goes negative


def test_treasury_rejects_negative_initial_gold():
    with pytest.raises(ValueError):
        LudusTreasury(gold=-5)


def test_ledger_is_bounded_and_tracks_running_balance():
    t = LudusTreasury(gold=10_000)
    for _ in range(MAX_LEDGER_ENTRIES + 5):
        t.deposit(1, source="spam")
    assert len(t.ledger) == MAX_LEDGER_ENTRIES
    snap = t.snapshot()
    assert snap["ledger_total"] == MAX_LEDGER_ENTRIES
    # running balance is consistent with the final gold
    assert snap["ledger"][-1]["balance"] == t.gold


def test_treasury_roundtrip_and_corruption_tolerance():
    t = LudusTreasury(gold=321)
    t.deposit(79, source="roundtrip", note="n")
    t.withdraw(10, source="roundtrip")
    restored = LudusTreasury.from_dict(t.to_dict())
    assert restored.gold == t.gold
    assert len(restored.ledger) == len(t.ledger)
    # corrupted / missing payloads degrade safely to a zeroed treasury
    assert LudusTreasury.from_dict(None).gold == 0
    assert LudusTreasury.from_dict({"gold": "corrupt", "ledger": "x"}).gold == 0


# ================================================================ 2. Shop buy
def test_shop_buy_decreases_gold_registers_item_and_logs_ledger():
    sim, warrior = _sim(with_enemy=False)
    gold0 = sim.treasury.gold
    result = sim.shop.buy(warrior, "potion_minor_health", 2)
    assert result["status"] == "purchased"
    assert result["cost"] == 40  # 2 x 20g
    assert sim.treasury.gold == gold0 - 40
    assert len(warrior.inventory_items) == 2
    assert warrior.inventory["Minor Health Potion"] == 2
    entry = sim.treasury.ledger[-1]
    assert entry["source"] == "shop_buy"
    assert entry["kind"] == "withdraw"
    assert entry["amount"] == 40


def test_shop_buy_insufficient_gold_is_atomic():
    sim, warrior = _sim(with_enemy=False)
    sim.treasury.withdraw(sim.treasury.gold, source="drain")  # empty the treasury
    with pytest.raises(InsufficientGoldError):
        sim.shop.buy(warrior, "weapon_dragon_slayer", 1)  # 150g, unaffordable
    assert sim.treasury.gold == 0
    assert len(warrior.inventory_items) == 0  # no half-state: nothing was created


def test_shop_refuses_legendary_and_non_shop_items():
    sim, warrior = _sim(with_enemy=False)
    with pytest.raises(ShopError):
        sim.shop.buy(warrior, "weapon_godcleaver", 1)   # Legendary, shop_available=False
    with pytest.raises(ShopError):
        sim.shop.buy(warrior, "mat_iron_ingot", 1)      # shop_available=False


def test_shop_unknown_catalog_raises_keyerror():
    sim, warrior = _sim(with_enemy=False)
    with pytest.raises(KeyError):
        sim.shop.buy(warrior, "does_not_exist", 1)


def test_shop_quantity_must_be_positive():
    sim, warrior = _sim(with_enemy=False)
    with pytest.raises(ShopError):
        sim.shop.buy(warrior, "potion_minor_health", 0)


def test_shop_stock_lists_only_purchasable_items():
    sim, _ = _sim(with_enemy=False)
    stock = sim.shop.stock()
    ids = {item["catalog_id"] for item in stock}
    assert "weapon_godcleaver" not in ids       # Legendary never stocked
    assert "mat_iron_ingot" not in ids          # materials never stocked
    assert "potion_minor_health" in ids
    assert all(item["sell_price"] == sell_price(item["value"]) for item in stock)


# ================================================================ 3. Shop sell
def test_shop_sell_refunds_half_and_transfers_ownership_to_world():
    sim, warrior = _sim(with_enemy=False)
    gold0 = sim.treasury.gold
    bought = sim.shop.buy(warrior, "weapon_iron_blade", 1)  # 45g
    assert sim.treasury.gold == gold0 - 45
    item_id = bought["items"][0]["item_id"]
    refund = sim.shop.sell(warrior, item_id)
    assert refund["status"] == "sold"
    assert refund["refund"] == 22  # floor(45 / 2)
    assert sim.treasury.gold == gold0 - 45 + 22
    assert sim.inventory_manager.world_items[item_id].current_owner_id == "WORLD"
    assert item_id not in warrior.inventory_items
    assert sim.treasury.ledger[-1]["source"] == "shop_sell"


def test_sell_price_is_floor_half():
    assert sell_price(45) == 22
    assert sell_price(25) == 12
    assert sell_price(0) == 0


def test_shop_refuses_to_sell_equipped_item():
    sim, warrior = _sim(with_enemy=False)
    bought = sim.shop.buy(warrior, "weapon_iron_blade", 1)
    item_id = bought["items"][0]["item_id"]
    assert sim.equip_item(warrior, item_id, "MAIN_HAND") is True
    with pytest.raises(ShopError):
        sim.shop.sell(warrior, item_id)


def test_shop_refuses_to_sell_unowned_item():
    sim, warrior = _sim(with_enemy=False)
    with pytest.raises(ShopError):
        sim.shop.sell(warrior, "not-an-item")


def test_shop_sellable_item_ids_excludes_equipped_and_zero_value():
    sim, warrior = _sim(with_enemy=False)
    bought = sim.shop.buy(warrior, "weapon_iron_blade", 1)
    item_id = bought["items"][0]["item_id"]
    assert sim.shop.sellable_item_ids(warrior) == [item_id]
    sim.equip_item(warrior, item_id, "MAIN_HAND")
    assert sim.shop.sellable_item_ids(warrior) == []


# ============================================================= 4. Progression
def test_xp_levels_up_without_mutating_genome():
    warrior = make_warrior(seed=7)
    checksum_before = warrior.genome.checksum
    traits_before = {k: t.value for k, t in warrior.genome.traits.items()}
    max_hp_before = warrior.max_health
    event = warrior.award_xp(100.0, _progression.XP_SOURCE_COMBAT, note="test")
    assert event["levels_gained"] == 1
    assert warrior.level == 2
    # genome identity preserved forever
    assert warrior.genome.checksum == checksum_before
    assert {k: t.value for k, t in warrior.genome.traits.items()} == traits_before
    # additive level bonus applied to max stats
    assert warrior.max_health == max_hp_before + _progression.LEVEL_HP_BONUS


def test_progression_caps_at_max_level():
    warrior = make_warrior(seed=7)
    warrior.award_xp(_progression.cumulative_xp(_progression.MAX_LEVEL) + 500.0)
    assert warrior.level == _progression.MAX_LEVEL
    # capped warriors report no further requirement
    assert warrior.progression_summary()["capped"] is True
    assert _progression.xp_to_next_level(_progression.MAX_LEVEL) == 0


def test_negative_xp_raises():
    warrior = make_warrior(seed=7)
    with pytest.raises(ValueError):
        warrior.award_xp(-1.0)


def test_xp_curve_is_monotonic_and_deterministic():
    assert _progression.xp_to_next_level(1) == 100
    assert _progression.xp_to_next_level(2) == 150
    assert _progression.cumulative_xp(1) == 0
    assert _progression.cumulative_xp(2) == 100
    assert _progression.cumulative_xp(3) == 250


def test_progression_summary_shape():
    warrior = make_warrior(seed=7)
    warrior.award_xp(40.0)
    summary = warrior.progression_summary()
    assert summary["level"] == 1
    assert summary["xp"] == 40.0
    assert summary["xp_to_next"] == 100
    assert summary["progress_pct"] == 40.0
    assert summary["max_level"] == _progression.MAX_LEVEL


# ==================================================== 5. Simulation integration
def test_status_exposes_gold_and_progression():
    sim, warrior = _sim(with_enemy=False)
    warrior.award_xp(40.0)
    status = sim.status()
    assert status["gold"] == STARTING_GOLD
    w0 = status["warriors"][0]
    assert w0["level"] == 1
    assert w0["xp"] == 40.0
    assert w0["xp_to_next"] == 100
    assert "progress_pct" in w0


def test_combat_hits_award_xp_to_player_warriors():
    # seed-pinned: adaptive warrior vs guardian enemy, adjacent start
    sim, warrior = _sim(seed=5)
    warrior.position = (5, 5)
    sim.enemies[0].position = (6, 5)
    for _ in range(30):
        sim.run_step()
    assert warrior.progression_summary()["total_xp"] > 0  # combat XP accrued
    assert not sim.enemies[0].is_alive                    # the foe was defeated


def test_arena_kill_awards_gold_bounty_and_kill_xp():
    sim, warrior = _sim(seed=11, with_enemy=False)
    warrior = sim.create_warrior("KILLER", 3, "berserker")
    sim.add_warrior(warrior)
    enemy = sim.create_enemy("WEAK", 4, "guardian")
    sim.add_enemy(enemy)
    warrior.position = (5, 5)
    enemy.position = (6, 5)
    enemy.health = 3.0
    gold0 = sim.treasury.gold
    for _ in range(40):
        sim.run_step()
        if not enemy.is_alive:
            break
    assert not enemy.is_alive
    assert sim.treasury.gold > gold0  # kill bounty deposited
    assert any(e["source"] == "arena_kill" for e in sim.treasury.ledger)
    assert warrior.progression_summary()["total_xp"] > 0  # kill XP accrued


def test_equip_respects_level_requirement():
    sim, warrior = _sim(with_enemy=False)
    bought = sim.shop.buy(warrior, "weapon_storm_fang", 1)  # level_requirement 3
    item_id = bought["items"][0]["item_id"]
    assert warrior.level == 1
    assert sim.equip_item(warrior, item_id, "MAIN_HAND") is False  # level too low
    warrior.award_xp(_progression.cumulative_xp(3))  # reach level 3
    assert warrior.level == 3
    assert sim.equip_item(warrior, item_id, "MAIN_HAND") is True   # now allowed


def test_auto_consume_potion_when_critically_wounded():
    sim, warrior = _sim(with_enemy=False)
    bought = sim.shop.buy(warrior, "potion_minor_health", 1)
    item_id = bought["items"][0]["item_id"]
    warrior.health = warrior.max_health * 0.2  # 20% -> below the 30% threshold
    sim.run_step()  # run_step invokes _auto_consume before acting
    assert warrior.statistics.get("potions_used", 0) == 1
    assert item_id not in warrior.inventory_items  # stack consumed
    assert warrior.health > warrior.max_health * 0.2  # healed above the threshold


def test_deterministic_replay_same_gold_and_xp():
    def run(seed):
        sim, warrior = _sim(seed=seed)
        for _ in range(20):
            sim.run_step()
        return sim.treasury.gold, warrior.progression_summary()["total_xp"]

    assert run(42) == run(42)  # identical seed -> identical outcome


# ==================================================== 6. World-state persistence
def test_world_state_roundtrips_economy(tmp_path):
    sim, warrior = _sim(with_enemy=False)
    sim.shop.buy(warrior, "weapon_iron_blade", 1)  # spend gold + log ledger
    gold_before = sim.treasury.gold
    ledger_len = len(sim.treasury.ledger)
    path = tmp_path / "world.json"
    WorldStateStore.save(path, sim, Ludus(initial_slots=5), [], economy=sim.treasury.to_dict())
    restored_sim, _ludus, _pool, _vault, _deleted = WorldStateStore.load_full(path)
    assert restored_sim.treasury.gold == gold_before
    assert len(restored_sim.treasury.ledger) == ledger_len


def test_legacy_save_without_economy_gets_default_treasury(tmp_path):
    sim, _ = _sim(with_enemy=False)
    path = tmp_path / "legacy.json"
    # save WITHOUT the economy kwarg (legacy callers)
    WorldStateStore.save(path, sim, Ludus(initial_slots=5), [])
    restored_sim, _ludus, _pool, _vault, _deleted = WorldStateStore.load_full(path)
    # economy is optional; a legacy save restores the default treasury
    assert restored_sim.treasury.gold == STARTING_GOLD
    assert isinstance(restored_sim.shop, LudusShop)


def test_save_callers_keep_working_positionally(tmp_path):
    # Existing positional callers must keep working (economy is keyword-only).
    sim, _ = _sim(with_enemy=False)
    path = tmp_path / "positional.json"
    WorldStateStore.save(path, sim, Ludus(initial_slots=5), [])          # no vault / deleted_log / economy
    WorldStateStore.save(path, sim, Ludus(initial_slots=5), [], vault=SharedVault(), deleted_log=[])
    restored_sim, _ludus, _pool, _vault, _deleted = WorldStateStore.load_full(path)
    assert restored_sim is not None


# ================================================================ 7. Expedition
def test_expedition_success_pays_gold_and_xp():
    # seed-pinned: seed 1 yields success with 3 survivors on ancient_ruins
    sim = Simulation(seed=1001)
    team = _team(size=3, seed=1001)
    exp = ExpeditionManager(seed=1)
    exp.treasury = sim.treasury
    gold0 = sim.treasury.gold
    result = exp.launch(team, "ancient_ruins", steps=25)
    assert result["success"] is True
    assert result["gold_reward"] > 0
    assert sim.treasury.gold == gold0 + result["gold_reward"]
    assert len(result["xp_awarded"]) == len(result["survivors"])
    assert all(ev["gained"] > 0 for ev in result["xp_awarded"].values())
    assert any(e["source"] == "expedition" for e in sim.treasury.ledger)


def test_expedition_survival_xp_without_success():
    # seed-pinned: seed 77 yields failure but survivors still earn survival XP
    sim = Simulation(seed=1077)
    team = _team(size=3, seed=1077)
    exp = ExpeditionManager(seed=77)
    exp.treasury = sim.treasury
    gold0 = sim.treasury.gold
    result = exp.launch(team, "ancient_ruins", steps=20)
    assert result["gold_reward"] == 0  # no gold on failure
    assert sim.treasury.gold == gold0
    assert len(result["xp_awarded"]) == len(result["survivors"])
    assert all(ev["gained"] > 0 for ev in result["xp_awarded"].values())


def test_expedition_without_treasury_pays_no_gold_and_does_not_crash():
    team = _team(size=3, seed=7)
    exp = ExpeditionManager(seed=7)  # treasury left as None
    result = exp.launch(team, "ancient_ruins", steps=10)
    assert result["gold_reward"] == 0
    assert isinstance(result["xp_awarded"], dict)


def test_expedition_validates_team_and_mission():
    team = _team(size=2, seed=7)  # too small
    exp = ExpeditionManager(seed=7)
    with pytest.raises(ValueError):
        exp.launch(team, "ancient_ruins", steps=5)
    team3 = _team(size=3, seed=7)
    with pytest.raises(ValueError):
        exp.launch(team3, "not_a_mission", steps=5)


# ==================================================================== 8. API
@pytest.fixture
def api(tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "DATA_FILE", tmp_path / "world.json")
    monkeypatch.setattr(main, "SQUADS_FILE", tmp_path / "squads.json")
    main.bootstrap(reset=True)
    return main.app.test_client(), main


def test_api_status_includes_gold(api):
    client, _ = api
    resp = client.get("/api/status")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "gold" in data
    assert data["gold"] == STARTING_GOLD


def test_api_shop_overview_and_sellable(api):
    client, main = api
    resp = client.get("/api/shop")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["gold"] == STARTING_GOLD
    assert len(data["stock"]) > 0
    # with a warrior_id, sellable list is present
    warrior_id = next(iter(main.all_warriors().keys()))
    resp2 = client.get("/api/shop", query_string={"warrior_id": warrior_id})
    assert resp2.status_code == 200
    assert "sellable" in resp2.get_json()


def test_api_shop_buy_and_sell_flow(api):
    client, main = api
    warrior_id = next(iter(main.all_warriors().keys()))
    # buy
    resp = client.post("/api/shop/buy", json={
        "warrior_id": warrior_id, "catalog_id": "weapon_iron_blade", "quantity": 1})
    assert resp.status_code == 200
    bought = resp.get_json()
    assert bought["status"] == "purchased"
    assert bought["cost"] == 45
    item_id = bought["items"][0]["item_id"]
    # sell
    resp2 = client.post("/api/shop/sell", json={
        "warrior_id": warrior_id, "item_id": item_id})
    assert resp2.status_code == 200
    sold = resp2.get_json()
    assert sold["status"] == "sold"
    assert sold["refund"] == 22


def test_api_shop_buy_errors(api):
    client, main = api
    # unknown warrior -> 404
    resp = client.post("/api/shop/buy", json={
        "warrior_id": "***", "catalog_id": "weapon_iron_blade", "quantity": 1})
    assert resp.status_code == 404
    # insufficient gold -> 400
    warrior_id = next(iter(main.all_warriors().keys()))
    main.bootstrap().treasury.withdraw(main.bootstrap().treasury.gold, source="drain")
    resp2 = client.post("/api/shop/buy", json={
        "warrior_id": warrior_id, "catalog_id": "weapon_dragon_slayer", "quantity": 1})
    assert resp2.status_code == 400


def test_api_economy_and_progression_and_viewer(api):
    client, main = api
    warrior_id = next(iter(main.all_warriors().keys()))
    # economy snapshot
    resp = client.get("/api/economy")
    assert resp.status_code == 200
    snap = resp.get_json()
    assert snap["gold"] == STARTING_GOLD
    assert "snapshot" in snap
    # progression
    resp2 = client.get(f"/api/warriors/{warrior_id}/progression")
    assert resp2.status_code == 200
    prog = resp2.get_json()
    assert prog["level"] == 1
    assert prog["xp_to_next"] == 100
    # arena viewer
    resp3 = client.get("/api/viewer/arena")
    assert resp3.status_code == 200
    viewer = resp3.get_json()
    assert "ascii" in viewer
    assert viewer["gold"] == STARTING_GOLD


def test_api_use_item_potion(api):
    client, main = api
    warrior_id = next(iter(main.all_warriors().keys()))
    warrior = main.all_warriors()[warrior_id]
    bought = main.bootstrap().shop.buy(warrior, "potion_minor_health", 1)
    item_id = bought["items"][0]["item_id"]
    warrior.health = warrior.max_health * 0.5
    resp = client.post(f"/api/warriors/{warrior_id}/use-item", json={"item_id": item_id})
    assert resp.status_code == 200
    assert resp.get_json()["success"] is True