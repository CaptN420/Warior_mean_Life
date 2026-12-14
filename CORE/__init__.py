"""
CORE package: The foundational layer of Warrior Road Life.
Contains identity, genome, memory, and persistence modules.
All modules communicate through documented interfaces.
Removing any optional module will not crash unrelated modules.
"""
__version__ = "0.1.0"

from .warrior import Warrior
from .identity.warrior_identity import WarriorIdentity, create_warrior_id
from .genome.genome import Genome
from .memory.memory import WarriorMemory

__all__ = ['Warrior', 'WarriorIdentity', 'create_warrior_id', 'Genome', 'WarriorMemory']
