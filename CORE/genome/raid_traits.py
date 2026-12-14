"""Raid-specific genome traits and a builder for raid-squad warriors.

The base project genome uses a 0.0-1.0 trait scale and a fixed DEFAULT_TRAITS set.
Raid warriors (BLACK_LOOTERS) are specified on a 0-100 scale and need extra traits
(robustness, defense, analysis, perception, leadership, opportunism, loot_greed).

This module ADDS those traits without modifying DEFAULT_TRAITS, so existing
genomes, checksums, factory output and tests are untouched. The 0-100 spec values
are normalised to the genome's 0.0-1.0 scale, and endurance/intelligence are
derived from robustness/analysis so Warrior health/mana compute sensibly.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional

from .genome import DEFAULT_TRAITS, Genome, GenomeTrait, TraitCategory

# Traits the raid doctrine references that the base genome does not define.
RAID_TRAITS: Dict[str, dict] = {
    "robustness": {"category": TraitCategory.PHYSICAL, "baseline": 0.5, "mutability": 0.10},
    "defense": {"category": TraitCategory.PHYSICAL, "baseline": 0.5, "mutability": 0.10},
    "analysis": {"category": TraitCategory.MENTAL, "baseline": 0.5, "mutability": 0.10},
    "perception": {"category": TraitCategory.MENTAL, "baseline": 0.5, "mutability": 0.12},
    "leadership": {"category": TraitCategory.SOCIAL, "baseline": 0.5, "mutability": 0.10},
    "opportunism": {"category": TraitCategory.SOCIAL, "baseline": 0.5, "mutability": 0.12},
    "loot_greed": {"category": TraitCategory.SURVIVAL, "baseline": 0.5, "mutability": 0.08},
}

RAID_TRAIT_NAMES = tuple(RAID_TRAITS)


def raid_trait_names() -> tuple:
    """All trait names a raid genome can carry (base + raid-specific)."""
    return tuple(DEFAULT_TRAITS) + RAID_TRAIT_NAMES


def build_raid_genome(trait_spec: Dict[str, float], seed: int, generation: int = 0,
                      lineage: Optional[Iterable[str]] = None) -> Genome:
    """Build a valid Genome from a 0-100 raid trait specification.

    Values are clamped to the genome's 0.0-1.0 range. Traits named in the spec but
    unknown to the project are still honoured (added as physical traits) so the
    warrior file is never silently dropped.
    """
    if not isinstance(trait_spec, dict):
        raise ValueError("Raid genome spec must be an object of trait -> 0..100 values")
    traits = {name: GenomeTrait(name=name, **spec) for name, spec in DEFAULT_TRAITS.items()}
    for name, spec in RAID_TRAITS.items():
        traits[name] = GenomeTrait(name=name, **spec)

    for name, raw in trait_spec.items():
        value = max(0.0, min(1.0, float(raw) / 100.0))
        if name in traits:
            traits[name].value = value
        else:
            traits[name] = GenomeTrait(name=name, category=TraitCategory.PHYSICAL,
                                       value=value, baseline=value, mutability=0.10)

    # Derive the stats Warrior.__post_init__ reads so health/stamina/mana scale.
    if "robustness" in traits:
        traits["endurance"].value = traits["robustness"].value
    if "analysis" in traits:
        traits["intelligence"].value = traits["analysis"].value

    return Genome(traits=traits, seed=int(seed), generation=int(generation),
                  lineage=list(lineage or []))


def raid_trait_display(genome: Genome, name: str) -> float:
    """Read a trait back on the 0-100 display scale (0.0 if the trait is absent)."""
    trait = genome.get_trait(name)
    return round(trait.value * 100.0, 1) if trait else 0.0