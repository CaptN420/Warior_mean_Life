"""Genome crossover algorithms for the Warrior Generation Factory.

Four distinct, deterministic genome crossover strategies integrated into the
existing generation engine: ``EVOLUTION/genetics.py`` ``breed()`` delegates here
for the four crossover modes, while the default 50/50 per-trait crossover is
preserved unchanged for backward compatibility. No parallel evolution system is
created and no new dependency is introduced (stdlib ``random`` + ``numpy`` only).

Algorithms
----------
block_crossover
    Traits are grouped into coherent ``TraitCategory`` blocks (physical, mental,
    social, magical, survival) and each block is inherited wholesale from one
    parent; neural weights are inherited per-layer as blocks. Command sections
    and control-flow are never split, so the offspring ΔCaptN program stays valid.
dominant_lvl
    Each trait is inherited from the dominant parent with probability
    proportional to that parent's existing ``dominance`` trait
    (``CORE/genome/genome.py`` ``DEFAULT_TRAITS``) — no new dominance statistic is
    invented. Per-trait origins and the dominance values are recorded; the
    lower-dominance parent still contributes a proportional share, so it is never
    made irrelevant.
interleave
    Traits are alternated between parents in deterministic sorted order and
    neural weights are alternated per-layer. Parents with different trait sets
    are handled by recessive fallback; ordering constraints and valid sections
    are preserved.
chaotic_mutation
    An aggressive recombination of both parents (replacement, displacement,
    parameter variation, allele duplication, trait recombination) followed by
    controlled mutation through the existing mutation engine at configurable
    intensity. Every mutation is recorded; structurally invalid offspring are
    rejected. Literal gene deletion is intentionally not performed so the
    mandatory trait schema required by ``validate()`` and downstream code is kept.

Shared guarantees
-----------------
- Parent genomes are never mutated; a fresh ``Genome`` is built for the offspring.
- The behavior program is inherited WHOLE from one parent (command sections and
  control-flow are never split), chosen per mode and recorded.
- Every offspring is validated; structurally invalid genomes are rejected.
- Reproduction is deterministic for (parents, mode, seed).
- Full genetic traceability (child, parents, mode, inherited traits + origins,
  mutation events, generation, seed, validation) is recorded in
  ``genome.evolution_history`` and ``provenance``.
"""
from __future__ import annotations

import random
from typing import Any, Dict, List, Tuple

import numpy as np

from CORE.genome.genome import Genome, GenomeTrait


CROSSOVER_MODES = ("block_crossover", "dominant_lvl", "interleave", "chaotic_mutation")


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, value))


def _dominance_score(warrior) -> float:
    """Existing dominance statistic: the genome's ``dominance`` trait value (0..1)."""
    trait = warrior.genome.get_trait("dominance")
    if trait is None:
        return 0.5
    value = float(trait.value)
    if not np.isfinite(value):
        return 0.5
    return _clamp(value)


def _category_of(trait: GenomeTrait) -> str:
    category = trait.category
    return category.value if hasattr(category, "value") else str(category)


def _averages(name: str, parent_a, parent_b) -> Tuple[float, float]:
    """Average mutability/baseline across the parents that carry the trait."""
    muts: List[float] = []
    bases: List[float] = []
    for parent in (parent_a, parent_b):
        trait = parent.genome.get_trait(name)
        if trait is not None:
            muts.append(trait.mutability)
            bases.append(trait.baseline)
    if not muts:
        return 0.1, 0.5
    return sum(muts) / len(muts), sum(bases) / len(bases)


def _blocks(trait_names, parent_a, parent_b) -> Dict[str, List[str]]:
    """Group trait names into coherent TraitCategory blocks (deterministic order)."""
    blocks: Dict[str, List[str]] = {}
    for name in trait_names:
        trait = parent_a.genome.get_trait(name) or parent_b.genome.get_trait(name)
        blocks.setdefault(_category_of(trait), []).append(name)
    for names in blocks.values():
        names.sort()
    return blocks


def _block_crossover_traits(parent_a, parent_b, rng, mutation_rate):
    names = sorted(set(parent_a.genome.traits) | set(parent_b.genome.traits))
    blocks = _blocks(names, parent_a, parent_b)
    traits: Dict[str, GenomeTrait] = {}
    inherited: Dict[str, Any] = {}
    for category in sorted(blocks):
        source = "A" if rng.random() < 0.5 else "B"
        for name in blocks[category]:
            trait = parent_a.genome.get_trait(name) if source == "A" else parent_b.genome.get_trait(name)
            origin = source
            if trait is None:  # recessive: the trait only exists in the other parent
                other = "B" if source == "A" else "A"
                trait = parent_b.genome.get_trait(name) if source == "A" else parent_a.genome.get_trait(name)
                origin = f"{other}_recessive"
            value = _clamp(trait.value)
            if rng.random() < mutation_rate:
                value = _clamp(value + rng.uniform(-trait.mutability, trait.mutability))
            mut, base = _averages(name, parent_a, parent_b)
            traits[name] = GenomeTrait(name, trait.category, value, mut, base)
            inherited[name] = {"origin": origin, "block": category, "value": value}
    return traits, inherited, []


def _dominant_lvl_traits(parent_a, parent_b, rng, mutation_rate):
    dom_a = _dominance_score(parent_a)
    dom_b = _dominance_score(parent_b)
    total = dom_a + dom_b
    p_a = 0.5 if total <= 0 else dom_a / total
    names = sorted(set(parent_a.genome.traits) | set(parent_b.genome.traits))
    traits: Dict[str, GenomeTrait] = {}
    inherited: Dict[str, Any] = {}
    for name in names:
        trait_a = parent_a.genome.get_trait(name)
        trait_b = parent_b.genome.get_trait(name)
        if trait_a is not None and trait_b is not None:
            source = "A" if rng.random() < p_a else "B"
            trait = trait_a if source == "A" else trait_b
        elif trait_a is not None:
            source, trait = "A_recessive", trait_a
        else:
            source, trait = "B_recessive", trait_b
        value = _clamp(trait.value)
        if rng.random() < mutation_rate:
            value = _clamp(value + rng.uniform(-trait.mutability, trait.mutability))
        mut, base = _averages(name, parent_a, parent_b)
        traits[name] = GenomeTrait(name, trait.category, value, mut, base)
        inherited[name] = {"origin": source, "value": value,
                           "dominance_a": dom_a, "dominance_b": dom_b, "p_a": round(p_a, 4)}
    return traits, inherited, []


def _interleave_traits(parent_a, parent_b, rng, mutation_rate):
    names = sorted(set(parent_a.genome.traits) | set(parent_b.genome.traits))
    traits: Dict[str, GenomeTrait] = {}
    inherited: Dict[str, Any] = {}
    for index, name in enumerate(names):
        trait_a = parent_a.genome.get_trait(name)
        trait_b = parent_b.genome.get_trait(name)
        prefer_a = index % 2 == 0
        if prefer_a and trait_a is not None:
            source, trait = "A", trait_a
        elif not prefer_a and trait_b is not None:
            source, trait = "B", trait_b
        elif trait_a is not None:
            source, trait = "A_recessive", trait_a
        elif trait_b is not None:
            source, trait = "B_recessive", trait_b
        else:
            continue
        value = _clamp(trait.value)
        if rng.random() < mutation_rate:
            value = _clamp(value + rng.uniform(-trait.mutability, trait.mutability))
        mut, base = _averages(name, parent_a, parent_b)
        traits[name] = GenomeTrait(name, trait.category, value, mut, base)
        inherited[name] = {"origin": source, "value": value, "slot": index}
    return traits, inherited, []


def _chaotic_mutation_traits(parent_a, parent_b, rng, mutation_rate, intensity):
    names = sorted(set(parent_a.genome.traits) | set(parent_b.genome.traits))
    intensity = min(1.0, max(0.0, intensity))
    traits: Dict[str, GenomeTrait] = {}
    inherited: Dict[str, Any] = {}
    mutations: List[Dict[str, Any]] = []
    ops = ["replace", "displace", "vary", "duplicate", "recombine"]
    for name in names:
        trait_a = parent_a.genome.get_trait(name)
        trait_b = parent_b.genome.get_trait(name)
        base = trait_a if trait_a is not None else trait_b
        op = rng.choice(ops)
        if op == "replace" and trait_b is not None:
            value = trait_b.value
            origin = "B_replacement"
        elif op == "duplicate":
            # allele duplication: copy a sibling trait's value (stays in range)
            siblings = [n for n in names if n != name]
            sibling = rng.choice(siblings) if siblings else name
            sib_trait = parent_a.genome.get_trait(sibling) or parent_b.genome.get_trait(sibling)
            value = sib_trait.value if sib_trait is not None else base.value
            origin = f"duplicated_from_{sibling}"
        elif op == "displace":
            value = base.value + rng.uniform(-intensity, intensity)
            origin = "displaced"
        elif op == "vary":
            span = base.mutability * (1.0 + intensity)
            value = base.value + rng.uniform(-span, span)
            origin = "parameter_variation"
        else:  # recombine
            if trait_a is not None and trait_b is not None:
                value = 0.5 * trait_a.value + 0.5 * trait_b.value
            else:
                value = base.value
            origin = "recombined"
        value = _clamp(value)
        if rng.random() < mutation_rate:
            shift = rng.uniform(-base.mutability, base.mutability)
            value = _clamp(value + shift)
            mutations.append({"trait": name, "type": "controlled", "shift": round(shift, 6)})
        mutations.append({"trait": name, "type": op, "value": round(value, 6)})
        mut, base_avg = _averages(name, parent_a, parent_b)
        traits[name] = GenomeTrait(name, base.category, value, mut, base_avg)
        inherited[name] = {"origin": origin, "value": value, "op": op}
    return traits, inherited, mutations


def _crossover_network(genome, parent_a, parent_b, mode, rng, seed):
    """Inherit neural weights per the algorithm; biases from parent_a (deterministic)."""
    wa = parent_a.genome.neural_network.weights
    wb = parent_b.genome.neural_network.weights
    n_layers = min(len(wa), len(wb))
    dom_a = _dominance_score(parent_a)
    dom_b = _dominance_score(parent_b)
    total = dom_a + dom_b
    p_a = 0.5 if total <= 0 else dom_a / total
    for layer_index in range(n_layers):
        la, lb = wa[layer_index], wb[layer_index]
        if la.shape != lb.shape:
            genome.neural_network.weights[layer_index] = la.copy()
            continue
        if mode == "block_crossover":
            genome.neural_network.weights[layer_index] = (la if rng.random() < 0.5 else lb).copy()
        elif mode == "dominant_lvl":
            genome.neural_network.weights[layer_index] = (la if rng.random() < p_a else lb).copy()
        elif mode == "interleave":
            genome.neural_network.weights[layer_index] = (la if layer_index % 2 == 0 else lb).copy()
        else:  # chaotic_mutation: element-wise mask mix, then aggressive mutation
            mask = np.random.default_rng(seed + layer_index).random(la.shape) < 0.5
            genome.neural_network.weights[layer_index] = np.where(mask, la, lb).copy()
    pa_biases = parent_a.genome.neural_network.biases
    for i in range(min(len(genome.neural_network.biases), len(pa_biases))):
        genome.neural_network.biases[i] = pa_biases[i].copy()


def choose_behavior_program(parent_a, parent_b, mode, rng):
    """Inherit the ΔCaptN program WHOLE from one parent (command sections and
    control-flow are never split). Returns ``(program, origin)``."""
    if mode == "dominant_lvl":
        if _dominance_score(parent_a) >= _dominance_score(parent_b):
            return parent_a.behavior_program, "A_dominant"
        return parent_b.behavior_program, "B_dominant"
    if mode == "interleave":
        return parent_a.behavior_program, "A"
    # block_crossover / chaotic_mutation: deterministic coin flip
    source = "A" if rng.random() < 0.5 else "B"
    program = parent_a.behavior_program if source == "A" else parent_b.behavior_program
    return program, source


def build_offspring(parent_a, parent_b, name, seed, mutation_rate, mode, intensity=0.5) -> Genome:
    """Run the requested crossover algorithm and return a validated child Genome.

    Raises ``ValueError`` if the offspring genome is structurally invalid.
    """
    rng = random.Random(seed)
    seed = seed if seed is not None else rng.randrange(1, 2**31)
    if mode == "block_crossover":
        traits, inherited, mutations = _block_crossover_traits(parent_a, parent_b, rng, mutation_rate)
    elif mode == "dominant_lvl":
        traits, inherited, mutations = _dominant_lvl_traits(parent_a, parent_b, rng, mutation_rate)
    elif mode == "interleave":
        traits, inherited, mutations = _interleave_traits(parent_a, parent_b, rng, mutation_rate)
    elif mode == "chaotic_mutation":
        traits, inherited, mutations = _chaotic_mutation_traits(parent_a, parent_b, rng, mutation_rate, intensity)
    else:
        raise ValueError(f"Unsupported evolution mode: {mode}")
    genome = Genome(
        traits=traits,
        seed=seed,
        generation=max(parent_a.genome.generation, parent_b.genome.generation) + 1,
        lineage=[parent_a.id, parent_b.id],
    )
    _crossover_network(genome, parent_a, parent_b, mode, rng, seed)
    genome.original_genome = {
        "traits": {k: v.value for k, v in genome.traits.items()},
        "neural_network": genome.neural_network.to_dict(),
        "version": 0,
    }
    # Controlled mutation through the existing mutation engine.
    mutation_std = 0.1 * (1.0 + min(1.0, max(0.0, intensity))) if mode == "chaotic_mutation" else 0.1
    genome.neural_network.mutate(mutation_rate=mutation_rate, mutation_std=mutation_std)
    genome._update_checksum()
    if not genome.validate():
        raise ValueError("Offspring genome rejected: structurally invalid crossover result")
    genome.evolution_history.append({
        "event": "crossover",
        "mode": mode,
        "parents": [parent_a.id, parent_b.id],
        "generation": genome.generation,
        "seed": seed,
        "inherited": inherited,
        "mutations": mutations,
        "validation": "passed",
    })
    genome.update_version()
    return genome