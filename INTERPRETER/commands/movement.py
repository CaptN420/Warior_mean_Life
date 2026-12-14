"""
Movement commands: move, explore.
These commands handle warrior movement in the world.
"""
from .base import BaseCommand


class MoveCommand(BaseCommand):
    """Move warrior in a direction."""
    
    @property
    def name(self) -> str:
        return "move"
    
    @property
    def description(self) -> str:
        return "Move warrior in a direction (north, south, east, west)"
    
    def execute(self, context: dict) -> dict:
        direction = context.get('target', 'north')
        speed = context.get('warrior', {}).genome.get_trait('speed') if context.get('warrior') else None
        
        move_distance = speed.value * 10 if speed else 5.0
        
        return {
            "success": True,
            "action": "move",
            "direction": direction,
            "distance": move_distance,
            "message": f"Moved {direction} for {move_distance:.1f} units"
        }
    
    def validate(self, context: dict) -> str:
        valid_dirs = ['north', 'south', 'east', 'west', 'up', 'down']
        direction = context.get('target', '')
        if direction and direction not in valid_dirs:
            return f"Invalid direction: {direction}. Use: {', '.join(valid_dirs)}"
        return None


class ExploreCommand(BaseCommand):
    """Explore the surrounding area."""
    
    @property
    def name(self) -> str:
        return "explore"
    
    @property
    def description(self) -> str:
        return "Explore the surrounding area for events"
    
    def execute(self, context: dict) -> dict:
        intuition = context.get('warrior', {}).genome.get_trait('intuition') if context.get('warrior') else None
        luck = context.get('warrior', {}).genome.get_trait('luck') if context.get('warrior') else None
        
        explore_bonus = (intuition.value * 0.3 + luck.value * 0.2) if intuition and luck else 0.1
        
        events = ["found a healing spring", "encountered a rival", "discovered a resource", "nothing of interest"]
        import random
        event = random.choice(events)
        
        return {
            "success": True,
            "action": "explore",
            "event": event,
            "bonus": explore_bonus,
            "message": f"Explored and {event}"
        }
    
    def validate(self, context: dict) -> str:
        return None
