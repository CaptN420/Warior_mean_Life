"""Laboratory identities and persistent research histories (phase 6).

Each laboratory develops its own story: unique id, name, configurable
specialization, creation timestamp, and a bounded but persistent history of
experiments. History entries reference warrior IDs (not objects), so a lab's
record survives the gladiator leaving or being deleted.

Hooked into genome evolution + infection milestones via Simulation and
ΔCaptN (optional `laboratory` injection).
"""
from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

MAX_HISTORY_PER_LAB = 200

# Configurable specialization directions (not mandatory fixed types).
SPECIALIZATIONS = (
    "vampire_genetics",
    "werewolf_evolution",
    "adaptive_genome",
    "hybrid_mutation",
    "combat_genetics",
    "spell_heritage",
    "unspecialized",
)


class Laboratory:
    def __init__(self, lab_id: Optional[str] = None, name: str = "Laboratory",
                 specialization: str = "unspecialized", created_at: Optional[float] = None):
        self.lab_id = lab_id or f"LAB-{uuid.uuid4().hex[:8].upper()}"
        self.name = name
        self.specialization = specialization if specialization in SPECIALIZATIONS else "unspecialized"
        self.created_at = created_at or time.time()
        self.history: List[Dict[str, Any]] = []
        self.research_notes: List[Dict[str, Any]] = []

    # ------------------------------------------------------------- history
    def record(self, kind: str, warrior_id: str, outcome: str,
               detail: Dict[str, Any], genome_version: Optional[int] = None,
               experiment_id: Optional[str] = None) -> Dict[str, Any]:
        """Append a traceable experiment entry. Every event references lab id,
        warrior id, genome version, experiment id, timestamp and outcome."""
        experiment_id = experiment_id or f"EXP-{uuid.uuid4().hex[:8].upper()}"
        entry = {
            "entry": len(self.history) + 1,
            "lab_id": self.lab_id,
            "experiment_id": experiment_id,
            "warrior_id": warrior_id,
            "kind": kind,
            "outcome": outcome,
            "genome_version": genome_version,
            "detail": detail,
            "timestamp": time.time(),
        }
        self.history.append(entry)
        del self.history[:-MAX_HISTORY_PER_LAB]
        return entry

    def note(self, text: str, author: str = "system") -> Dict[str, Any]:
        entry = {"author": author, "text": text, "timestamp": time.time()}
        self.research_notes.append(entry)
        del self.research_notes[:-50]
        return entry

    # ---------------------------------------------------------- serialization
    def to_dict(self) -> Dict[str, Any]:
        return {
            "lab_id": self.lab_id,
            "name": self.name,
            "specialization": self.specialization,
            "created_at": self.created_at,
            "history": self.history,
            "research_notes": self.research_notes,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Laboratory":
        lab = cls(lab_id=data.get("lab_id"), name=data.get("name", "Laboratory"),
                  specialization=data.get("specialization", "unspecialized"),
                  created_at=data.get("created_at"))
        lab.history = list(data.get("history") or [])
        lab.research_notes = list(data.get("research_notes") or [])
        return lab


class LaboratoryRegistry:
    """Owns all laboratories; assigns warriors to labs for event hooking."""

    def __init__(self):
        self.labs: Dict[str, Laboratory] = {}

    def create(self, name: str, specialization: str = "unspecialized") -> Laboratory:
        lab = Laboratory(name=name, specialization=specialization)
        self.labs[lab.lab_id] = lab
        return lab

    def get(self, lab_id: str) -> Optional[Laboratory]:
        return self.labs.get(lab_id)

    def list(self) -> List[Dict[str, Any]]:
        return [{"lab_id": lab.lab_id, "name": lab.name,
                 "specialization": lab.specialization,
                 "created_at": lab.created_at,
                 "experiments": len(lab.history)}
                for lab in self.labs.values()]

    def assign(self, warrior, lab_id: str) -> Dict[str, Any]:
        """Assign a warrior to a lab (hooks record evolution/infection events)."""
        lab = self.labs.get(lab_id)
        if lab is None:
            return {"assigned": False, "reason": f"unknown lab '{lab_id}'"}
        warrior.lab_id = lab_id
        lab.record("assignment", warrior.id, "assigned",
                   {"specialization": lab.specialization},
                   genome_version=warrior.genome.version)
        return {"assigned": True, "lab_id": lab_id, "name": lab.name}

    def record_for_warrior(self, warrior, kind: str, outcome: str, detail: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Record an event against the warrior's assigned lab (if any)."""
        lab_id = getattr(warrior, "lab_id", None)
        if not lab_id:
            return None
        lab = self.labs.get(lab_id)
        if lab is None:
            return None
        return lab.record(kind, warrior.id, outcome, detail,
                          genome_version=warrior.genome.version)

    # ---------------------------------------------------------- serialization
    def to_dict(self) -> Dict[str, Any]:
        return {"labs": {lab_id: lab.to_dict() for lab_id, lab in self.labs.items()}}

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "LaboratoryRegistry":
        registry = cls()
        for lab_id, lab_data in ((data or {}).get("labs") or {}).items():
            registry.labs[lab_id] = Laboratory.from_dict(lab_data)
        return registry