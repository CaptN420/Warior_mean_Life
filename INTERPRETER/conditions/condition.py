"""
Condition: Defines preconditions for command execution.
Conditions are evaluated before commands are executed.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Any


class ConditionResult(Enum):
    """Result of a condition evaluation."""
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"


@dataclass
class Condition:
    """
    A precondition that must be met before a command executes.
    
    Attributes:
        type: Type of condition to check
        target: What to check (trait name, item name, etc.)
        operator: Comparison operator (gte, lte, eq, etc.)
        value: Threshold value
    """
    type: str
    target: Optional[str] = None
    operator: str = "gte"
    value: float = 0.0

    def evaluate(self, context: dict) -> ConditionResult:
        """
        Evaluate this condition against the context.
        
        Returns:
            ConditionResult indicating pass/fail/unknown.
        """
        # This is a base implementation; subclasses would override
        return ConditionResult.UNKNOWN

    def __str__(self) -> str:
        return f"{self.type} {self.operator} {self.value}"
