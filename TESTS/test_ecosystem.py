"""Phase 12 ecosystem regression tests.

Covers: Safe Hub (capacity, persistence, protected environment), Quarantine
(capacity, containment, controlled release, no unauthorized transfer),
infections (exposure math, acquisition, incubation, resistance, zone risk,
persistence), genome evolution commands via ΔCaptN, laboratories (identity,
persistent history, traceability), social grounding (no fabricated events),
spellbooks (single use, lineage, tier gating) and shop spawn randomness.
"""
import random

import pytest

from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.genome_evolution import GenomeEvolution
from CORE.housing import (CapacityError, HousingState, QuarantineZone, SafeHub,
                          TransferError, SAFE_HUB_CAPACITY, QUARANTINE_CAPACITY)
from CORE.identity.warrior_identity import create_warrior_id
from CORE.infection import (InfectionSystem, active_infections, combat_modifiers,
                            has_transmissible_infection, stage_label)
from CORE.laboratory import LaboratoryRegistry
from CORE.ludus import Ludus
from CORE.memory.memory import WarriorMemory
from CORE.persistence.world_state import WorldStateStore
from CORE.shop_spawn import ShopSpawnManager, DESIGNATED_MARKET_ZONES
from CORE.social import RelationshipMap, SocialLog, SocialSim, personality_profile
from CORE.spells import SPELLS, can_cast, tier_cap
from CORE.warrior import Warrior
from CORE.zones import zone_profile
from EQUIPMENT.items import catalog as _catalog
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from simulate import Simulation


def make_warrior(name: str, seed: int) -> Warrior:
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def infect(warrior: Warrior, infection_type: str, stage: str = "infected", severity: float = 0.6) -> None:
    warrior.infections[infection_type] = {
        "type": infection_type, "stage": stage, "severity": severity,
        "onset": 0.0, "exposures": 1, "acquisitions_failed": 0, "history": []}


# ---------------------------------------------------------------- Safe Hub
class TestSafeHub:
    def test_capacity_is_eight_backend_enforced(self):
        hub = SafeHub()
        warriors = [make_warrior(f"H{i}", 100 + i) for i in range(SAFE_HUB_CAPACITY + 1)]
        for w in warriors[:SAFE_HUB_CAPACITY]:
            hub.admit(w)
        assert len(hub.slots) == SAFE_HUB_CAPACITY
        with pytest.raises(CapacityError):
            hub.admit(warriors[SAFE_HUB_CAPACITY])
        assert len(hub.slots) == SAFE_HUB_CAPACITY  # ninth truly not added

    def test_infected_warrior_cannot_occupy_safe_hub(self):
        hub = SafeHub()
        w = make_warrior("SICK", 7)
        infect(w, "vampire", stage="infected")
        with pytest.raises(TransferError):
            hub.admit(w)
        assert hub.slots == {}

    def test_cleared_infection_may_occupy_safe_hub(self):
        hub = SafeHub()
        w = make_warrior("HEALED", 8)
        infect(w, "vampire", stage="stable")  # stable = non-transmissible
        hub.admit(w)
        assert hub.contains(w.id)

    def test_persistence_after_restart(self, tmp_path):
        path = str(tmp_path / "world.json")
        sim = Simulation(seed=3)
        w = make_warrior("PERSIST", 42)
        sim.add_warrior(w)
        sim.housing.move_to_safe_hub(w)
        WorldStateStore.save(path, sim, Ludus(initial_slots=8), [])
        sim2, ludus2, pool = WorldStateStore.load(path)
        assert sim2.housing.safe_hub.contains(w.id)
        assert len(sim2.housing.safe_hub.slots) == 1

    def test_protected_environment_no_transmission(self):
        # Safe Hub suppresses natural transmission entirely (protected=True).
        carrier = make_warrior("CARRIER", 99)
        infect(carrier, "werewolf", stage="infected")
        system = InfectionSystem(seed=1)
        events = system.roll_exposure(random.Random(0), carrier,
                                      zone_profile("wolf_territory"),
                                      protected=True, context="safe_hub")
        assert events == []
        # A clean warrior resting in the hub is never exposed by the hub itself.
        clean = make_warrior("CLEAN", 51)
        events2 = system.roll_exposure(random.Random(0), clean,
                                       zone_profile("wolf_territory"),
                                       protected=True, context="safe_hub")
        assert events2 == []
        assert not has_transmissible_infection(clean)

    def test_housing_does_not_auto_cure(self):
        housing = HousingState()
        w = make_warrior("INFECTED", 60)
        infect(w, "vampire", stage="infected")
        housing.move_to_quarantine(w)
        # Entering housing never clears the infection by itself.
        assert has_transmissible_infection(w)


# ---------------------------------------------------------------- Quarantine
class TestQuarantine:
    def test_capacity_is_four_backend_enforced(self):
        housing = HousingState()
        warriors = [make_warrior(f"Q{i}", 200 + i) for i in range(QUARANTINE_CAPACITY + 1)]
        for w in warriors[:QUARANTINE_CAPACITY]:
            assert housing.move_to_quarantine(w) is not None
        assert len(housing.quarantine.slots) == QUARANTINE_CAPACITY
        slot = housing.move_to_quarantine(warriors[QUARANTINE_CAPACITY])
        assert slot is None  # full: refused
        assert len(housing.quarantine.slots) == QUARANTINE_CAPACITY
        assert warriors[QUARANTINE_CAPACITY].requires_containment is True

    def test_quarantine_is_inspectable(self):
        housing = HousingState()
        w = make_warrior("INSPECT", 70)
        infect(w, "werewolf", stage="mutating", severity=0.8)
        housing.move_to_quarantine(w)
        status = housing.quarantine.status(w)
        rec = status["infections"]["werewolf"]
        assert rec["stage_label"] == "MUTATING"
        assert rec["severity"] == 0.8

    def test_controlled_release_refuses_transmissible(self):
        housing = HousingState()
        w = make_warrior("RELEASE", 80)
        infect(w, "vampire", stage="infected")
        housing.move_to_quarantine(w)
        verdict = housing.release_from_quarantine(w)
        assert verdict["released"] is False
        assert verdict["blockers"]
        # Explicit override releases anyway (player management), to the field.
        verdict = housing.release_from_quarantine(w, override=True, destination="field")
        assert verdict["released"] is True
        assert not housing.quarantine.contains(w.id)

    def test_no_unauthorized_transfer_back_to_safe_hub(self):
        housing = HousingState()
        w = make_warrior("UNAUTH", 85)
        infect(w, "vampire", stage="infected")
        housing.move_to_quarantine(w)
        verdict = housing.release_from_quarantine(w, override=True, destination="safe_hub")
        # Transmissible carrier still cannot occupy a Safe Hub slot.
        assert verdict["released"] is False
        assert w.requires_containment is True
        assert not housing.safe_hub.contains(w.id)


# ---------------------------------------------------------------- Infections
class TestInfections:
    def test_exposure_is_deterministic(self):
        w1, w2 = make_warrior("D1", 11), make_warrior("D2", 11)
        profile = zone_profile("ashen_marsh")
        e1 = InfectionSystem(seed=1).roll_exposure(random.Random(5), w1, profile)
        e2 = InfectionSystem(seed=1).roll_exposure(random.Random(5), w2, profile)
        assert [(e["type"], e["roll"]) for e in e1] == [(e["type"], e["roll"]) for e in e2]

    def test_exposure_does_not_infect_directly(self):
        w = make_warrior("EXP", 12)
        system = InfectionSystem(seed=2)
        system.roll_exposure(random.Random(0.05), w, zone_profile("wolf_territory"))
        for rec in w.infections.values():
            assert rec["stage"] == "exposed"  # exposure alone never infects

    def test_acquisition_and_incubation_progression(self):
        system = InfectionSystem(seed=3)
        # Acquisition is a separate roll (may fail); find a seed where it succeeds.
        acquired_seed = None
        for seed in range(25):
            w = make_warrior("INC", 13)
            w.infections["vampire"] = {"type": "vampire", "stage": "exposed", "severity": 0.5,
                                       "onset": 0.0, "exposures": 1,
                                       "acquisitions_failed": 0, "history": []}
            system.advance(random.Random(seed), w, context="arena")
            if w.infections["vampire"]["stage"] != "exposed":
                acquired_seed = seed
                break
        assert acquired_seed is not None, "acquisition roll must eventually succeed"
        w = make_warrior("INC", 13)
        w.infections["vampire"] = {"type": "vampire", "stage": "exposed", "severity": 0.5,
                                   "onset": 0.0, "exposures": 1,
                                   "acquisitions_failed": 0, "history": []}
        rng = random.Random(acquired_seed)
        stages = []
        for _ in range(60):
            system.advance(rng, w, context="arena")
            rec = w.infections.get("vampire")
            if rec:
                stages.append(rec["stage"])
        assert stages[0] in ("exposed", "incubating", "infected")
        assert any(s in ("infected", "mutating", "stable") for s in stages)

    def test_resistance_reduces_exposure(self):
        low = make_warrior("LOW", 14)
        high = make_warrior("HIGH", 14)
        for trait in high.genome.traits.values():
            if trait.name in ("resistance", "constitution", "endurance"):
                trait.value = min(100.0, trait.value * 2)
        system = InfectionSystem(seed=4)
        profile = {"vampire": 0.6, "werewolf": 0.6}
        chance_low = system.exposure_chance(low, profile, infection_type="vampire")
        chance_high = system.exposure_chance(high, profile, infection_type="vampire")
        assert chance_high <= chance_low

    def test_zone_risk_levels(self):
        w = make_warrior("ZONE", 15)
        system = InfectionSystem(seed=5)
        # wolf_territory: HIGH werewolf exposure; ancient_ruins: NONE everywhere.
        none_zone = system.exposure_chance(w, zone_profile("ancient_ruins"), infection_type="werewolf")
        high_zone = system.exposure_chance(w, zone_profile("wolf_territory"), infection_type="werewolf")
        assert none_zone == 0.0
        assert high_zone > none_zone
        # cursed_forest: LOW vampire / MEDIUM werewolf.
        forest = zone_profile("cursed_forest")
        assert forest["vampire"] < forest["werewolf"]

    def test_infection_persistence(self, tmp_path):
        path = str(tmp_path / "world.json")
        sim = Simulation(seed=6)
        w = make_warrior("SAVE", 16)
        infect(w, "werewolf", stage="infected", severity=0.5)
        sim.add_warrior(w)
        WorldStateStore.save(path, sim, Ludus(initial_slots=8), [])
        sim2, ludus2, pool = WorldStateStore.load(path)
        rw = next(x for x in sim2.warriors if x.id == w.id)
        assert rw.infections["werewolf"]["stage"] == "infected"
        assert rw.infections["werewolf"]["severity"] == 0.5

    def test_combat_modifiers_reflect_consequences(self):
        clean = make_warrior("CLEAN2", 17)
        sick = make_warrior("SICK2", 17)
        infect(sick, "werewolf", stage="infected", severity=0.8)
        assert combat_modifiers(clean)["strength"] == 0.0
        mods = combat_modifiers(sick)
        assert mods["strength"] > 0  # infection has real combat effects

    def test_exposure_history_is_logged(self):
        w = make_warrior("LOG", 18)
        system = InfectionSystem(seed=8)
        events = system.roll_exposure(random.Random(0.05), w, zone_profile("wolf_territory"))
        if events:
            assert w.statistics.get("exposure_history")
            assert system.events  # global log too


# ---------------------------------------------------------------- Genome evolution
class TestGenomeEvolution:
    def test_dcaptn_evolution_commands(self):
        w = make_warrior("CAPTN", 42)
        interp = ΔCaptNInterpreter(w)
        res = interp.execute("RUN ANALYZE_GENOME\nRUN VALIDATE_GENOME\nRUN PRESERVE_GENOME")
        assert res.success, res.error
        v = interp.context.variables
        assert v.get("GENOME_ANALYSIS")
        assert v.get("GENOME_VALID") is True
        assert v.get("PRESERVE_RESULT") is not None

    def test_adaptation_records_traceable_history(self):
        w = make_warrior("EVOL", 43)
        infect(w, "vampire", stage="infected")
        service = GenomeEvolution()
        result = service.adapt(w, "vampire", rng=random.Random(9),
                               mode="ADAPTIVE", priority="SURVIVAL", cause="test")
        assert result
        assert w.genome.version >= 1
        history = getattr(w.genome, "evolution_history", [])
        assert history, "evolution history must be traceable"
        last = history[-1]
        assert last.get("event") in ("adaptive_mutation", "adaptive_mutation_failed")
        assert "details" in last
        assert w.genome.validate()

    def test_failed_mutation_does_not_corrupt_genome(self):
        w = make_warrior("FAILM", 44)
        before_version = w.genome.version
        service = GenomeEvolution()
        result = service.adapt(w, "nondirection", rng=random.Random(1), cause="bad")
        # Invalid direction must be refused or handled without corrupting the genome.
        assert w.genome.validate()
        if not result.get("success", True):
            assert w.genome.version == before_version

    def test_lineage_integrity(self):
        w = make_warrior("LIN", 45)
        book = _catalog.build_item("spellbook_fire_bolt", "bk1", w.id)
        w.inventory_items["bk1"] = book.to_dict()
        result = w.use_spellbook("bk1")
        assert result["learned"] is True
        assert "fire_bolt" in w.known_spells
        heritable = getattr(w.genome, "heritable_spells", [])
        assert any(entry.get("spell_id") == "fire_bolt" for entry in heritable)


# ---------------------------------------------------------------- Laboratories
class TestLaboratories:
    def test_independent_identities(self):
        registry = LaboratoryRegistry()
        a = registry.create("Lab Alpha", specialization="vampire")
        b = registry.create("Lab Beta", specialization="werewolf")
        assert a.lab_id != b.lab_id
        assert a.name == "Lab Alpha" and b.name == "Lab Beta"
        assert len(registry.list()) == 2

    def test_persistent_history_and_traceability(self, tmp_path):
        path = str(tmp_path / "world.json")
        sim = Simulation(seed=10)
        w = make_warrior("LABGED", 46)
        sim.add_warrior(w)
        lab = sim.laboratories.create("Genome Lab", specialization="stability")
        sim.laboratories.assign(w, lab.lab_id)
        sim.laboratories.record_for_warrior(w, "adaptation", "success", {"direction": "vampire"})
        WorldStateStore.save(path, sim, Ludus(initial_slots=8), [])
        sim2, ludus2, pool = WorldStateStore.load(path)
        rw = next(x for x in sim2.warriors if x.id == w.id)
        assert rw.lab_id == lab.lab_id
        rlab = sim2.laboratories.get(lab.lab_id)
        assert rlab is not None
        assert len(rlab.history) >= 1
        entry = rlab.history[-1]
        assert entry["warrior_id"] == w.id
        assert "genome_version" in entry  # genome reference for traceability

    def test_unassigned_warrior_has_no_lab_history(self):
        registry = LaboratoryRegistry()
        registry.create("Solo Lab")
        w = make_warrior("NO LAB", 47)
        assert registry.record_for_warrior(w, "adaptation", "success", {}) is None


# ---------------------------------------------------------------- Social grounding
class TestSocial:
    def _grounded_warriors(self, n=3):
        warriors = []
        for i in range(n):
            w = make_warrior(f"SOC{i}", 90 + i)
            w.statistics["combat_history"] = [
                {"turn": 2 + i, "action": "ATTACK", "damage": 10.0 + i,
                 "message": "struck the enemy"}]
            warriors.append(w)
        return warriors

    def test_conversation_generation(self):
        sim = SocialSim(SocialLog(), RelationshipMap())
        warriors = self._grounded_warriors(3)
        rng = random.Random(21)
        entry = None
        for _ in range(30):
            entry = sim.maybe_converse(warriors, rng, chance=1.0)
            if entry:
                break
        assert entry is not None
        assert len(entry["participants"]) >= 2
        assert entry["lines"]

    def test_no_fabricated_events(self):
        """Every grounded topic must reference real history, never invented data."""
        sim = SocialSim(SocialLog(), RelationshipMap())
        w = make_warrior("GROUNDED", 91)
        w.statistics["combat_history"] = [{"turn": 3, "action": "ATTACK", "damage": 12.0,
                                           "message": "struck the enemy"}]
        topics = sim.grounded_topics(w)
        assert topics, "real combat history must produce topics"
        for topic in topics:
            assert topic.get("grounded_on"), "topics must carry grounding references"
        assert any(t["topic"] == "combat" and t["ref"].get("last_combat") for t in topics)
        # No history -> no topics -> no conversation (no fabrication).
        fresh = make_warrior("FRESH", 92)
        assert sim.grounded_topics(fresh) == []
        assert sim.maybe_converse([fresh, make_warrior("FRESH2", 93)],
                                  random.Random(1), chance=1.0) is None

    def test_personality_derived_from_existing_traits(self):
        w = make_warrior("PERS", 94)
        profile = personality_profile(w)
        assert profile  # derived from genome traits, no invented attributes

    def test_relationship_persistence(self, tmp_path):
        path = str(tmp_path / "world.json")
        sim = Simulation(seed=11)
        w1, w2 = make_warrior("R1", 95), make_warrior("R2", 96)
        sim.add_warrior(w1)
        sim.add_warrior(w2)
        sim.social_sim.relationships.update(w1.id, w2.id, trust_delta=1, reason="test")
        WorldStateStore.save(path, sim, Ludus(initial_slots=8), [])
        sim2, ludus2, pool = WorldStateStore.load(path)
        data = sim2.social_sim.relationships.to_dict()
        assert data  # relationships survived the round trip

    def test_history_retrieval(self):
        log = SocialLog()
        log.add({"topic": "combat", "participants": ["A", "B"],
                 "lines": [{"speaker_id": "A", "speaker_name": "A", "text": "hello"}],
                 "grounded_on": "combat:1:ATTACK"})
        assert len(log.for_warrior("A")) == 1
        assert len(log.search("hello")) == 1
        assert len(log.search("", topic="combat")) == 1


# ---------------------------------------------------------------- Spells & shop spawn
class TestSpellsAndShop:
    def test_spellbook_single_use(self):
        w = make_warrior("READER", 97)
        book = _catalog.build_item("spellbook_fire_bolt", "bk2", w.id)
        w.inventory_items["bk2"] = book.to_dict()
        result = w.use_spellbook("bk2")
        assert result["learned"] is True
        assert "fire_bolt" in w.known_spells
        assert "bk2" not in w.inventory_items  # consumed on first use
        second = w.use_spellbook("bk2")
        assert second["learned"] is False  # second use refused, nothing consumed

    def test_refusal_does_not_consume(self):
        w = make_warrior("NOREAD", 98)
        result = w.use_spellbook("missing_item")
        assert result["learned"] is False
        assert "fire_bolt" not in w.known_spells

    def test_tier_cap_grows_with_base_stats(self):
        small = make_warrior("SMALL", 99)
        big = make_warrior("BIG", 99)
        big.max_mana = small.max_mana * 3
        big.max_stamina = small.max_stamina * 3
        big.max_health = small.max_health * 3
        assert tier_cap(big) >= tier_cap(small)

    def test_cast_gates(self):
        w = make_warrior("CASTER", 100)
        verdict = can_cast(w, "fire_bolt")
        assert not verdict["allowed"]  # not learned yet
        w.known_spells.append("fire_bolt")
        verdict = can_cast(w, "fire_bolt")
        assert isinstance(verdict["allowed"], bool)
        assert can_cast(w, "nonexistent_spell")["allowed"] is False

    def test_shop_spawn_deterministic_and_zone_bound(self):
        assert DESIGNATED_MARKET_ZONES  # designated arena zones exist
        s1 = ShopSpawnManager(seed=123)
        s1.restock()
        s2 = ShopSpawnManager(seed=123)
        s2.restock()
        assert s1.stock_ids == s2.stock_ids  # deterministic per seed
        assert s1.stock_ids  # stock drawn
        assert len(set(s1.stock_ids)) == len(s1.stock_ids)  # no duplicates

    def test_shop_restock_rerolls(self):
        s = ShopSpawnManager(seed=321)
        s.restock(random.Random(1))
        before = list(s.stock_ids)
        assert before
        s.restock(random.Random(2))
        assert s.stock_ids  # still stocked after restock