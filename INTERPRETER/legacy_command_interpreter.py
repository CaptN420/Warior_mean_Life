"""
Interpreter: Core command processing engine.

The interpreter:
    - Parses raw input into structured commands
    - Evaluates conditions before execution
    - Executes commands through the execution engine
    - Logs all actions for audit trails
"""
import logging
from typing import Optional, Callable, Any
from dataclasses import dataclass
from .parser.parser import CommandParser, ParsedCommand
from .conditions.condition import ConditionResult
from .conditions.evaluator import ConditionEvaluator
from .commands.registry import CommandRegistry
from .execution.engine import ExecutionEngine

logger = logging.getLogger(__name__)


@dataclass
class InterpretResult:
    """Result of interpreting a command."""
    success: bool
    message: str
    output: dict = None
    error: Optional[str] = None

    def __post_init__(self):
        if self.output is None:
            self.output = {}


class Interpreter:
    """
    Process commands and execute warrior actions.
    
    The interpreter is the central hub for all warrior behavior.
    It parses input, evaluates conditions, and executes commands.
    """

    def __init__(
        self,
        command_registry: Optional[CommandRegistry] = None,
        condition_evaluator: Optional[ConditionEvaluator] = None,
        execution_engine: Optional[ExecutionEngine] = None
    ):
        """
        Initialize the interpreter.
        
        Args:
            command_registry: Registry of available commands.
            condition_evaluator: Evaluator for preconditions.
            execution_engine: Engine for executing commands.
        """
        self.parser = CommandParser()
        self.command_registry = command_registry or CommandRegistry()
        self.condition_evaluator = condition_evaluator or ConditionEvaluator()
        self.execution_engine = execution_engine or ExecutionEngine()

    def interpret(self, raw_input: str) -> InterpretResult:
        """
        Interpret a raw string input into an action.
        
        Args:
            raw_input: Raw command string from user or system.
            
        Returns:
            InterpretResult with success/failure status.
        """
        # Parse
        parsed = self.parser.parse(raw_input)
        if not parsed.success:
            return InterpretResult(
                success=False,
                message=f"Parse error: {parsed.error}",
                error=parsed.error
            )

        # Check conditions
        if parsed.conditions:
            for cond in parsed.conditions:
                result = self.condition_evaluator.evaluate(cond)
                if result != ConditionResult.PASS:
                    return InterpretResult(
                        success=False,
                        message=f"Condition failed: {cond}",
                        error=f"Condition '{cond}' not met ({result.value})"
                    )

        # Execute
        try:
            output = self.execution_engine.execute(
                command=parsed.command,
                context=parsed.context
            )
            return InterpretResult(
                success=True,
                message=f"Executed: {parsed.command}",
                output=output
            )
        except Exception as e:
            logger.error(f"Execution failed: {e}")
            return InterpretResult(
                success=False,
                message=f"Execution error: {str(e)}",
                error=str(e)
            )

    def register_command(self, name: str, handler: Callable) -> None:
        """Register a command handler by name."""
        self.command_registry.register(name, handler)

    def list_commands(self) -> list[str]:
        """List all registered command names."""
        return self.command_registry.list_commands()
