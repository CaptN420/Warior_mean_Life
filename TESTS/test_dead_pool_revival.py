"""Dead pool + Mirror Black Light revival tests.

Covers: the graveyard (dead pool), the reflection mutation (genome mirrored
around baseline so the revived Warrior is the opposite of its former build),
the Mirror Black Light revival with a 3-uses-per-24h rate limit, error
handling, persistence round-trip, and the API routes.
"""
import pytest

from CORE.dead_pool import DeadPool, MirrorBlackLight, reflect_genome, RevivalError
from CORE.genome.genome import Genome
from CORE.ludus import Ludus
from CORE.vault import SharedVault
from CORE.persistence.world_state import WorldStateStore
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


def _kill(warrior):
    """Mark a warrior dead the way take_damage would."""
    warrior.health = 0.0
    warrior.is_alive = False


# ---------------------------------------------------------------- reflection mutation
def test_reflect_genome_mirrors_traits_around_baseline():
    sim = Simulation(seed=1)
    warrior = sim.create_warrior("MIRROR", 1, "adaptive")
    warrior.genome.get_trait("strength").value = 0.9
    warrior.genome._update_checksum()
    reflected = reflect_genome(warrior.genome)
    # Baseline 0.5: 0.9 strength reflects to 0.1 (the opposite build).
    assert abs(reflected.get_trait("strength").value - 0.1) < 1e-9
    # Every trait is mirrored: value + reflected == 1.0 (baseline 0.5).
    for name in warrior.genome.traits:
        before = warrior.genome.get_trait(name).value
        after = reflected.get_trait(name).value
        assert abs(before + after - 1.0) < 1e-9


def test_reflect_genome_preserves_original_and_is_valid():
    sim = Simulation(seed=2)
    warrior = sim.create_warrior("MIRROR", 2, "berserker")
    original_checksum = warrior.genome.checksum
    reflected = reflect_genome(warrior.genome)
    # The original genome is untouched.
    assert warrior.genome.checksum == original_checksum
    # The reflected genome is structurally valid (checksum re-sealed).
    assert reflected.validate()
    # Generation incremented and a reflection event recorded.
    assert reflected.generation == warrior.genome.generation + 1
    assert any(e["event"] == "reflection" for e in reflected.evolution_history)


# ---------------------------------------------------------------- dead pool
def test_dead_pool_add_get_list_and_count():
    sim = Simulation(seed=3)
    pool = DeadPool()
    w1 = sim.create_warrior("GRAVE_1", 101, "adaptive")
    w2 = sim.create_warrior("GRAVE_2", 102, "guardian")
    pool.add(w1)
    pool.add(w2)
    assert pool.count() == 2
    assert pool.get(w1.id) is not None
    assert pool.get(w1.id)["revived"] is False
    assert len(pool.list_dead()) == 2
    pool.remove(w1.id)
    assert pool.count() == 1
    assert pool.get(w1.id) is None


def test_run_step_death_cleanup_preserves_warrior_in_dead_pool():
    """After death, a Warrior is moved to the dead pool (graveyard)."""
    sim = Simulation(seed=10)
    warrior = sim.create_warrior("DOOMED", 108, "adaptive")
    sim.add_warrior(warrior)
    _kill(warrior)
    sim.run_step()
    # The dead Warrior is preserved in the graveyard for Mirror Black Light.
    assert warrior.id in sim.dead_pool.entries
    entry = sim.dead_pool.get(warrior.id)
    assert entry["revived"] is False
    assert warrior.statistics.get("death_processed") is True


# ---------------------------------------------------------------- Mirror Black Light revival
def test_mirror_black_light_revive_reflects_genome():
    sim = Simulation(seed=4)
    pool = DeadPool()
    mirror = MirrorBlackLight(pool)
    warrior = sim.create_warrior("RISE", 103, "berserker")
    warrior.genome.get_trait("strength").value = 0.85
    warrior.genome._update_checksum()
    pool.add(warrior)
    result = mirror.revive(warrior.id, now=1000.0)
    assert result["status"] == "revived"
    assert result["reflection"] is True
    # The reflected genome inverts strength (0.85 -> 0.15).
    genome = Genome.from_dict(result["genome"])
    assert abs(genome.get_trait("strength").value - 0.15) < 1e-9
    # The pool entry is marked revived and a use was recorded.
    assert pool.get(warrior.id)["revived"] is True
    assert result["uses_remaining"] == 2


def test_mirror_black_light_rate_limit_3_per_24h():
    sim = Simulation(seed=5)
    pool = DeadPool()
    mirror = MirrorBlackLight(pool, max_uses=3, window_seconds=86400)
    warriors = [sim.create_warrior(f"GRAVE_{i}", 200 + i, "adaptive") for i in range(4)]
    for w in warriors:
        pool.add(w)
    now = 1000.0
    # First 3 revives succeed.
    for i in range(3):
        result = mirror.revive(warriors[i].id, now=now)
        assert result["status"] == "revived"
    # 4th revive is refused: rate limit exhausted.
    with pytest.raises(RevivalError):
        mirror.revive(warriors[3].id, now=now)
    # Once the 24h window rolls over, the mirror is usable again.
    result = mirror.revive(warriors[3].id, now=now + 86400 + 1)
    assert result["status"] == "revived"


def test_revive_nonexistent_warrior_raises():
    pool = DeadPool()
    mirror = MirrorBlackLight(pool)
    with pytest.raises(RevivalError):
        mirror.revive("does-not-exist", now=1000.0)


def test_revive_already_revived_raises():
    sim = Simulation(seed=6)
    pool = DeadPool()
    mirror = MirrorBlackLight(pool)
    warrior = sim.create_warrior("ONCE", 104, "adaptive")
    pool.add(warrior)
    mirror.revive(warrior.id, now=1000.0)
    with pytest.raises(RevivalError):
        mirror.revive(warrior.id, now=1001.0)


# ---------------------------------------------------------------- simulation revive_warrior
def test_simulation_revive_warrior_wakes_with_reflected_genome():
    sim = Simulation(seed=8)
    warrior = sim.create_warrior("WAKE", 106, "berserker")
    sim.add_warrior(warrior)
    warrior.genome.get_trait("strength").value = 0.8
    warrior.genome._update_checksum()
    _kill(warrior)
    sim.dead_pool.add(warrior)
    result = sim.revive_warrior(warrior.id, now=1000.0)
    assert result["status"] == "revived"
    # The warrior is back on its feet with a mirrored genome.
    assert warrior.is_alive is True
    assert warrior.health == warrior.max_health
    assert warrior.statistics.get("revival_count") == 1
    # Strength was high before death; after reflection it is the opposite.
    assert warrior.genome.get_trait("strength").value < 0.5


# ---------------------------------------------------------------- persistence
def test_dead_pool_persistence_roundtrip(tmp_path):
    sim = Simulation(seed=9)
    warrior = sim.create_warrior("GRAVE_P", 107, "adaptive")
    _kill(warrior)
    sim.dead_pool.add(warrior)
    sim.mirror_black_light.uses.append(123.0)
    ludus = Ludus(initial_slots=5)
    path = tmp_path / "world.json"
    WorldStateStore.save(path, sim, ludus, [], vault=SharedVault(), deleted_log=[])
    sim2, _, _, _, _ = WorldStateStore.load_full(path)
    assert warrior.id in sim2.dead_pool.entries
    assert sim2.mirror_black_light.uses == [123.0]


# ---------------------------------------------------------------- API routes
def test_api_dead_pool_endpoint(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    warrior = current.warriors[0]
    _kill(warrior)
    current.dead_pool.add(warrior)
    resp = client.get("/api/dead-pool")
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    ids = [e["id"] for e in data["dead_pool"]]
    assert warrior.id in ids
    mirror = data["mirror_black_light"]
    assert mirror["max_uses"] == 3
    assert mirror["window_hours"] == 24
    assert mirror["uses_remaining"] == 3
    assert mirror["can_revive"] is True


def test_api_revive_endpoint_success(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    warrior = current.warriors[0]
    _kill(warrior)
    current.dead_pool.add(warrior)
    resp = client.post("/api/mirror-black-light/revive", json={"warrior_id": warrior.id})
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["status"] == "revived"
    assert data["reflection"] is True
    assert data["uses_remaining"] == 2
    # The warrior is alive again in the roster.
    revived = next(w for w in current.warriors if w.id == warrior.id)
    assert revived.is_alive is True


def test_api_revive_endpoint_rate_limit(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    current = app_module.bootstrap()
    # bootstrap() only seeds 2 Warriors; create 4 explicit victims so we can
    # exhaust the 3 revives and then test the 4th refusal.
    victims = []
    for i in range(4):
        w = current.create_warrior(f"DOOM_{i}", 700 + i, "adaptive")
        current.add_warrior(w)
        _kill(w)
        current.dead_pool.add(w)
        victims.append(w)
    # First 3 revives succeed.
    for w in victims[:3]:
        resp = client.post("/api/mirror-black-light/revive", json={"warrior_id": w.id})
        assert resp.status_code == 200, resp.get_json()
    # 4th revive is refused: rate limit exhausted.
    resp = client.post("/api/mirror-black-light/revive", json={"warrior_id": victims[3].id})
    assert resp.status_code == 400
    assert "exhausted" in resp.get_json()["error"]


def test_api_revive_endpoint_missing_warrior_id(tmp_path, monkeypatch):
    app_module, client = _reset_app(tmp_path, monkeypatch)
    app_module.bootstrap()
    resp = client.post("/api/mirror-black-light/revive", json={})
    assert resp.status_code == 400
    assert "warrior_id" in resp.get_json()["error"]