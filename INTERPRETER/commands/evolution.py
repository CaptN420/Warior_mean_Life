"""
Evolution commands: evolve, mutate.
These commands handle warrior evolution and mutation.
"""
from .base import BaseCommand


class EvolveCommand(BaseCommand):
    """Trigger evolution for a warrior."""
    
    @property
    def name(self) -> str:
        return "evolve"
    
    @property
    def description(self) -> str:
        return "Trigger evolution for a warrior"
    
    def execute(self, context: dict) -> dict:
        warrior = context.get('warrior')
        if not warrior:
            return {"success": False, "error": "No warrior in context"}
        
        # Evolution increases generation
        new_genome = warrior.genome.mutate(mutation_rate=0.05)
        
        return {
            "success": True,
            "action": "evolve",
            "new_generation": new_genome.generation,
            "message": f"Evolved to generation {new_genome.generation}"
        }
    
    def validate(self, context: dict) -> str:
        return None


class MutateCommand(BaseCommand):
    """Force mutation on a warrior."""
    
    @property
    def name(self) -> str:
        return "mutate"
    
    @property
    def description(self) -> str:
        return "Force mutation on a warrior's genome"
    
    def execute(self, context: dict) -> dict:
        warrior = context.get('warrior')
        if not warrior:
            return {"success": False, "error": "No warrior in context"}
        
        # Mutation with higher rate
        new_genome = warrior.genome.mutate(mutation_rate=0.3)
        
        return {
            "success": True,
            "action": "mutate",
            "new_generation": new_genome.generation,
            "message": f"Mutated to generation {new_genome.generation}"
        }
    
    def validate(self, context: dict) -> str:
        return None
