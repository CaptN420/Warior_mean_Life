"""Genetic inheritance and lineage operations for Warrior generations."""
from __future__ import annotations
import random, copy
from CORE.warrior import Warrior
from CORE.genome.genome import Genome, GenomeTrait
from CORE.memory.memory import WarriorMemory
from CORE.identity.warrior_identity import create_warrior_id, WarriorIdentity


def breed(parent_a: Warrior, parent_b: Warrior, name: str = "DESCENDANT", seed: int | None = None,
          mutation_rate: float = 0.05, evolution_mode: str | None = None,
          intensity: float = 0.5) -> Warrior:
    if not 0 <= mutation_rate <= 1: raise ValueError("mutation_rate must be between 0 and 1")
    rng = random.Random(seed)
    seed = seed if seed is not None else rng.randrange(1, 2**31)
    mode = (evolution_mode or "random").lower()
    if mode != "random":
        return _breed_crossover(parent_a, parent_b, name, seed, mutation_rate, mode, intensity, rng)
    traits = {}
    common = set(parent_a.genome.traits) & set(parent_b.genome.traits)
    for trait_name in common:
        a, b = parent_a.genome.traits[trait_name], parent_b.genome.traits[trait_name]
        value = a.value if rng.random() < .5 else b.value
        if rng.random() < mutation_rate: value += rng.uniform(-a.mutability, a.mutability)
        traits[trait_name] = GenomeTrait(trait_name, a.category, min(1.0, max(0.0, value)),
                                         (a.mutability + b.mutability) / 2, (a.baseline + b.baseline) / 2)
    genome = Genome(traits=traits, seed=seed, generation=max(parent_a.genome.generation, parent_b.genome.generation) + 1,
                    lineage=[parent_a.id, parent_b.id])
    # Inherit network weights by selecting each parent's matching tensor elements.
    import numpy as np
    for layer_index in range(min(len(parent_a.genome.neural_network.weights), len(parent_b.genome.neural_network.weights))):
        wa = parent_a.genome.neural_network.weights[layer_index]
        wb = parent_b.genome.neural_network.weights[layer_index]
        if wa.shape == wb.shape:
            mask = np.random.default_rng(seed + layer_index).random(wa.shape) < .5
            genome.neural_network.weights[layer_index] = np.where(mask, wa, wb).copy()
    # Snapshot the inherited (pre-mutation) genome as this descendant's baseline.
    genome.original_genome = {"traits": {k: v.value for k, v in genome.traits.items()},
                              "neural_network": genome.neural_network.to_dict(), "version": 0}
    genome.neural_network.mutate(mutation_rate=mutation_rate)
    genome.evolution_history.append({"event": "crossover", "parents": [parent_a.id, parent_b.id], "generation": genome.generation})
    genome.update_version()
    identity = create_warrior_id(name, seed)
    identity = WarriorIdentity(identity.warrior_id, identity.name, identity.created_at, identity.seed,
                               (parent_a.id, parent_b.id))
    child = Warrior(identity=identity, genome=genome, memory=WarriorMemory(),
                    provenance={"origin": "reproduction", "parents": [parent_a.id, parent_b.id]})
    child.behavior_program = parent_a.behavior_program if rng.random() < .5 else parent_b.behavior_program
    return child


def _breed_crossover(parent_a: Warrior, parent_b: Warrior, name: str, seed: int,
                     mutation_rate: float, mode: str, intensity: float, rng) -> Warrior:
    """Delegate a crossover-mode breed to EVOLUTION/crossover.py (integration, not a
    parallel system). The default 'random' path above is left untouched."""
    from EVOLUTION.crossover import CROSSOVER_MODES, build_offspring, choose_behavior_program
    if mode not in CROSSOVER_MODES:
        raise ValueError(f"Unsupported evolution mode: {mode}")
    genome = build_offspring(parent_a, parent_b, name, seed, mutation_rate, mode, intensity)
    identity = create_warrior_id(name, seed)
    identity = WarriorIdentity(identity.warrior_id, identity.name, identity.created_at, identity.seed,
                               (parent_a.id, parent_b.id))
    child = Warrior(identity=identity, genome=genome, memory=WarriorMemory(),
                    provenance={"origin": "reproduction", "parents": [parent_a.id, parent_b.id],
                                "evolution_mode": mode, "crossover_seed": seed})
    program, origin = choose_behavior_program(parent_a, parent_b, mode, rng)
    child.behavior_program = program
    child.provenance["behavior_program_origin"] = origin
    return child
