"""
GenomeSerializer: Handles serialization and deserialization of genomes.
Supports JSON, backup, and version migration.
"""
import json
import gzip
import os
from pathlib import Path
from typing import Optional
from .genome import Genome


class GenomeSerializer:
    """
    Serialize and deserialize genomes to/from files.
    
    Supports:
        - JSON format (human-readable, portable)
        - Gzip-compressed JSON (compact backups)
        - Version migration on deserialization
    """

    @staticmethod
    def save(genome: Genome, path: str) -> None:
        """
        Save a genome to a JSON file.
        
        Args:
            genome: The genome to serialize.
            path: Output file path.
        """
        data = genome.to_dict()
        data["_meta"] = {
            "format": "warrior_road_life/genome",
            "version": genome.VERSION,
            "compressed": False
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(data, f, indent=2)

    @staticmethod
    def save_backup(genome: Genome, path: str) -> None:
        """
        Save a genome to a gzip-compressed JSON file.
        
        Args:
            genome: The genome to serialize.
            path: Output file path (.gz extension recommended).
        """
        data = genome.to_dict()
        data["_meta"] = {
            "format": "warrior_road_life/genome",
            "version": genome.VERSION,
            "compressed": True
        }
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, 'wt') as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load(cls, path: str) -> Genome:
        """
        Load a genome from a file.
        
        Args:
            path: Path to JSON or .gz file.
            
        Returns:
            Restored Genome instance.
        """
        path_obj = Path(path)
        if path_obj.suffix == '.gz':
            with gzip.open(path, 'rt') as f:
                data = json.load(f)
        else:
            with open(path, 'r') as f:
                data = json.load(f)
        genome = Genome.from_dict(data)
        if not genome.validate():
            raise ValueError("Genome checksum validation failed")
        return genome

    @staticmethod
    def compare(genome_a: Genome, genome_b: Genome) -> dict:
        """
        Compare two genomes and return difference metrics.
        
        Returns:
            Dictionary with similarity score and per-category deltas.
        """
        common_traits = set(genome_a.traits.keys()) & set(genome_b.traits.keys())
        if not common_traits:
            return {"similarity": 0.0, "deltas": {}}
        
        total_delta = 0.0
        deltas: dict[str, float] = {}
        for name in common_traits:
            delta = abs(genome_a.traits[name].value - genome_b.traits[name].value)
            deltas[name] = delta
            total_delta += delta
        
        max_possible = len(common_traits)
        similarity = 1.0 - (total_delta / max_possible)
        
        return {
            "similarity": similarity,
            "deltas": deltas,
            "common_traits": len(common_traits),
            "total_diff": total_delta
        }
