"""
ExecutionEngine: Executes commands and manages simulation state.
"""
import logging
from typing import Any, Optional
from ..commands.registry import CommandRegistry

logger = logging.getLogger(__name__)


class ExecutionEngine:
    """
    Execute commands and manage simulation state.
    
    The execution engine:
        - Receives parsed commands from the Interpreter
        - Looks up the appropriate command handler
        - Executes the command with the current context
        - Logs all actions
        - Returns results
    """

    def __init__(self, registry: Optional[CommandRegistry] = None):
        """
        Initialize the execution engine.
        
        Args:
            registry: Command registry for looking up handlers.
        """
        self.registry = registry or CommandRegistry()

    def execute(self, command: str, context: dict) -> dict:
        """
        Execute a command by name.
        
        Args:
            command: Command name.
            context: Execution context containing warrior state.
            
        Returns:
            Result dictionary from command execution.
        """
        logger.debug(f"Executing command: {command}")
        
        result = self.registry.execute(command, context)
        
        logger.debug(f"Command result: {result}")
        return result

    def batch_execute(self, commands: list[dict], context: dict) -> list[dict]:
        """
        Execute multiple commands in sequence.
        
        Args:
            commands: List of command dictionaries.
            context: Execution context.
            
        Returns:
            List of result dictionaries.
        """
        results = []
        for cmd in commands:
            result = self.execute(cmd.get('command', ''), cmd.get('context', context))
            results.append(result)
        return results
