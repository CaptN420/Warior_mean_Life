"""
Genome module: Defines the heritable genetic blueprint of a warrior.
Genomes are portable, reproducible, and independently versioned.
"""
from .genome import Genome, GenomeTrait, TraitCategory
from .genome_serializer import GenomeSerializer

__all__ = ["Genome", "GenomeTrait", "TraitCategory", "GenomeSerializer"]
