"""
Training commands: train, status.
These commands handle warrior training and status display.
"""
from .base import BaseCommand


class TrainCommand(BaseCommand):
    """Train a specific trait."""
    
    @property
    def name(self) -> str:
        return "train"
    
    @property
    def description(self) -> str:
        return "Train a specific trait (strength, speed, etc.)"
    
    def execute(self, context: dict) -> dict:
        trait_name = context.get('target')
        if not trait_name:
            return {"success": False, "error": "Trait name required"}
        
        # Training increases trait value
        gain = 0.01 + context.get('warrior', {}).genome.get_trait('focus', None)
        if gain:
            gain = 0.01 + gain.value * 0.02
        
        return {
            "success": True,
            "action": "train",
            "trait": trait_name,
            "gain": gain,
            "message": f"Trained {trait_name}, gained {gain:.3f}"
        }
    
    def validate(self, context: dict) -> str:
        if not context.get('target'):
            return "Trait name required"
        return None


class StatusCommand(BaseCommand):
    """Show warrior status."""
    
    @property
    def name(self) -> str:
        return "status"
    
    @property
    def description(self) -> str:
        return "Show current warrior status"
    
    def execute(self, context: dict) -> dict:
        warrior = context.get('warrior')
        if not warrior:
            return {"success": False, "error": "No warrior in context"}
        
        genome = warrior.genome
        summary = genome.summary()
        
        return {
            "success": True,
            "action": "status",
            "summary": summary,
            "message": summary
        }
    
    def validate(self, context: dict) -> str:
        return None
