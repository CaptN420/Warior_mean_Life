"""Per-algorithm tests for the Warrior Generation Factory crossover modes.

Covers BLOCK_CROSSOVER, DOMINANT_LVL, INTERLEAVE and CHAOTIC_MUTATION: validity,
determinism, parent immutability, traceability, block coherence, dominance
weighting, interleave alternation / different trait sets, chaotic mutation
recording, validation rejection, behavior-program integrity, factory integration
and backward compatibility of the default breed path.
"""
from collections import defaultdict
from pathlib import Path

import pytest

from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait, TraitCategory
from CORE.memory.memory import WarriorMemory
from CORE.identity.warrior_identity import create_warrior_id
from CORE.warrior import Warrior
from EVOLUTION.genetics import breed
from EVOLUTION.crossover import CROSSOVER_MODES, build_offspring
from TRAINING.factory import WarriorGenerationFactory


def make_warrior(name="TEST", seed=7, dominance=0.5, extra_traits=None):
    traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
    traits["dominance"].value = dominance
    for key, value in (extra_traits or {}).items():
        traits[key] = GenomeTrait(name=key, category=TraitCategory.PHYSICAL, value=value)
    genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
    return Warrior(create_warrior_id(name, seed), genome, WarriorMemory())


def trait_values(warrior):
    return {k: t.value for k, t in warrior.genome.traits.items()}


def crossover_trace(warrior):
    return warrior.genome.evolution_history[-1]


# --- each algorithm produces a valid, traceable offspring -------------------

@pytest.mark.parametrize("mode", CROSSOVER_MODES)
def test_algorithm_produces_valid_offspring(mode):
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    child = breed(a, b, "CHILD", seed=123, evolution_mode=mode)
    assert child.genome.validate()
    assert child.genome.lineage == [a.id, b.id]
    assert child.genome.generation == 1
    trace = crossover_trace(child)
    assert trace["event"] == "crossover"
    assert trace["mode"] == mode
    assert trace["parents"] == [a.id, b.id]
    assert trace["seed"] == 123
    assert trace["generation"] == 1
    assert trace["validation"] == "passed"
    assert isinstance(trace["inherited"], dict) and trace["inherited"]
    assert child.provenance["evolution_mode"] == mode


# --- determinism ------------------------------------------------------------

@pytest.mark.parametrize("mode", CROSSOVER_MODES)
def test_crossover_is_deterministic(mode):
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    c1 = breed(a, b, "CHILD", seed=999, evolution_mode=mode)
    c2 = breed(a, b, "CHILD", seed=999, evolution_mode=mode)
    assert c1.genome.checksum == c2.genome.checksum
    assert trait_values(c1) == trait_values(c2)
    assert c1.behavior_program == c2.behavior_program


# --- parents are never mutated ----------------------------------------------

@pytest.mark.parametrize("mode", CROSSOVER_MODES)
def test_crossover_does_not_mutate_parents(mode):
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    a_before, b_before = trait_values(a), trait_values(b)
    a_checksum, b_checksum = a.genome.checksum, b.genome.checksum
    breed(a, b, "CHILD", seed=123, evolution_mode=mode)
    assert trait_values(a) == a_before
    assert trait_values(b) == b_before
    assert a.genome.checksum == a_checksum
    assert b.genome.checksum == b_checksum


# --- BLOCK_CROSSOVER: coherent category blocks ------------------------------

def test_block_crossover_keeps_blocks_coherent():
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    child = breed(a, b, "CHILD", seed=123, evolution_mode="block_crossover")
    inherited = crossover_trace(child)["inherited"]
    by_block = defaultdict(list)
    for info in inherited.values():
        by_block[info["block"]].append(info["origin"])
    assert by_block  # blocks exist
    for origins in by_block.values():
        non_recessive = [o for o in origins if not o.endswith("_recessive")]
        # every non-recessive trait within a block comes from the same parent
        assert len(set(non_recessive)) <= 1


# --- DOMINANT_LVL: dominance-weighted inheritance ---------------------------

def test_dominant_lvl_favors_higher_dominance_parent():
    a = make_warrior("A", 1, dominance=0.75)
    b = make_warrior("B", 2, dominance=0.25)
    child = breed(a, b, "CHILD", seed=123, evolution_mode="dominant_lvl")
    inherited = crossover_trace(child)["inherited"]
    origins = [info["origin"] for info in inherited.values()]
    count_a = sum(1 for o in origins if o == "A")
    count_b = sum(1 for o in origins if o == "B")
    # higher-dominance parent inherits more, lower parent is not made irrelevant
    assert count_a > count_b
    assert count_b >= 1
    # dominance values and probability are recorded
    sample = next(iter(inherited.values()))
    assert sample["dominance_a"] == 0.75
    assert sample["dominance_b"] == 0.25
    assert abs(sample["p_a"] - 0.75) < 1e-6


def test_dominant_lvl_equal_dominance_is_fair():
    a = make_warrior("A", 1, dominance=0.5)
    b = make_warrior("B", 2, dominance=0.5)
    child = breed(a, b, "CHILD", seed=123, evolution_mode="dominant_lvl")
    sample = next(iter(crossover_trace(child)["inherited"].values()))
    assert sample["p_a"] == 0.5


# --- INTERLEAVE: alternation + different trait sets -------------------------

def test_interleave_alternates_parents():
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    child = breed(a, b, "CHILD", seed=123, evolution_mode="interleave")
    inherited = crossover_trace(child)["inherited"]
    # deterministic sorted order: even slots from A, odd slots from B
    for name, info in inherited.items():
        if info["origin"] in ("A", "B"):
            expected = "A" if info["slot"] % 2 == 0 else "B"
            assert info["origin"] == expected


def test_interleave_handles_different_trait_sets():
    a = make_warrior("A", 1)
    b = make_warrior("B", 2, extra_traits={"custom_gene": 0.7})
    child = breed(a, b, "CHILD", seed=123, evolution_mode="interleave")
    # offspring carries the union of both parents' traits (recessive preserved)
    assert "custom_gene" in child.genome.traits
    assert child.genome.validate()
    inherited = crossover_trace(child)["inherited"]
    assert inherited["custom_gene"]["origin"] in ("A_recessive", "B_recessive", "B", "A")


# --- CHAOTIC_MUTATION: aggressive but valid, mutations recorded -------------

def test_chaotic_mutation_records_mutations():
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    child = breed(a, b, "CHILD", seed=123, evolution_mode="chaotic_mutation", mutation_rate=0.5)
    mutations = crossover_trace(child)["mutations"]
    assert mutations  # at least one recorded mutation/op
    types = {m["type"] for m in mutations}
    assert types & {"replace", "displace", "vary", "duplicate", "recombine", "controlled"}
    assert child.genome.validate()


def test_chaotic_mutation_intensity_is_configurable():
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    low = breed(a, b, "CHILD", seed=123, evolution_mode="chaotic_mutation", intensity=0.1)
    high = breed(a, b, "CHILD", seed=123, evolution_mode="chaotic_mutation", intensity=0.9)
    # different intensity yields different offspring (aggressive combination)
    assert trait_values(low) != trait_values(high)


# --- validation rejection ---------------------------------------------------

def test_invalid_offspring_is_rejected(monkeypatch):
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    monkeypatch.setattr(Genome, "validate", lambda self: False)
    with pytest.raises(ValueError):
        build_offspring(a, b, "CHILD", 123, 0.05, "interleave")


def test_unsupported_evolution_mode_rejected():
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    with pytest.raises(ValueError):
        breed(a, b, "CHILD", seed=123, evolution_mode="not_a_mode")


# --- behavior program integrity (never split commands) ----------------------

@pytest.mark.parametrize("mode", CROSSOVER_MODES)
def test_behavior_program_inherited_whole(mode):
    a = make_warrior("A", 1)
    b = make_warrior("B", 2)
    a.behavior_program = "START:\nRUN ATTACK\nEND\n"
    b.behavior_program = "START:\nRUN RETREAT\nEND\n"
    child = breed(a, b, "CHILD", seed=123, evolution_mode=mode)
    # the program is one parent's whole program, not a command-level mix
    assert child.behavior_program in (a.behavior_program, b.behavior_program)


# --- factory integration (dropdown must not be cosmetic) --------------------

@pytest.mark.parametrize("mode", CROSSOVER_MODES)
def test_factory_crossover_mode_generates_offspring(mode):
    parents = [make_warrior("A", 1), make_warrior("B", 2)]
    offspring = WarriorGenerationFactory(42).generate(3, mode=mode, parents=parents)
    assert len(offspring) == 3
    for child in offspring:
        assert child.genome.validate()
        assert child.provenance["factory_mode"] == mode
        assert child.provenance["evolution_mode"] == mode
        assert crossover_trace(child)["mode"] == mode


@pytest.mark.parametrize("mode", CROSSOVER_MODES)
def test_factory_crossover_mode_requires_parents(mode):
    with pytest.raises(ValueError):
        WarriorGenerationFactory(42).generate(3, mode=mode)


# --- backward compatibility: default breed path unchanged -------------------

def test_default_breed_path_unchanged():
    a, b = make_warrior("A", 1), make_warrior("B", 2)
    child = breed(a, b, "CHILD", seed=123)
    assert child.genome.validate()
    assert child.genome.lineage == [a.id, b.id]
    trace = crossover_trace(child)
    assert trace["event"] == "crossover"
    # the default path records no evolution mode (backward compatible)
    assert "mode" not in trace


# --- UI dropdown exposes the four crossover modes ---------------------------

def test_dropdown_exposes_crossover_modes():
    template = Path(__file__).resolve().parent.parent / "UI" / "templates" / "index.html"
    html = template.read_text(encoding="utf-8")
    for mode in CROSSOVER_MODES:
        assert f'<option value="{mode}">' in html
    # existing options preserved
    for mode in ("mixed", "random", "archetype", "specialist", "adversarial", "evolutionary"):
        assert f'<option value="{mode}">' in html