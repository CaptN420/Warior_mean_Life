"""
Identity module: Defines the Warrior identity model.
Every warrior has a unique UUID, name, and creation metadata.
"""
from .warrior_identity import WarriorIdentity, create_warrior_id

__all__ = ["WarriorIdentity", "create_warrior_id"]
