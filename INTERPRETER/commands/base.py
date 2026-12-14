"""
BaseCommand: Abstract base class for all warrior commands.
Commands are registered in the CommandRegistry and executed by the Interpreter.
"""
from abc import ABC, abstractmethod
from typing import Any, Optional


class BaseCommand(ABC):
    """
    Base class for all warrior commands.
    
    Commands must implement:
        - name: Unique command identifier
        - description: Human-readable description
        - execute(): Process the command and return results
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique name for this command."""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """Human-readable description of what this command does."""
        pass

    @abstractmethod
    def execute(self, context: dict) -> dict:
        """
        Execute the command.
        
        Args:
            context: Dictionary containing warrior state and simulation state.
            
        Returns:
            Dictionary with results, messages, and side effects.
        """
        pass

    def validate(self, context: dict) -> Optional[str]:
        """
        Validate preconditions for command execution.
        
        Returns:
            Error message string if validation fails, None if valid.
        """
        return None
