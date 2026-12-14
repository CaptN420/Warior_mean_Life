"""
Conditions module: Defines preconditions for command execution.
Conditions are evaluated before commands are executed.
"""
from .condition import Condition, ConditionResult
from .evaluator import ConditionEvaluator

__all__ = ["Condition", "ConditionResult", "ConditionEvaluator"]
