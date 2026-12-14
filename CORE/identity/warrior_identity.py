"""
WarriorIdentity: Unique identity for each warrior entity.

Attributes:
    warrior_id (str): UUID v4 unique identifier
    name (str): Display name for the warrior
    created_at (float): Unix timestamp of creation
    seed (int): Reproducible random seed for genome generation
    lineage (list[str]): List of ancestor warrior IDs
"""
import uuid
import time
import json
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass(frozen=True)
class WarriorIdentity:
    """Immutable identity for a warrior entity."""
    warrior_id: str
    name: str
    created_at: float
    seed: int
    lineage: tuple = field(default_factory=tuple)

    @classmethod
    def create(cls, name: str, seed: Optional[int] = None) -> 'WarriorIdentity':
        """
        Create a new warrior identity.
        
        Args:
            name: Display name for the warrior
            seed: Optional reproducible seed. If None, a random seed is generated.
            
        Returns:
            New WarriorIdentity instance
        """
        import random
        return cls(
            warrior_id=str(uuid.uuid4()),
            name=name,
            created_at=time.time(),
            seed=seed if seed is not None else random.randint(0, 2**32 - 1),
            lineage=()
        )

    @classmethod
    def from_dict(cls, data: dict) -> 'WarriorIdentity':
        """Restore identity from a persisted dictionary."""
        return cls(
            warrior_id=data['warrior_id'],
            name=data['name'],
            created_at=data['created_at'],
            seed=data['seed'],
            lineage=tuple(data.get('lineage', []))
        )

    def to_dict(self) -> dict:
        """Serialize identity to a portable dictionary."""
        return asdict(self)

    def __str__(self) -> str:
        return f"Warrior<{self.name}> ({self.warrior_id[:8]})"


def create_warrior_id(name: str, seed: Optional[int] = None) -> WarriorIdentity:
    """Factory function for creating warrior identities."""
    return WarriorIdentity.create(name, seed)
