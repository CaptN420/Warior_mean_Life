"""
Combat commands: attack, defend, flee.
These commands handle warrior combat interactions.
"""
from .base import BaseCommand
from typing import Any


class AttackCommand(BaseCommand):
    """Attack another warrior."""
    
    @property
    def name(self) -> str:
        return "attack"
    
    @property
    def description(self) -> str:
        return "Attack another warrior in the arena"
    
    def execute(self, context: dict) -> dict:
        warrior = context.get('warrior')
        target_id = context.get('target')
        
        if not warrior:
            return {"success": False, "error": "No warrior context"}
        if not target_id:
            return {"success": False, "error": "No target specified"}
        
        # Combat calculation
        strength = warrior.genome.get_trait('strength')
        speed = warrior.genome.get_trait('speed')
        
        if strength and speed:
            damage = strength.value * 10 + speed.value * 5
        else:
            damage = 5.0
        
        return {
            "success": True,
            "action": "attack",
            "target": target_id,
            "damage": damage,
            "message": f"Attacked {target_id} for {damage:.1f} damage"
        }
    
    def validate(self, context: dict) -> str:
        if not context.get('target'):
            return "Target required for attack"
        return None


class DefendCommand(BaseCommand):
    """Defend against an attack."""
    
    @property
    def name(self) -> str:
        return "defend"
    
    @property
    def description(self) -> str:
        return "Take a defensive stance"
    
    def execute(self, context: dict) -> dict:
        warrior = context.get('warrior')
        endurance = warrior.genome.get_trait('endurance') if warrior else None
        
        defense_bonus = endurance.value * 5 if endurance else 2.0
        
        return {
            "success": True,
            "action": "defend",
            "defense_bonus": defense_bonus,
            "message": f"Defending with +{defense_bonus:.1f} defense"
        }
    
    def validate(self, context: dict) -> str:
        return None


class FleeCommand(BaseCommand):
    """Attempt to flee from combat."""
    
    @property
    def name(self) -> str:
        return "flee"
    
    @property
    def description(self) -> str:
        return "Attempt to escape combat"
    
    def execute(self, context: dict) -> dict:
        warrior = context.get('warrior')
        agility = warrior.genome.get_trait('agility') if warrior else None
        luck = warrior.genome.get_trait('luck') if warrior else None
        
        flee_chance = 0.3
        if agility:
            flee_chance += agility.value * 0.3
        if luck:
            flee_chance += luck.value * 0.1
        
        import random
        succeeded = random.random() < flee_chance
        
        return {
            "success": True,
            "action": "flee",
            "succeeded": succeeded,
            "chance": flee_chance,
            "message": "Fled successfully!" if succeeded else "Failed to flee!"
        }
    
    def validate(self, context: dict) -> str:
        return None
