"""
Genome: The heritable genetic blueprint of a warrior.
Supports versioning, mutation, and inheritance.
"""
import json
import random
import hashlib
import math
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum
from ..brain.neural_network import NeuralNetwork

class TraitCategory(Enum):
    PHYSICAL = "physical"
    MENTAL = "mental"
    SOCIAL = "social"
    MAGICAL = "magical"
    SURVIVAL = "survival"

@dataclass
class GenomeTrait:
    name: str
    category: TraitCategory
    value: float = 0.5
    mutability: float = 0.1
    baseline: float = 0.5

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "category": self.category.value,
            "value": self.value,
            "mutability": self.mutability,
            "baseline": self.baseline
        }

DEFAULT_TRAITS: dict[str, dict] = {
    "strength": {"category": TraitCategory.PHYSICAL, "baseline": 0.5, "mutability": 0.15},
    "speed": {"category": TraitCategory.PHYSICAL, "baseline": 0.5, "mutability": 0.15},
    "endurance": {"category": TraitCategory.PHYSICAL, "baseline": 0.5, "mutability": 0.1},
    "agility": {"category": TraitCategory.PHYSICAL, "baseline": 0.5, "mutability": 0.15},
    "intelligence": {"category": TraitCategory.MENTAL, "baseline": 0.5, "mutability": 0.1},
    "memory": {"category": TraitCategory.MENTAL, "baseline": 0.5, "mutability": 0.1},
    "focus": {"category": TraitCategory.MENTAL, "baseline": 0.5, "mutability": 0.12},
    "intuition": {"category": TraitCategory.MENTAL, "baseline": 0.5, "mutability": 0.12},
    "charisma": {"category": TraitCategory.SOCIAL, "baseline": 0.5, "mutability": 0.1},
    "empathy": {"category": TraitCategory.SOCIAL, "baseline": 0.5, "mutability": 0.1},
    "dominance": {"category": TraitCategory.SOCIAL, "baseline": 0.5, "mutability": 0.12},
    "cooperation": {"category": TraitCategory.SOCIAL, "baseline": 0.5, "mutability": 0.1},
    "affinity": {"category": TraitCategory.MAGICAL, "baseline": 0.5, "mutability": 0.08},
    "control": {"category": TraitCategory.MAGICAL, "baseline": 0.5, "mutability": 0.08},
    "reserve": {"category": TraitCategory.MAGICAL, "baseline": 0.5, "mutability": 0.08},
    "versatility": {"category": TraitCategory.MAGICAL, "baseline": 0.5, "mutability": 0.1},
    "luck": {"category": TraitCategory.SURVIVAL, "baseline": 0.5, "mutability": 0.05},
    "adaptability": {"category": TraitCategory.SURVIVAL, "baseline": 0.5, "mutability": 0.12},
    "resilience": {"category": TraitCategory.SURVIVAL, "baseline": 0.5, "mutability": 0.1},
    "instinct": {"category": TraitCategory.SURVIVAL, "baseline": 0.5, "mutability": 0.12},
}

@dataclass
class Genome:
    """Complete heritable blueprint: traits, neural parameters, ancestry and history."""
    VERSION = 1
    traits: Dict[str, GenomeTrait]
    seed: int
    generation: int
    lineage: List[str]
    version: int = 1
    preferences: Dict[str, float] = field(default_factory=dict)
    original_genome: Optional[Dict] = None
    checksum: str = ""
    
    # Neural-network data is serialized independently from inheritable traits.
    neural_network: Optional[NeuralNetwork] = None
    evolution_history: List[Dict[str, Any]] = field(default_factory=list)
    # Lineage-inherited spell heritage (spellbooks, genome curses). Additive:
    # legacy saves load with an empty list and re-seal their checksum.
    heritable_spells: List[Dict[str, Any]] = field(default_factory=list)
    # Phase 7: validated genetic knowledge. Distinct from acquired memory
    # (Warrior.permanent_knowledge). Only explicitly validated records are
    # integrated here; inheritance follows genome mutation/evolution rules.
    # Legacy saves load with an empty list and re-seal their checksum.
    genetic_knowledge: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self):
        if not self.traits:
            self.traits = {k: GenomeTrait(name=k, **v) for k, v in DEFAULT_TRAITS.items()}
        if self.neural_network is None:
            self.neural_network = NeuralNetwork(input_size=10, hidden_size=8, output_size=8, seed=self.seed)
        if self.original_genome is None:
            self.original_genome = {
                "traits": {k: v.value for k, v in self.traits.items()},
                "neural_network": self.neural_network.to_dict(),
                "version": 0,
            }
        if not self.checksum:
            self._update_checksum()

    def _update_checksum(self) -> None:
        """Generates a checksum of the current genome state."""
        # Include neural_network in the checksum
        nn_data = self.neural_network.to_dict() if self.neural_network else {}
        traits_data = {k: v.to_dict() for k, v in self.traits.items()}
        payload = {
            "traits": traits_data, "neural_network": nn_data, "version": self.version,
            "seed": self.seed, "generation": self.generation, "lineage": self.lineage,
            "preferences": self.preferences, "original_genome": self.original_genome,
            "evolution_history": self.evolution_history,
            "heritable_spells": self.heritable_spells,
            "genetic_knowledge": self.genetic_knowledge,
        }
        data = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        self.checksum = hashlib.sha256(data.encode()).hexdigest()

    def validate(self) -> bool:
        """Verify genetic structure, trait ranges, network tensors and checksum."""
        if not self.traits or self.generation < 0 or self.version < 1:
            return False
        try:
            for key, trait in self.traits.items():
                values = (float(trait.value), float(trait.mutability), float(trait.baseline))
                if key != trait.name or not all(math.isfinite(v) for v in values):
                    return False
                value, mutability, baseline = values
                if not (0.0 <= value <= 1.0 and 0.0 <= baseline <= 1.0 and 0.0 <= mutability <= 1.0):
                    return False
        except (TypeError, ValueError, AttributeError):
            return False
        if self.neural_network is None or any(not isinstance(parent, str) for parent in self.lineage):
            return False
        expected = self.checksum
        self._update_checksum()
        actual = self.checksum
        self.checksum = expected
        return bool(expected) and expected == actual

    def set_original(self, traits_dict: Dict[str, GenomeTrait], neural_net: Dict[str, Any]) -> None:
        """Preserves the initial genome as immutable."""
        self.original_genome = {
            "traits": {k: v.value for k, v in traits_dict.items()},
            "neural_network": neural_net,
            "version": 0
        }
        self._update_checksum()

    def update_version(self) -> None:
        """Increments version on any mutation or modification."""
        self.version += 1
        self._update_checksum()

    def to_dict(self) -> dict:
        return {
            "traits": {
                name: {
                    "name": trait.name,
                    "category": trait.category.value,
                    "value": trait.value,
                    "mutability": trait.mutability,
                    "baseline": trait.baseline
                }
                for name, trait in self.traits.items()
            },
            "seed": self.seed,
            "generation": self.generation,
            "lineage": self.lineage,
            "version": self.version,
            "preferences": self.preferences,
            "original_genome": self.original_genome,
            "checksum": self.checksum,
            "neural_network": self.neural_network.to_dict() if self.neural_network else {},
            "evolution_history": self.evolution_history,
            "heritable_spells": self.heritable_spells,
            "genetic_knowledge": self.genetic_knowledge
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'Genome':
        traits: Dict[str, GenomeTrait] = {}
        for name, trait_data in data.get("traits", {}).items():
            traits[name] = GenomeTrait(
                name=trait_data["name"],
                category=TraitCategory(trait_data["category"]),
                value=trait_data["value"],
                mutability=trait_data["mutability"],
                baseline=trait_data["baseline"]
            )
        
        genome = cls(
            traits=traits,
            seed=data["seed"],
            generation=data.get("generation", 0),
            lineage=data.get("lineage", []),
            version=data.get("version", 1),
            preferences=data.get("preferences", {}),
            original_genome=data.get("original_genome"),
            checksum=data.get("checksum", ""),
            neural_network=NeuralNetwork.from_dict(data.get("neural_network", {})),
            evolution_history=data.get("evolution_history", []),
            heritable_spells=data.get("heritable_spells", []) or [],
            genetic_knowledge=data.get("genetic_knowledge", []) or []
        )
        # Older project exports did not include evolution_history or the expanded
        # checksum payload. Re-seal those legacy records after structural parsing.
        if "evolution_history" not in data and not genome.validate():
            genome.checksum = ""
            genome._update_checksum()
        # Legacy saves predate heritable_spells: their checksum was computed
        # without it. Re-seal so validate() passes on load (migration, no data loss).
        if "heritable_spells" not in data and not genome.validate():
            genome.checksum = ""
            genome._update_checksum()
        # Legacy saves predate genetic_knowledge (Phase 7): re-seal likewise.
        if "genetic_knowledge" not in data and not genome.validate():
            genome.checksum = ""
            genome._update_checksum()
        return genome

    def mutate(self, mutation_rate: float = 0.1) -> 'Genome':
        """Creates a mutated copy while preserving the original genetic baseline."""
        import copy
        if not 0.0 <= mutation_rate <= 1.0:
            raise ValueError("mutation_rate must be between 0 and 1")
        new_traits = {}
        rng = random.Random(self.seed + self.version)
        
        for name, trait in self.traits.items():
            if rng.random() < mutation_rate:
                shift = rng.uniform(-trait.mutability, trait.mutability)
                new_value = max(0.0, min(1.0, trait.value + shift))
                new_traits[name] = GenomeTrait(
                    name=trait.name,
                    category=trait.category,
                    value=new_value,
                    mutability=trait.mutability,
                    baseline=trait.baseline
                )
            else:
                new_traits[name] = copy.deepcopy(trait)
        
        # The current implementation uses bounded per-weight mutation on a fixed topology.
        new_nn = copy.deepcopy(self.neural_network)
        if new_nn:
            new_nn.mutate(mutation_rate=mutation_rate)

        new_genome = Genome(
            traits=new_traits,
            seed=self.seed,
            generation=self.generation + 1,
            lineage=list(self.lineage),
            version=self.version,
            preferences=copy.deepcopy(self.preferences),
            original_genome=copy.deepcopy(self.original_genome),
            neural_network=new_nn,
            heritable_spells=copy.deepcopy(self.heritable_spells),
            genetic_knowledge=copy.deepcopy(self.genetic_knowledge)
        )
        new_genome.evolution_history = list(self.evolution_history) + [{
            "event": "mutation", "from_version": self.version, "from_checksum": self.checksum,
            "mutation_rate": mutation_rate, "generation": new_genome.generation
        }]
        new_genome.update_version()
        return new_genome

    def record_evolution(self, event: str = "evolution", details: Optional[Dict[str, Any]] = None) -> None:
        self.evolution_history.append({"event": event, "generation": self.generation, "details": details or {}})
        self.update_version()

    def get_trait(self, name: str) -> Optional[GenomeTrait]:
        return self.traits.get(name)
