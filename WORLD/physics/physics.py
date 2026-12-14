"""
Physics: Handles collision, range, and damage calculations.
"""
from typing import Tuple

class PhysicsEngine:
    @staticmethod
    def calculate_damage(attacker_strength: float, defender_armor: float, critical: bool = False) -> float:
        """
        Base damage formula: (Strength * 10) - Armor
        """
        base_damage = (attacker_strength * 10) - defender_armor
        damage = max(1.0, base_damage)
        if critical:
            damage *= 1.5
        return damage

    @staticmethod
    def is_in_range(pos1: Tuple[int, int], pos2: Tuple[int, int], range_val: int) -> bool:
        dist = abs(pos1[0] - pos2[0]) + abs(pos1[1] - pos2[1])
        return dist <= range_val
