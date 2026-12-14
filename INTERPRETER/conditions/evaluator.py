"""
ConditionEvaluator: Evaluates preconditions for command execution.
"""
from typing import Optional
from .condition import Condition, ConditionResult


class ConditionEvaluator:
    """
    Evaluate conditions against warrior state.
    
    Conditions check:
        - Trait values (strength >= 0.5)
        - Inventory items (has potion)
        - Status effects (not poisoned)
        - Environmental factors (in_arena)
    """

    def evaluate(self, condition: Condition, context: dict) -> ConditionResult:
        """
        Evaluate a condition against the context.
        
        Args:
            condition: The condition to evaluate.
            context: The current simulation context.
            
        Returns:
            ConditionResult indicating pass/fail/unknown.
        """
        warrior = context.get('warrior')
        if not warrior:
            return ConditionResult.UNKNOWN

        # Trait conditions
        if condition.type == 'trait':
            trait = warrior.genome.get_trait(condition.target)
            if trait is None:
                return ConditionResult.UNKNOWN
            
            value = trait.value
            if condition.operator == 'gte':
                return ConditionResult.PASS if value >= condition.value else ConditionResult.FAIL
            elif condition.operator == 'lte':
                return ConditionResult.PASS if value <= condition.value else ConditionResult.FAIL
            elif condition.operator == 'eq':
                return ConditionResult.PASS if abs(value - condition.value) < 0.01 else ConditionResult.FAIL
        
        # Item conditions
        elif condition.type == 'item':
            inventory = context.get('inventory', {})
            if condition.target in inventory:
                return ConditionResult.PASS
            return ConditionResult.FAIL
        
        # Status conditions
        elif condition.type == 'status':
            status = context.get('status', {})
            if condition.target in status:
                return ConditionResult.PASS
            return ConditionResult.FAIL
        
        return ConditionResult.UNKNOWN

    def check_all(self, conditions: list[Condition], context: dict) -> bool:
        """
        Check if all conditions pass.
        
        Returns:
            True if all conditions pass, False otherwise.
        """
        for cond in conditions:
            result = self.evaluate(cond, context)
            if result != ConditionResult.PASS:
                return False
        return True
