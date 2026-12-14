"""Training orchestration built on the shared Simulation/ΔCaptN engine."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List
import random
from simulate import Simulation
from TRAINING.factory import WarriorGenerationFactory
from CORE.persistence.persistence import WarriorPersistence

@dataclass
class TrainingConfig:
    num_warriors: int = 20
    num_cycles: int = 100
    mutation_rate: float = 0.05
    auto_save_interval: int = 10
    seed: int = 42
    save_path: str = "data/training"

@dataclass
class TrainingStats:
    total_battles: int = 0
    survival_rate: float = 0.0
    generation_history: List[int] = field(default_factory=list)
    cycle_history: List[dict] = field(default_factory=list)

class TrainingManager:
    def __init__(self, config: TrainingConfig):
        if config.num_warriors < 2: raise ValueError("Training requires at least two Warriors")
        self.config = config
        self.simulation = Simulation(width=30, height=30, seed=config.seed)
        self.factory = WarriorGenerationFactory(config.seed)
        self.persistence = WarriorPersistence(config.save_path)
        self.stats = TrainingStats()
        self.current_cycle = 0
        self.is_paused = False
        self.is_stopped = False

    @property
    def warriors(self): return self.simulation.warriors + self.simulation.enemies

    def initialize_warriors(self):
        population = self.factory.generate(self.config.num_warriors, mode="mixed", name_prefix="TRAIN")
        split = max(1, len(population) // 2)
        for warrior in population[:split]: self.simulation.add_warrior(warrior)
        for warrior in population[split:]: self.simulation.add_enemy(warrior)
        if not self.simulation.enemies:
            self.simulation.add_enemy(self.factory.generate(1, name_prefix="OPPONENT")[0])
        return self.warriors

    def run_simulation(self):
        if not self.warriors: self.initialize_warriors()
        for cycle in range(self.config.num_cycles):
            if self.is_stopped: break
            while self.is_paused and not self.is_stopped:
                import time; time.sleep(0.05)
            self.current_cycle = cycle
            before = {w.id: w.health for w in self.warriors}
            self.simulation.run_step()
            alive = sum(w.is_alive for w in self.warriors)
            damage = sum(max(0.0, before[w.id] - w.health) for w in self.warriors)
            self.stats.total_battles += 1 if damage > 0 else 0
            self.stats.cycle_history.append({"cycle": cycle, "alive": alive, "damage": damage})
            if self.config.auto_save_interval > 0 and (cycle + 1) % self.config.auto_save_interval == 0:
                self.save_state()
            if not any(w.is_alive for w in self.simulation.warriors) or not any(w.is_alive for w in self.simulation.enemies):
                self.simulation.evolve(self.config.mutation_rate)
                self.stats.generation_history.append(self.simulation.generation)
        self.stats.survival_rate = sum(w.is_alive for w in self.warriors) / max(1, len(self.warriors))
        self.save_state()
        return self.report()

    def save_state(self):
        for warrior in self.warriors:
            self.persistence.save_warrior(warrior.to_dict(), warrior.id)

    def report(self):
        return {"cycles": self.current_cycle + 1, "generation": self.simulation.generation,
                "total_battles": self.stats.total_battles, "survival_rate": self.stats.survival_rate,
                "warriors_alive": sum(w.is_alive for w in self.warriors),
                "warriors_total": len(self.warriors), "history": self.stats.cycle_history[-50:]}

    def pause(self): self.is_paused = True
    def resume(self): self.is_paused = False
    def stop(self): self.is_stopped = True

if __name__ == "__main__":
    print(TrainingManager(TrainingConfig(num_warriors=20, num_cycles=100)).run_simulation())
