"""Generate diverse, valid Warrior populations for training and arena testing."""
from __future__ import annotations
import random
from typing import Optional
from CORE.identity.warrior_identity import create_warrior_id
from CORE.genome.genome import Genome, DEFAULT_TRAITS, GenomeTrait
from CORE.memory.memory import WarriorMemory
from CORE.warrior import Warrior
from EVOLUTION.crossover import CROSSOVER_MODES

ARCHETYPES = ("berserker", "guardian", "survivor", "tactician", "predator", "scout", "opportunist", "adaptive")

PROGRAMS = {
    "berserker": """START:\nRUN OBSERVE\nIF enemy_distance <= 1 THEN\n RUN ATTACK\nELSE\n RUN APPROACH\nEND\nIF health_percent < 15 THEN\n RUN RETREAT\nEND\nRUN LEARN\n""",
    "guardian": """START:\nRUN OBSERVE\nIF under_attack THEN\n RUN BLOCK\nELSE\n IF enemy_distance <= 1 THEN\n  RUN ATTACK\n ELSE\n  RUN APPROACH\n END\nEND\nRUN LEARN\n""",
    "survivor": """START:\nRUN OBSERVE\nIF health_percent < 40 THEN\n RUN RETREAT\nELSE\n IF enemy_distance <= 1 THEN\n  RUN ATTACK\n ELSE\n  RUN APPROACH\n END\nEND\nRUN LEARN\n""",
    "tactician": """START:\nRUN OBSERVE\nRUN ANALYZE_OPPONENT\nIF enemy_distance <= 1 AND enemy_health < 35 THEN\n RUN ATTACK\nELSE\n IF under_attack THEN\n  RUN DODGE\n ELSE\n  RUN NEURAL_DECIDE\n END\nEND\nRUN LEARN\n""",
    "predator": """START:\nRUN OBSERVE\nIF enemy_distance <= 1 THEN\n RUN ATTACK\nELSE\n RUN APPROACH\nEND\nRUN PREDICT_NEXT_ACTION\nRUN LEARN\n""",
    "scout": """START:\nRUN OBSERVE\nIF enemy_distance <= 1 THEN\n RUN DODGE\nELSE\n RUN EXPLORE\nEND\nRUN LEARN\n""",
    "opportunist": """START:\nRUN OBSERVE\nIF enemy_health < 25 AND enemy_distance <= 1 THEN\n RUN ATTACK\nELSE\n IF under_attack THEN\n  RUN DODGE\n ELSE\n  RUN APPROACH\n END\nEND\nRUN LEARN\n""",
    "adaptive": """START:\nRUN OBSERVE\nRUN ANALYZE\nIF stamina < 12 THEN\n RUN REST\nELSE\n IF health_percent < 25 THEN\n  RUN RETREAT\n ELSE\n  IF enemy_distance <= 1 THEN\n   RUN ATTACK\n  ELSE\n   RUN NEURAL_DECIDE\n  END\n END\nEND\nRUN LEARN\n""",
}

TRAIT_PROFILES = {
    "berserker": {"strength": .28, "agility": .08, "endurance": .04},
    "guardian": {"endurance": .28, "cooperation": .20, "strength": .08},
    "survivor": {"resilience": .25, "adaptability": .24, "luck": .08},
    "tactician": {"intelligence": .28, "focus": .22, "intuition": .15},
    "predator": {"agility": .25, "instinct": .25, "strength": .12},
    "scout": {"speed": .25, "intuition": .2, "luck": .18},
    "opportunist": {"agility": .18, "adaptability": .22, "focus": .12},
    "adaptive": {"adaptability": .3, "intelligence": .12, "memory": .15},
}

class WarriorGenerationFactory:
    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)

    def generate(self, count: int = 20, mode: str = "mixed", archetypes: Optional[list[str]] = None,
                 mutation: float = 0.08, name_prefix: str = "TRAIN", target: Warrior | None = None,
                 parents: Optional[list[Warrior]] = None) -> list[Warrior]:
        if not 1 <= int(count) <= 5000:
            raise ValueError("Population size must be between 1 and 5000")
        mode = mode.lower()
        allowed = [a.lower() for a in (archetypes or ARCHETYPES) if a.lower() in ARCHETYPES]
        if not allowed: allowed = list(ARCHETYPES)
        if mode not in {"mixed", "random", "archetype", "specialist", "adversarial", "evolutionary"} | set(CROSSOVER_MODES):
            raise ValueError(f"Unsupported generation mode: {mode}")
        if mode == "adversarial" and target is None:
            raise ValueError("Adversarial generation requires a target Warrior")
        if mode == "evolutionary" and len({p.id for p in (parents or [])}) < 2:
            raise ValueError("Evolutionary generation requires at least two distinct parent Warriors")
        if mode in CROSSOVER_MODES and len({p.id for p in (parents or [])}) < 2:
            raise ValueError(f"{mode} generation requires at least two distinct parent Warriors")
        if mode == "evolutionary" or mode in CROSSOVER_MODES:
            from EVOLUTION.genetics import breed
            descendants = []
            for index in range(int(count)):
                parent_a = self.rng.choice(parents)
                alternatives = [p for p in parents if p.id != parent_a.id]
                parent_b = self.rng.choice(alternatives)
                child = breed(parent_a, parent_b, f"{name_prefix}_{index + 1:04d}",
                              seed=self.rng.randrange(1, 2**31 - 1), mutation_rate=mutation,
                              evolution_mode=mode if mode in CROSSOVER_MODES else None)
                child.provenance["factory_mode"] = mode
                descendants.append(child)
            return descendants
        if mode == "adversarial":
            weak = []
            for trait, counter in (("agility", "tactician"), ("endurance", "berserker"),
                                   ("intelligence", "opportunist"), ("resilience", "predator"),
                                   ("strength", "guardian")):
                gene = target.genome.get_trait(trait)
                if gene and gene.value < 0.55: weak.append(counter)
            allowed = list(dict.fromkeys(weak or ["tactician", "opportunist", "predator", "berserker"]))
        result = []
        for index in range(int(count)):
            archetype = self.rng.choice(allowed) if mode in {"mixed", "random", "adversarial"} else allowed[index % len(allowed)]
            seed = self.rng.randrange(1, 2**31 - 1)
            identity = create_warrior_id(f"{name_prefix}_{index + 1:04d}_{archetype.upper()}", seed)
            traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
            profile = TRAIT_PROFILES[archetype]
            for trait, boost in profile.items():
                traits[trait].value = min(1.0, max(0.0, traits[trait].value + boost + self.rng.uniform(-.08, .08)))
            # Each individual receives small, reproducible deviations, not a copy-pasted stat block.
            for trait in traits.values():
                trait.value = min(1.0, max(0.0, trait.value + self.rng.uniform(-.06, .06)))
            genome = Genome(traits=traits, seed=seed, generation=0, lineage=[])
            if mode == "specialist":
                genome.neural_network.mutate(mutation_rate=min(1.0, mutation * 1.5))
                genome._update_checksum()
            program = PROGRAMS[archetype]
            warrior = Warrior(identity=identity, genome=genome, memory=WarriorMemory(), behavior_program=program,
                              provenance={"origin": "generation_factory", "archetype": archetype, "factory_mode": mode,
                                           "adversarial_target": target.id if mode == "adversarial" else None})
            warrior.statistics.update({"wins": 0, "losses": 0, "battles": 0, "damage_dealt": 0.0, "damage_received": 0.0})
            result.append(warrior)
        return result
