"""Simple round-based scheduler for Warriors sharing one simulation engine."""
from typing import Any, Dict, List

class TurnScheduler:
    def __init__(self, warriors: List[Any], actions_per_cycle: int = 1):
        self.warriors = warriors
        self.actions_per_cycle = max(1, int(actions_per_cycle))
        self.current_turn = 0

    def run_cycle(self, simulation: Any, interpreter_map: Dict[str, Any] | None = None):
        results = []
        for _ in range(self.actions_per_cycle):
            results.append(simulation.run_step())
            self.current_turn += 1
        return results
