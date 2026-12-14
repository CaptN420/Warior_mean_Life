"""
WarriorMemory: Experience storage and retrieval for a warrior.

Memories are:
    - Categorized by type (combat, social, learning, survival)
    - Timestamped for chronological ordering
    - Weighted by significance
    - Queryable by category, time range, or keyword
    - Persistent across sessions
"""
import json
import time
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Optional


class MemoryType(Enum):
    """Categories of warrior memories."""
    COMBAT = "combat"
    SOCIAL = "social"
    LEARNING = "learning"
    SURVIVAL = "survival"
    ACHIEVEMENT = "achievement"
    FAILURE = "failure"
    DISCOVERY = "discovery"


@dataclass
class MemoryEntry:
    """
    A single memory entry.
    
    Attributes:
        memory_id: Unique identifier
        type: Category of memory
        content: The memory content
        significance: Weight from 0.0 to 1.0 (higher = more influential)
        timestamp: Unix timestamp of when memory was formed
        tags: Optional keywords for querying
        source: Where this memory originated (event, training, etc.)
    """
    memory_id: str
    type: MemoryType
    content: str
    significance: float = 0.5
    timestamp: float = field(default_factory=time.time)
    tags: list[str] = field(default_factory=list)
    source: str = ""

    def to_dict(self) -> dict:
        return {
            "memory_id": self.memory_id,
            "type": self.type.value,
            "content": self.content,
            "significance": self.significance,
            "timestamp": self.timestamp,
            "tags": self.tags,
            "source": self.source
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'MemoryEntry':
        return MemoryEntry(
            memory_id=data['memory_id'],
            type=MemoryType(data['type']),
            content=data['content'],
            significance=data.get('significance', 0.5),
            timestamp=data.get('timestamp', time.time()),
            tags=data.get('tags', []),
            source=data.get('source', '')
        )


class WarriorMemory:
    """
    Persistent memory store for a warrior.
    
    Memories influence behavior through retrieval patterns.
    High-significance memories are more likely to be recalled.
    """

    def __init__(self, capacity: int = 1000):
        """
        Initialize warrior memory.
        
        Args:
            capacity: Maximum number of memories to store.
        """
        self._memories: list[MemoryEntry] = []
        self.capacity = max(1, int(capacity))

    def store(self, entry: MemoryEntry) -> None:
        """
        Store a new memory.
        
        If capacity is reached, the oldest memory is evicted.
        """
        if not isinstance(entry, MemoryEntry):
            raise TypeError("entry must be a MemoryEntry")
        if not 0.0 <= float(entry.significance) <= 1.0:
            raise ValueError("memory significance must be between 0 and 1")
        if len(self._memories) >= self.capacity:
            # Evict oldest
            self._memories.sort(key=lambda m: m.timestamp)
            self._memories = self._memories[1:]
        self._memories.append(entry)

    def retrieve(
        self,
        memory_type: Optional[MemoryType] = None,
        tags: Optional[list[str]] = None,
        min_significance: float = 0.0,
        limit: int = 10
    ) -> list[MemoryEntry]:
        """
        Retrieve memories matching criteria.
        
        Results are sorted by significance (highest first), then recency.
        """
        results = self._memories[:]
        
        if memory_type:
            results = [m for m in results if m.type == memory_type]
        
        if tags:
            results = [
                m for m in results
                if any(tag in m.tags for tag in tags)
            ]
        
        results = [m for m in results if m.significance >= min_significance]
        results.sort(key=lambda m: (m.significance, m.timestamp), reverse=True)
        
        return results[:limit]

    def forget(self, memory_id: str) -> bool:
        """Remove a memory by ID. Returns True if found and removed."""
        for i, m in enumerate(self._memories):
            if m.memory_id == memory_id:
                self._memories.pop(i)
                return True
        return False

    def clear(self) -> None:
        """Remove all memories."""
        self._memories.clear()

    def count(self, memory_type: Optional[MemoryType] = None) -> int:
        """Count memories, optionally filtered by type."""
        if memory_type is None:
            return len(self._memories)
        return sum(1 for m in self._memories if m.type == memory_type)

    def to_dict(self) -> dict:
        """Serialize memory to portable dictionary."""
        return {
            "memories": [m.to_dict() for m in self._memories],
            "capacity": self.capacity
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'WarriorMemory':
        """Restore memory from serialized dictionary."""
        mem = cls(capacity=data.get("capacity", 1000))
        for mdata in data.get("memories", []):
            mem.store(MemoryEntry.from_dict(mdata))
        return mem

    def to_json(self) -> str:
        """Serialize memory to JSON string."""
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_json(cls, json_str: str) -> 'WarriorMemory':
        """Deserialize memory from JSON string."""
        return cls.from_dict(json.loads(json_str))
