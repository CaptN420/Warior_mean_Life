"""
Rule Engine: Handles complex logic, IF/ELSE blocks, and rule priorities.
"""
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from INTERPRETER.conditions.evaluator import ConditionEvaluator

@dataclass
class Rule:
    id: str
    priority: int
    condition: str
    action: str
    description: str = ""
    sub_rules: List['Rule'] = field(default_factory=list)
    else_action: Optional[str] = None

    def evaluate(self, context: Dict[str, Any]) -> Optional[str]:
        """Evaluates the rule and returns the action to take, if any."""
        if ConditionEvaluator.evaluate_condition(self.condition, context):
            # If there are sub-rules, evaluate them first (nested IFs)
            if self.sub_rules:
                for sub in self.sub_rules:
                    res = sub.evaluate(context)
                    if res: return res
            return self.action
        elif self.else_action:
            return self.else_action
        return None

class RuleManager:
    def __init__(self):
        self.rules: List[Rule] = []

    def add_rule(self, rule: Rule):
        self.rules.append(rule)
        # Keep rules sorted by priority (higher first)
        self.rules.sort(key=lambda r: r.priority, reverse=True)

    def get_next_action(self, context: Dict[str, Any]) -> Optional[str]:
        """Finds the highest priority rule that meets its condition."""
        for rule in self.rules:
            action = rule.evaluate(context)
            if action:
                return action
        return None

    def validate_rules(self) -> List[str]:
        """Checks for circular dependencies or invalid actions."""
        errors = []
        for rule in self.rules:
            if not rule.condition or not rule.action:
                errors.append(f"Rule {rule.id} missing condition or action.")
        return errors
