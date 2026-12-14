"""Ludus roster and expandable slot management."""
from __future__ import annotations
from typing import Optional
from CORE.warrior import Warrior

class Ludus:
    def __init__(self, initial_slots: int = 5):
        if initial_slots < 1: raise ValueError("A Ludus needs at least one slot")
        self.capacity = initial_slots
        self.slots: dict[int, Warrior] = {}

    def add(self, warrior: Warrior, slot: Optional[int] = None) -> int:
        if any(w.id == warrior.id for w in self.slots.values()):
            raise ValueError("Warrior already belongs to this Ludus")
        if slot is None:
            slot = next((i for i in range(1, self.capacity + 1) if i not in self.slots), None)
        if slot is None:
            raise OverflowError("Ludus is full; expand capacity first")
        if slot < 1 or slot > self.capacity: raise ValueError("Slot is outside Ludus capacity")
        if slot in self.slots: raise ValueError("Slot is already occupied")
        self.slots[slot] = warrior
        return slot

    def expand(self, additional_slots: int = 5) -> int:
        if additional_slots < 1: raise ValueError("Expansion must add at least one slot")
        self.capacity += additional_slots
        return self.capacity

    def remove(self, slot: int) -> Optional[Warrior]:
        return self.slots.pop(slot, None)

    def get(self, slot: int) -> Optional[Warrior]: return self.slots.get(slot)
    def list_warriors(self) -> list[dict]:
        return [{"slot": slot, "id": w.id, "name": w.identity.name, "generation": w.genome.generation,
                 "alive": w.is_alive, "archetype": w.provenance.get("archetype", "custom")}
                for slot, w in sorted(self.slots.items())]

    def to_dict(self) -> dict:
        return {"capacity": self.capacity, "slots": {str(slot): warrior.id for slot, warrior in self.slots.items()}}

    @classmethod
    def from_dict(cls, data: dict, warrior_lookup: dict[str, Warrior]) -> "Ludus":
        ludus = cls(initial_slots=max(1, int(data.get("capacity", 5))))
        for slot_text, warrior_id in data.get("slots", {}).items():
            warrior = warrior_lookup.get(warrior_id)
            if warrior is None:
                raise ValueError(f"Ludus references missing Warrior: {warrior_id}")
            ludus.add(warrior, int(slot_text))
        return ludus
