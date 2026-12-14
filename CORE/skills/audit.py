"""
Audit System: Records every modification to warrior skills and data.
"""
import time
from dataclasses import dataclass
from typing import List, Optional, Any

@dataclass
class AuditEntry:
    timestamp: float
    warrior_id: str
    skill_name: str
    field: str  # e.g., "mastery", "experience"
    old_value: Any
    new_value: Any
    source: str  # "SIMULATION", "SANDBOX", "ADMIN"
    event_id: Optional[str] = None

class AuditLog:
    def __init__(self):
        self.logs: List[AuditEntry] = []

    def record(self, warrior_id: str, skill_name: str, field: str, old_val: Any, new_val: Any, source: str, event_id: str = None):
        entry = AuditEntry(time.time(), warrior_id, skill_name, field, old_val, new_val, source, event_id)
        self.logs.append(entry)
        # In a real system, this would also write to a file/database
        print(f"AUDIT [{source}]: {warrior_id} | {skill_name}.{field} | {old_val} -> {new_val}")

# Global audit log instance
audit_log = AuditLog()
