"""
Skill Mastery: Tracks individual skill progression and experience.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
import time

@dataclass
class SkillEntry:
    name: str
    experience: float = 0.0
    mastery: float = 0.0  # 0.0 to 1.0
    successes: int = 0
    failures: int = 0
    recent_performance: List[float] = field(default_factory=list)
    learning_history: List[Dict[str, Any]] = field(default_factory=list)

    def update(self, success: bool, performance_score: float):
        """Updates skill metrics based on an action result."""
        if success:
            self.successes += 1
            self.experience += 1.0 * (1.0 + self.mastery)
        else:
            self.failures += 1
            self.experience += 0.2  # Small gain for attempting

        # Update mastery (bounded 0-1)
        self.mastery = min(1.0, self.mastery + (self.experience / 1000.0))
        
        # Track recent performance (last 5)
        self.recent_performance.append(performance_score)
        if len(self.recent_performance) > 5:
            self.recent_performance.pop(0)
            
        # Log to history
        self.learning_history.append({
            "timestamp": time.time(),
            "success": success,
            "score": performance_score
        })

class SkillSystem:
    def __init__(self):
        self.skills: Dict[str, SkillEntry] = {
            "ATTACK": SkillEntry("ATTACK"),
            "BLOCK": SkillEntry("BLOCK"),
            "DODGE": SkillEntry("DODGE"),
            "COUNTER": SkillEntry("COUNTER"),
            "OBSERVATION": SkillEntry("OBSERVATION"),
            "MAGIC": SkillEntry("MAGIC"),
            "MOVEMENT": SkillEntry("MOVEMENT"),
            "TRAP_DETECTION": SkillEntry("TRAP_DETECTION"),
            "EQUIPMENT_USAGE": SkillEntry("EQUIPMENT_USAGE")
        }

    def get_skill(self, name: str) -> Optional[SkillEntry]:
        return self.skills.get(name)
