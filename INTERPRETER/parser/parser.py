"""
CommandParser: Parse raw input into structured commands.

Supported syntax:
    <action> [target] [options]
    
Examples:
    "attack warrior_1"
    "use potion health"
    "train strength"
    "status"
    "inventory"
"""
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ParsedCommand:
    """Structured representation of a parsed command."""
    command: str
    target: Optional[str] = None
    context: dict = field(default_factory=dict)
    conditions: list = field(default_factory=list)
    success: bool = True
    error: Optional[str] = None


class CommandParser:
    """
    Parse raw input strings into structured commands.
    
    Supports:
        - Simple commands: "action"
        - Commands with targets: "action target"
        - Commands with options: "action --option value"
        - Multiple commands separated by semicolons
    """

    # Known action verbs
    ACTIONS = {
        'attack', 'defend', 'flee', 'use', 'train', 'rest',
        'status', 'inventory', 'equip', 'unequip', 'drop',
        'move', 'explore', 'rest', 'sleep', 'meditate',
        'learn', 'evolve', 'mutate', 'trade', 'talk',
        'create', 'delete', 'save', 'load', 'backup'
    }

    def parse(self, raw: str) -> ParsedCommand:
        """
        Parse a raw command string.
        
        Args:
            raw: Raw input string.
            
        Returns:
            ParsedCommand with structured components.
        """
        raw = raw.strip()
        if not raw:
            return ParsedCommand(command="", success=False, error="Empty command")

        # Handle multiple commands
        if ';' in raw:
            parts = raw.split(';')
            results = [self.parse(p.strip()) for p in parts if p.strip()]
            # Return first result for single-command processing
            return results[0] if results else ParsedCommand(command="", success=False, error="No valid commands")

        # Tokenize
        tokens = self._tokenize(raw)
        if not tokens:
            return ParsedCommand(command="", success=False, error="Could not tokenize input")

        command = tokens[0].lower()
        target = tokens[1] if len(tokens) > 1 else None
        context = self._extract_options(tokens[2:] if len(tokens) > 2 else [])

        # Validate command
        if command not in self.ACTIONS and not self._is_known_command(command):
            return ParsedCommand(
                command=command,
                target=target,
                context=context,
                success=False,
                error=f"Unknown command: {command}"
            )

        return ParsedCommand(
            command=command,
            target=target,
            context=context,
            conditions=[],
            success=True
        )

    def _tokenize(self, raw: str) -> list[str]:
        """Split input into tokens, handling quoted strings."""
        tokens = []
        current = []
        in_quote = False
        quote_char = None
        
        for char in raw:
            if char in ('"', "'") and not in_quote:
                in_quote = True
                quote_char = char
            elif char == quote_char and in_quote:
                in_quote = False
                quote_char = None
            elif char == ' ' and not in_quote:
                if current:
                    tokens.append(''.join(current))
                    current = []
            else:
                current.append(char)
        
        if current:
            tokens.append(''.join(current))
        
        return tokens

    def _extract_options(self, tokens: list[str]) -> dict:
        """Extract --key value options from tokens."""
        options = {}
        i = 0
        while i < len(tokens) - 1:
            if tokens[i].startswith('--'):
                key = tokens[i][2:]
                value = tokens[i + 1]
                # Try to convert to number
                try:
                    value = int(value)
                except ValueError:
                    try:
                        value = float(value)
                    except ValueError:
                        pass
                options[key] = value
                i += 2
            else:
                i += 1
        return options

    def _is_known_command(self, command: str) -> bool:
        """Check if command is registered in the system."""
        from ..commands.registry import CommandRegistry
        return command in CommandRegistry.list_commands()

    def help(self) -> str:
        """Return help text for available commands."""
        lines = ["Available commands:", ""]
        for action in sorted(self.ACTIONS):
            lines.append(f"  {action}")
        lines.append("")
        lines.append("Options: --key value")
        lines.append("Multiple commands: cmd1; cmd2")
        return "\n".join(lines)
