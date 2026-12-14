"""Tests for the 2026-12-14 feature batch: shop whisperer passphrase, mines,
ASCII exploration visuals, laboratory manual crossover, and Mirror Black Light
UI/API wiring.

Design guarantees under test:
- The whisperer unlocks the secret stock ONLY with the exact passphrase
  (whitespace/case-insensitive); wrong words never unlock and never penalize.
- Secret purchases require the unlock; Legendary items are otherwise never
  purchasable through the normal shop route.
- Mining is deterministic per (seed, crew, depth); cave-ins injure or kill,
  gas pockets only injure; ore value is real gold via the treasury.
- Expeditions return ASCII exploration frames (start, midpoint, end).
- Lab manual crossover breeds through the existing engine, adds the offspring
  to the Ludus, and records a traceable history entry.
- These tests are ADDITIVE — they never remove or replace existing behaviour.
"""
import pytest

from CORE.economy import LudusTreasury, STARTING_GOLD
from CORE.genome.genome import DEFAULT_TRAITS, Genome, GenomeTrait
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from CORE.mining import EVENT_TABLE, MineError, MineExpedition, ORE_TYPES
from CORE.persistence.world_state import WorldStateStore
from CORE.shop import PASSPHRASE, LudusShop, ShopError
from CORE.warrior import Warrior
from EQUIPMENT.inventory.manager import InventoryManager
from EQUIPMENT.items import catalog as _catalog
from simulate import Simulation
from WORLD.expedition import ExpeditionManager


# --------------------------------------------------------------------- helpers
def make_warrior(name="TEST", seed=7):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def _shop(gold=STARTING_GOLD):
    treasury = LudusTreasury(gold=gold)
    return LudusShop(treasury, InventoryManager())


def _crew(size=3, seed=11):
    sim = Simulation(seed=seed)
    return [sim.create_warrior(f"MINE{i}", 100 + i, "adaptive") for i in range(size)]


def _strip_ids(shaft):
    return [{k: v for k, v in entry.items() if k not in ("miner", "victim")}
            for entry in shaft]


# =========================================================== 1. Whisperer secret
def test_whisper_wrong_passphrase_does_not_unlock():
    shop = _shop()
    result = shop.whisper("open sesame")
    assert result["whispered"] is False
    assert result["unlocked"] is False
    assert shop.whisper_unlocked is False
    assert shop.secret_stock() == []


def test_whisper_correct_passphrase_unlocks_secret_stock():
    shop = _shop()
    result = shop.whisper(PASSPHRASE)
    assert result["whispered"] is True
    assert result["unlocked"] is True
    assert shop.whisper_unlocked is True
    stock = result["secret_stock"]
    assert stock, "secret stock must not be empty"
    assert all(item["rarity"] == "Legendary" for item in stock)


def test_whisper_passphrase_is_whitespace_and_case_insensitive():
    shop = _shop()
    messy = "  SILENCE   BROTHA  THEY  LISENT  "
    assert shop.whisper(messy)["unlocked"] is True


def test_secret_stock_is_legendary_only_and_not_in_normal_stock():
    shop = _shop()
    shop.whisper(PASSPHRASE)
    secret_ids = {item["catalog_id"] for item in shop.secret_stock()}
    normal_ids = {item["catalog_id"] for item in shop.stock()}
    legendary_ids = {cid for cid, item in _catalog.CATALOG.items()
                     if item.rarity == "Legendary"}
    assert secret_ids == legendary_ids
    assert not (secret_ids & normal_ids), "secret items must never be in normal stock"


def test_buy_secret_requires_unlock():
    shop = _shop()
    warrior = make_warrior()
    with pytest.raises(ShopError):
        shop.buy_secret(warrior, "weapon_godcleaver")
    assert shop.treasury.gold == STARTING_GOLD, "locked purchase must not touch gold"


def test_buy_secret_works_after_unlock_and_withdraws_gold():
    shop = _shop()
    warrior = make_warrior()
    shop.whisper(PASSPHRASE)
    definition = _catalog.get("weapon_godcleaver")
    result = shop.buy_secret(warrior, "weapon_godcleaver")
    assert result["status"] == "purchased"
    assert result["cost"] == definition.value
    assert shop.treasury.gold == STARTING_GOLD - definition.value
    assert warrior.inventory_items, "item must be registered on the warrior"


def test_shop_state_persists_whisper_unlock():
    shop = _shop()
    shop.whisper(PASSPHRASE)
    assert shop.to_dict() == {"whisper_unlocked": True}
    restored = _shop()
    restored.whisper_unlocked = bool(shop.to_dict()["whisper_unlocked"])
    assert restored.whisper_unlocked is True


def test_whisper_unlock_survives_world_save_load(tmp_path):
    sim = Simulation(seed=3)
    warrior = sim.create_warrior("PERS", 1, "adaptive")
    sim.add_warrior(warrior)
    sim.shop.whisper(PASSPHRASE)
    from CORE.ludus import Ludus
    ludus = Ludus(initial_slots=5)
    ludus.add(warrior)
    path = tmp_path / "world.json"
    WorldStateStore.save(path, sim, ludus, [])
    sim2, _, _, _, _ = WorldStateStore.load_full(path)
    assert sim2.shop.whisper_unlocked is True
    assert sim2.shop.secret_stock(), "reloaded shop must expose the secret stock"


# ================================================================== 2. Mines
def test_mine_validation_errors():
    crew = _crew(3)
    with pytest.raises(MineError):
        MineExpedition(seed=1).mine([], depth=10)
    with pytest.raises(MineError):
        MineExpedition(seed=1).mine(crew + [crew[0]], depth=10)  # duplicate
    with pytest.raises(MineError):
        MineExpedition(seed=1).mine(crew, depth=0)
    with pytest.raises(MineError):
        MineExpedition(seed=1).mine(crew, depth=101)
    dead = _crew(2, seed=12)
    dead[0].is_alive = False
    with pytest.raises(MineError):
        MineExpedition(seed=1).mine(dead, depth=10)


def test_mine_is_deterministic_per_seed():
    crew_a = _crew(3, seed=11)
    crew_b = _crew(3, seed=11)
    result_a = MineExpedition(seed=7).mine(crew_a, depth=30)
    result_b = MineExpedition(seed=7).mine(crew_b, depth=30)
    assert _strip_ids(result_a["shaft"]) == _strip_ids(result_b["shaft"])
    assert result_a["gold_value"] == result_b["gold_value"]
    strip_inj = lambda inj: [{k: v for k, v in i.items() if k != "warrior_id"}
                             for i in inj]
    assert strip_inj(result_a["injuries"]) == strip_inj(result_b["injuries"])


def test_mine_events_and_ore_values_are_consistent():
    crew = _crew(3, seed=11)
    result = MineExpedition(seed=21).mine(crew, depth=60)
    total_from_haul = sum(entry["value"] for haul in result["haul"].values()
                          for entry in haul)
    assert total_from_haul == result["gold_value"]
    for entry in result["shaft"]:
        if entry["event"] in ("ore", "gem"):
            assert entry["ore"] in ORE_TYPES
            assert entry["value"] == ORE_TYPES[entry["ore"]]["value"]
        assert entry["event"] in {name for name, _ in EVENT_TABLE} | {"shaft_cold"}


def test_mine_cave_in_can_kill_and_records_death_info():
    # Scan seeds until a cave-in actually kills someone (deterministic roll).
    for seed in range(1, 60):
        crew = _crew(1, seed=seed)
        result = MineExpedition(seed=seed).mine(crew, depth=100)
        if result["casualties"]:
            victim_id = result["casualties"][0]["warrior_id"]
            victim = next(w for w in crew if w.id == victim_id)
            assert not victim.is_alive
            assert victim.statistics["death_info"]["cause"] == "crushed_by_rock"
            return
    pytest.skip("no cave-in death found in scanned seeds")


def test_mine_gas_only_injures():
    for seed in range(1, 60):
        crew = _crew(2, seed=seed)
        result = MineExpedition(seed=seed).mine(crew, depth=100)
        gas = [i for i in result["injuries"] if i["event"] == "gas"]
        if gas:
            assert all(i["damage"] <= 5.0 for i in gas)
            return
    pytest.skip("no gas event found in scanned seeds")


def test_mine_shaft_ascii_render():
    crew = _crew(2, seed=11)
    result = MineExpedition(seed=7).mine(crew, depth=15)
    ascii_text = result["ascii"]
    assert "MINE SHAFT" in ascii_text
    assert ascii_text.count("step") == result["depth"]
    assert any(glyph in ascii_text for glyph in "o*!.~")


# ================================================== 3. ASCII exploration frames
def test_expedition_returns_ascii_frames():
    sim = Simulation(seed=9)
    team = [sim.create_warrior(f"T{i}", 100 + i, "adaptive") for i in range(3)]
    for warrior in team:
        sim.add_warrior(warrior)
    result = ExpeditionManager(seed=5).launch(team, "ancient_ruins", steps=10)
    frames = result["ascii_frames"]
    assert len(frames) >= 2
    assert frames[0]["step"] == 0
    assert all("map" in frame and frame["map"] for frame in frames)
    assert "Legend" in result["ascii_legend"]
    # The map must show at least the warrior symbol.
    assert "@" in frames[-1]["map"]


def test_expedition_ascii_frames_capture_midpoint_and_end():
    sim = Simulation(seed=9)
    team = [sim.create_warrior(f"T{i}", 100 + i, "adaptive") for i in range(3)]
    for warrior in team:
        sim.add_warrior(warrior)
    result = ExpeditionManager(seed=5).launch(team, "cursed_forest", steps=8)
    steps = [frame["step"] for frame in result["ascii_frames"]]
    assert 4 in steps  # midpoint of 8
    assert steps[-1] == result["steps"]  # final frame after the run


# ======================================================= 4. Lab manual crossover
@pytest.fixture
def api(tmp_path, monkeypatch):
    import main
    monkeypatch.setattr(main, "DATA_FILE", tmp_path / "world.json")
    monkeypatch.setattr(main, "SQUADS_FILE", tmp_path / "squads.json")
    main.bootstrap(reset=True)
    return main.app.test_client(), main


def _two_warrior_ids(client):
    data = client.get("/api/warriors").get_json()
    return [w["id"] for w in data["slots"]][:2]


def test_lab_crossover_unknown_lab_404(api):
    client, _ = api
    ids = _two_warrior_ids(client)
    resp = client.post("/api/laboratories/LAB-NOPE/crossover",
                       json={"parent_a": ids[0], "parent_b": ids[1]})
    assert resp.status_code == 404


def test_lab_crossover_requires_two_different_parents(api):
    client, _ = api
    client.post("/api/laboratories/create", json={"name": "TestLab"})
    lab_id = client.get("/api/laboratories").get_json()["labs"][0]["lab_id"]
    ids = _two_warrior_ids(client)
    resp = client.post(f"/api/laboratories/{lab_id}/crossover",
                       json={"parent_a": ids[0], "parent_b": ids[0]})
    assert resp.status_code == 400
    resp = client.post(f"/api/laboratories/{lab_id}/crossover",
                       json={"parent_a": ids[0]})
    assert resp.status_code == 404


def test_lab_crossover_breeds_and_records_history(api):
    client, main = api
    client.post("/api/laboratories/create", json={"name": "CrossLab",
                                                 "specialization": "combat_genetics"})
    lab_id = client.get("/api/laboratories").get_json()["labs"][0]["lab_id"]
    ids = _two_warrior_ids(client)
    resp = client.post(f"/api/laboratories/{lab_id}/crossover",
                       json={"parent_a": ids[0], "parent_b": ids[1],
                             "evolution_mode": "interleave", "name": "LAB_CHILD"})
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["status"] == "born"
    assert data["warrior"]["name"] == "LAB_CHILD"
    entry = data["lab_entry"]
    assert entry["kind"] == "manual_crossover"
    assert entry["outcome"] == "offspring_created"
    assert entry["detail"]["evolution_mode"] == "interleave"
    assert entry["detail"]["parent_a"] == ids[0]
    # The offspring is in the Ludus and the lab history shows the experiment.
    assert data["slot"] is not None
    history = client.get(f"/api/laboratories?lab_id={lab_id}").get_json()["history"]
    assert any(h["kind"] == "manual_crossover" for h in history)


def test_lab_crossover_modes_reach_the_engine(api):
    client, main = api
    main.ludus.expand(5)  # room for one offspring per mode
    client.post("/api/laboratories/create", json={"name": "ModeLab"})
    lab_id = client.get("/api/laboratories").get_json()["labs"][0]["lab_id"]
    ids = _two_warrior_ids(client)
    for mode in ("block_crossover", "dominant_lvl", "interleave", "chaotic_mutation", None):
        resp = client.post(f"/api/laboratories/{lab_id}/crossover",
                           json={"parent_a": ids[0], "parent_b": ids[1],
                                 "evolution_mode": mode})
        assert resp.status_code == 200, (mode, resp.get_json())
        assert resp.get_json()["lab_entry"]["detail"]["evolution_mode"] == (mode or "default")


def test_lab_crossover_full_ludus_returns_400_not_500(api):
    client, main = api
    # Capacity 5, 2 warriors already slotted -> exactly 3 free slots.
    assert main.ludus.capacity == 5
    client.post("/api/laboratories/create", json={"name": "TinyLab"})
    lab_id = client.get("/api/laboratories").get_json()["labs"][0]["lab_id"]
    ids = _two_warrior_ids(client)
    for _ in range(3):
        resp = client.post(f"/api/laboratories/{lab_id}/crossover",
                           json={"parent_a": ids[0], "parent_b": ids[1]})
        assert resp.status_code == 200, resp.get_json()
    resp = client.post(f"/api/laboratories/{lab_id}/crossover",
                       json={"parent_a": ids[0], "parent_b": ids[1]})
    assert resp.status_code == 400
    assert "Ludus" in resp.get_json()["error"]


# ============================================================ 5. API wiring
def test_api_whisper_and_buy_secret_flow(api):
    client, _ = api
    ids = _two_warrior_ids(client)
    # Locked: buy-secret refuses with 403.
    resp = client.post("/api/shop/buy-secret",
                       json={"warrior_id": ids[0], "catalog_id": "weapon_godcleaver"})
    assert resp.status_code == 403
    # Wrong whisper does nothing.
    resp = client.post("/api/shop/whisper", json={"passphrase": "bad words"})
    assert resp.get_json()["unlocked"] is False
    # Correct whisper unlocks and exposes the secret stock.
    resp = client.post("/api/shop/whisper", json={"passphrase": PASSPHRASE})
    assert resp.get_json()["unlocked"] is True
    overview = client.get("/api/shop").get_json()
    assert overview["whisper_unlocked"] is True
    assert overview["secret_stock"]
    # Buy the legendary through the secret route.
    resp = client.post("/api/shop/buy-secret",
                       json={"warrior_id": ids[0], "catalog_id": "weapon_godcleaver"})
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["name"] == "Godcleaver"
    # The legendary is still NOT in the normal shop stock.
    assert "weapon_godcleaver" not in {item["catalog_id"]
                                       for item in client.get("/api/shop").get_json()["stock"]}


def test_api_whisper_unlock_persists_across_requests(api):
    client, main = api
    client.post("/api/shop/whisper", json={"passphrase": PASSPHRASE})
    main.persist_world()
    # Reload from disk: the unlock must survive.
    sim, _, _, _, _ = WorldStateStore.load_full(main.DATA_FILE)
    assert sim.shop.whisper_unlocked is True


def test_api_mine_deposits_gold_and_returns_ascii(api):
    client, main = api
    ids = _two_warrior_ids(client)
    gold_before = client.get("/api/economy").get_json()["gold"]
    resp = client.post("/api/mine", json={"warrior_ids": ids, "depth": 25})
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert "ascii" in data and "MINE SHAFT" in data["ascii"]
    gold_after = client.get("/api/economy").get_json()["gold"]
    assert gold_after == gold_before + data["gold_value"]


def test_api_mine_validation(api):
    client, _ = api
    ids = _two_warrior_ids(client)
    resp = client.post("/api/mine", json={"warrior_ids": ["NOPE"], "depth": 10})
    assert resp.status_code == 404
    resp = client.post("/api/mine", json={"warrior_ids": ids, "depth": 0})
    assert resp.status_code == 400


def test_api_dead_pool_and_mirror_wiring(api):
    client, _ = api
    resp = client.get("/api/dead-pool")
    assert resp.status_code == 200
    data = resp.get_json()
    assert "dead_pool" in data and "mirror_black_light" in data
    mirror = data["mirror_black_light"]
    assert mirror["max_uses"] == 3
    assert mirror["uses_remaining"] == 3
    assert mirror["can_revive"] is True


def test_api_expedition_includes_ascii_frames(api):
    client, _ = api
    ids = _two_warrior_ids(client)
    # Breed a third Ludus warrior through the existing breed route.
    resp = client.post("/api/breed", json={"parent_a": ids[0], "parent_b": ids[1],
                                           "name": "EXP_THIRD"})
    assert resp.status_code == 200, resp.get_json()
    ids.append(resp.get_json()["warrior"]["id"])
    assert len(ids) == 3
    resp = client.post("/api/expedition", json={"warrior_ids": ids,
                                               "mission": "ancient_ruins", "steps": 6})
    assert resp.status_code == 200, resp.get_json()
    result = resp.get_json()
    assert result["ascii_frames"]
    assert all(frame["map"] for frame in result["ascii_frames"])


# ======================================================= 6. Mirror Black Light
def _kill_warrior(main, warrior):
    """Kill a warrior the way run_step does: death info + graveyard entry."""
    warrior.is_alive = False
    warrior.health = 0
    warrior.statistics["death_info"] = {"cause": "test_kill", "step": 0}
    warrior.statistics["death_processed"] = True
    main.sim.dead_pool.add(warrior)


def test_mirror_black_light_revives_dead_warrior(api):
    client, main = api
    victim = main.sim.warriors[0]
    before_genome = victim.genome.to_dict()
    _kill_warrior(main, victim)
    resp = client.post("/api/mirror-black-light/revive",
                       json={"warrior_id": victim.id})
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["status"] == "revived"
    assert data["name"] == victim.identity.name
    assert data["reflection"] is True
    assert data["uses_remaining"] == 2
    # Warrior is alive again with full stats and a reflected genome.
    assert victim.is_alive is True
    assert victim.health == victim.max_health
    assert victim.statistics["revived"] is True
    assert victim.statistics["revival_count"] == 1
    after_genome = victim.genome.to_dict()
    assert after_genome != before_genome, "genome must be reflected, not copied"
    # Revived Warrior must be back on active duty: still slotted in the Ludus
    # and reported alive by the roster API (death never un-slots a Warrior).
    assert victim.id in [w.id for w in main.ludus.slots.values()], \
        "revived Warrior must remain in the Ludus"
    roster = client.get("/api/warriors").get_json()
    slotted = next((x for x in roster["slots"] if x["id"] == victim.id), None)
    assert slotted is not None and slotted["alive"] is True, \
        "revived Warrior must reappear alive in the Ludus roster"
    # Graveyard shows the revived entry.
    pool = client.get("/api/dead-pool").get_json()
    entry = next(e for e in pool["dead_pool"] if e["id"] == victim.id)
    assert entry["revived"] is True


def test_mirror_black_light_rejects_double_revive(api):
    client, main = api
    victim = main.sim.warriors[0]
    _kill_warrior(main, victim)
    assert client.post("/api/mirror-black-light/revive",
                       json={"warrior_id": victim.id}).status_code == 200
    resp = client.post("/api/mirror-black-light/revive",
                       json={"warrior_id": victim.id})
    assert resp.status_code == 400
    assert "already been revived" in resp.get_json()["error"]


def test_mirror_black_light_rate_limit(api):
    client, main = api
    # Guarantee 4 fresh victims so the 3-revive window is exactly exhausted.
    victims = []
    for i in range(4):
        w = main.sim.create_warrior(f"VICTIM{i}", 200 + i, "adaptive")
        main.sim.add_warrior(w)
        victims.append(w)
    for warrior in victims[:3]:
        _kill_warrior(main, warrior)
    for warrior in victims[:3]:
        assert client.post("/api/mirror-black-light/revive",
                           json={"warrior_id": warrior.id}).status_code == 200
    # Window exhausted: a fourth revive must fail cleanly.
    _kill_warrior(main, victims[3])
    resp = client.post("/api/mirror-black-light/revive",
                       json={"warrior_id": victims[3].id})
    assert resp.status_code == 400
    assert "exhausted" in resp.get_json()["error"].lower()
    status = client.get("/api/dead-pool").get_json()["mirror_black_light"]
    assert status["uses_remaining"] == 0
    assert status["can_revive"] is False


def test_mirror_black_light_unknown_warrior_400(api):
    client, _ = api
    resp = client.post("/api/mirror-black-light/revive",
                       json={"warrior_id": "NO-SUCH-ID"})
    assert resp.status_code == 400
    resp = client.post("/api/mirror-black-light/revive", json={})
    assert resp.status_code == 400