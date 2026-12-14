"""
CommandRegistry: Manages registration and lookup of warrior commands.
Commands are registered by name and can be executed by the Interpreter.
"""
from typing import Optional, Callable, Any
from .base import BaseCommand


class CommandRegistry:
    """
    Registry for warrior commands.
    
    Commands are registered by name and can be looked up by the Interpreter.
    Removing a command does not affect other commands.
    """
    _commands: dict[str, BaseCommand] = {}

    def register(self, command: BaseCommand) -> None:
        """
        Register a command.
        
        Args:
            command: Command instance to register.
        """
        self._commands[command.name] = command

    def unregister(self, name: str) -> bool:
        """
        Unregister a command by name.
        
        Returns:
            True if command was found and removed.
        """
        if name in self._commands:
            del self._commands[name]
            return True
        return False

    def get(self, name: str) -> Optional[BaseCommand]:
        """
        Get a command by name.
        
        Returns:
            Command instance, or None if not found.
        """
        return self._commands.get(name)

    def list_commands(self) -> list[str]:
        """List all registered command names."""
        return list(self._commands.keys())

    def execute(self, name: str, context: dict) -> dict:
        """
        Execute a command by name.
        
        Args:
            name: Command name.
            context: Execution context.
            
        Returns:
            Result dictionary from command execution.
        """
        command = self._commands.get(name)
        if command is None:
            return {"success": False, "error": f"Unknown command: {name}"}
        
        # Validate
        error = command.validate(context)
        if error:
            return {"success": False, "error": error}
        
        # Execute
        return command.execute(context)

    @classmethod
    def list_commands(cls) -> list[str]:
        """Class method to list all registered commands."""
        return list(cls._commands.keys())
