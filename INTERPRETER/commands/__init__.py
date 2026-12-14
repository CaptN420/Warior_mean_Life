"""
Commands module: Defines available warrior actions.
Each command is a callable that takes context and returns results.
"""
from .registry import CommandRegistry
from .base import BaseCommand
from . import combat, movement, inventory, training, evolution

__all__ = ["CommandRegistry", "BaseCommand", "combat", "movement", "inventory", "training", "evolution"]
