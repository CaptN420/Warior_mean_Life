"""Squad simulation harness for the IRONSTORM juggernaut squad.

Wires the REAL ΔCaptN interpreter with the REAL Squad + CombatView coordination
systems (CORE.squad) and the real arena combat engine (WORLD.arena.combat_engine),
then runs the mandatory mission scenarios:

  1. assault_5_vs_7     - 5 warriors against a larger enemy group
  2. wounded_artillery  - a wounded THUNDERMAUL (support/artillery)
  3. surrounded_anchor  - a surrounded BULWARK (tank/commander)
  4. weakened_finish    - a weakened enemy that can be finished
  5. ranged_threat      - a ranged enemy attacking from a distance
  6. separated_flanker  - one ally (GALECRUISER) temporarily separated
  7. exhausted_storm    - low stamina / depleted resources

Measured per scenario: individual survival, squad survival, enemy elimination,
focus-fire coordination, resource management, invalid decisions and runtime errors.
Results are printed and written to IRONSTORM/simulation_report.json. No results
are faked.

Run from the project root:  .venv/bin/python IRONSTORM/run_squad_sim.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from CORE.warrior import Warrior
from CORE.squad import CombatView
from CORE.transfer.raid_warrior import build_squad_from_config
from CORE.genome.raid_traits import build_raid_genome
from CORE.identity.warrior_identity import create_warrior_id
from CORE.memory.memory import WarriorMemory
from INTERPRETER.dcaptn import ΔCaptNInterpreter
from WORLD.arena.arena import Arena
from WORLD.arena.combat_engine import CombatEngine

SQUAD_DIR = Path(__file__).resolve().parent

# Default wedge formation around (8,12); BULWARK is the tip/anchor.
SQUAD_POSITIONS = {
    "BULWARK": (9, 12),
    "SKYFANG": (8, 11),
    "IRONSHOWER": (8, 13),
    "THUNDERMAUL": (7, 12),
    "GALECRUISER": (7, 10),
}

BRUTE_PROGRAM = """\
START:
PERCEPTION:
    RUN OBSERVE
STRATEGY:
    IF HEALTH_CRITICAL THEN
        RUN RETREAT
    ELSE
        IF enemy_distance <= 1 THEN
            RUN ATTACK
        ELSE
            RUN APPROACH
        END
    END
"""

RANGED_PROGRAM = """\
START:
PERCEPTION:
    RUN OBSERVE
STRATEGY:
    IF HEALTH_CRITICAL THEN
        RUN RETREAT
    ELSE
        IF enemy_distance <= 1 THEN
            RUN RETREAT
        ELSE
            IF enemy_distance <= 3 AND mana >= 10 THEN
                RUN MAGIC
            ELSE
                IF enemy_distance > 3 THEN
                    RUN APPROACH
                ELSE
                    RUN RETREAT
                END
            END
        END
    END
"""

BRUTE_SPEC = {
    "agility": 55, "speed": 60, "robustness": 62, "strength": 70, "defense": 50,
    "analysis": 45, "perception": 50, "leadership": 40, "cooperation": 55,
    "opportunism": 60, "loot_greed": 50, "affinity": 40,
}
TANK_SPEC = {
    "agility": 45, "speed": 50, "robustness": 78, "strength": 76, "defense": 68,
    "analysis": 50, "perception": 55, "leadership": 50, "cooperation": 60,
    "opportunism": 55, "loot_greed": 50, "affinity": 40,
}
RANGED_SPEC = {
    "agility": 72, "speed": 76, "robustness": 50, "strength": 52, "defense": 42,
    "analysis": 72, "perception": 78, "leadership": 40, "cooperation": 50,
    "opportunism": 65, "loot_greed": 50, "affinity": 82,
}


class SquadSim:
    """Arena simulation with squad/combat-view wiring for the ΔCaptN interpreters."""

    def __init__(self, seed: int = 777, width: int = 24, height: int = 24):
        self.rng = random.Random(seed)
        self.arena = Arena(width, height)
        self.combat = CombatEngine(self.arena, seed=seed)
        self.warriors: list[Warrior] = []
        self.enemies: list[Warrior] = []
        self.squad = None
        self.interpreters: dict[str, ΔCaptNInterpreter] = {}
        self.step = 0
        self.runtime_errors: list[dict] = []
        self.fallbacks: list[dict] = []
        self.action_log: list[dict] = []

    # -- setup ---------------------------------------------------------------
    def load_squad(self) -> None:
        warriors, squad = build_squad_from_config(str(SQUAD_DIR), str(SQUAD_DIR / "IRONSTORM.squad.json"))
        self.warriors = warriors
        self.squad = squad
        for warrior in warriors:
            warrior.position = SQUAD_POSITIONS.get(warrior.identity.name, warrior.position)
            self.interpreters[warrior.id] = ΔCaptNInterpreter(warrior, squad=squad)

    def warrior(self, name: str) -> Warrior:
        return next(w for w in self.warriors if w.identity.name == name)

    def add_enemy(self, name: str, seed: int, spec: dict, program: str, position: tuple[int, int]) -> Warrior:
        genome = build_raid_genome(spec, seed=seed)
        enemy = Warrior(create_warrior_id(name, seed), genome, WarriorMemory(),
                        position=position, behavior_program=program,
                        provenance={"origin": "sim_enemy"})
        self.enemies.append(enemy)
        self.interpreters[enemy.id] = ΔCaptNInterpreter(enemy)
        return enemy

    # -- one simulation step ---------------------------------------------------
    def run_step(self) -> None:
        self.step += 1
        for team, opponents in ((self.warriors, self.enemies), (self.enemies, self.warriors)):
            for warrior in list(team):
                if not warrior.is_alive:
                    continue
                observations = warrior.get_observations(opponents=opponents, allies=team)
                interp = self.interpreters[warrior.id]
                interp.combat_view = CombatView(warrior, opponents=opponents, allies=team)
                interp.context.variables["ACTION"] = "observe"
                interp.context.variables["TARGET_ID"] = None
                execution = interp.execute(warrior.behavior_program, observations=observations)
                action = str(interp.context.variables.get("ACTION", "")).lower()
                if not execution.success or not action:
                    self.runtime_errors.append({"step": self.step, "warrior": warrior.identity.name,
                                               "error": str(execution.error)})
                    action = warrior.think(observations)
                    self.fallbacks.append({"step": self.step, "warrior": warrior.identity.name,
                                           "fallback_action": action})
                target = self._resolve_target(warrior, opponents)
                self._execute_action(warrior, action, target)
                self.action_log.append({"step": self.step, "name": warrior.identity.name, "action": action})
        for group in (self.warriors, self.enemies):
            for warrior in group:
                warrior.status_effects = [s for s in warrior.status_effects if s not in {"blocking", "dodging"}]

    def _resolve_target(self, warrior: Warrior, opponents: list):
        """Execute the warrior's own target choice when the program selected one
        (TARGET_ID set by FINISH_OPPONENT / SELECT_TARGET / EXECUTE_COMBO /
        FLANK_OPPONENT); otherwise fall back to the nearest enemy. This is what
        makes focus fire and finish opportunities real instead of decorative."""
        interp = self.interpreters.get(warrior.id)
        if interp is not None:
            target_id = interp.context.variables.get("TARGET_ID")
            if target_id:
                for opp in opponents:
                    if opp.id == target_id and opp.is_alive:
                        return opp
        return self.combat.find_nearest_enemy(warrior, opponents)

    def _execute_action(self, warrior: Warrior, action: str, target) -> None:
        action = (action or "observe").lower()
        if action == "counter":
            action = "attack"
        if action in {"attack", "execute_attack"}:
            if target and self.arena.get_distance(*warrior.position, *target.position) <= 1:
                self.combat.execute_action(warrior, "ATTACK", target, self.step)
            else:
                self._approach(warrior, target)
        elif action in {"block", "defend", "execute_defense"}:
            self.combat.execute_action(warrior, "BLOCK", target, self.step)
        elif action == "dodge":
            self.combat.execute_action(warrior, "DODGE", target, self.step)
        elif action == "magic":
            self.combat.execute_action(warrior, "MAGIC", target, self.step)
        elif action in {"retreat", "survive", "seek_safety", "seek_safe_position", "emergency_survival"}:
            self._move_away(warrior, target)
        elif action == "approach":
            self._approach(warrior, target)
        elif action in {"move_up", "move_down", "move_left", "move_right"}:
            self._move(warrior, action)
        elif action == "explore":
            self._move(warrior, self.rng.choice(["move_up", "move_down", "move_left", "move_right"]))
        elif action in {"rest", "recover"}:
            self.combat.execute_action(warrior, "REST", target, self.step)
        warrior.statistics["battles"] = warrior.statistics.get("battles", 0) + (1 if target else 0)

    def _occupied(self, exclude: Warrior) -> set:
        return {w.position for w in self.warriors + self.enemies if w.is_alive and w is not exclude}

    def _move(self, warrior: Warrior, direction: str) -> None:
        x, y = warrior.position
        delta = {"move_up": (0, -1), "move_down": (0, 1), "move_left": (-1, 0), "move_right": (1, 0)}.get(direction, (0, 0))
        nx, ny = x + delta[0], y + delta[1]
        if self.arena.is_walkable(nx, ny) and not any(w.is_alive and w.position == (nx, ny) for w in self.warriors + self.enemies):
            warrior.position = (nx, ny)

    def _approach(self, warrior: Warrior, target) -> None:
        if not target or not target.is_alive:
            return
        x, y = warrior.position
        occupied = self._occupied(warrior)
        candidates = [(x + dx, y + dy) for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0)]]
        candidates = [p for p in candidates if self.arena.is_walkable(*p) and p not in occupied]
        if candidates:
            warrior.position = min(candidates, key=lambda p: self.arena.get_distance(*p, *target.position))

    def _move_away(self, warrior: Warrior, target) -> None:
        if not target or not target.is_alive:
            return
        x, y = warrior.position
        occupied = self._occupied(warrior)
        candidates = [(x + dx, y + dy) for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0)]]
        candidates = [p for p in candidates if self.arena.is_walkable(*p) and p not in occupied]
        if candidates:
            warrior.position = max(candidates, key=lambda p: self.arena.get_distance(*p, *target.position))

    def run(self, max_steps: int) -> dict:
        for _ in range(max_steps):
            self.run_step()
            if not any(w.is_alive for w in self.warriors) or not any(e.is_alive for e in self.enemies):
                break
        return self.collect_metrics()

    # -- metrics -----------------------------------------------------------------
    def collect_metrics(self) -> dict:
        squad_alive = [w for w in self.warriors if w.is_alive]
        enemies_dead = [e for e in self.enemies if not e.is_alive]

        # Focus fire: the most-attacked shared target.
        shared = dict(self.squad.shared_targets) if self.squad else {}
        attack_counts: dict[str, int] = {}
        attackers_by_target: dict[str, set] = {}
        for event in self.combat.events:
            if event.target_id:
                attack_counts[event.target_id] = attack_counts.get(event.target_id, 0) + 1
                attackers_by_target.setdefault(event.target_id, set()).add(event.warrior_id)
        top_target = max(attack_counts, key=attack_counts.get, default=None)
        focus_fire = {
            "top_target_id": top_target,
            "top_target_name": next((e.identity.name for e in self.enemies if e.id == top_target), None),
            "blows_on_top_target": attack_counts.get(top_target, 0),
            "distinct_attackers_on_top_target": len(attackers_by_target.get(top_target, set())),
            "shared_target_count": len(shared),
        }

        exhausted_events = sum(1 for e in self.combat.events if "exhausted" in e.message.lower())
        magic_events = sum(1 for e in self.combat.events if e.action == "MAGIC")
        support_requests = len(self.squad.support_requests) if self.squad else 0
        regroup_events = sum(1 for entry in self.action_log if entry["action"] == "hold")

        return {
            "steps_run": self.step,
            "squad_survival": {"alive": len(squad_alive), "total": len(self.warriors),
                               "members": {w.identity.name: {"alive": w.is_alive,
                                                              "health_percent": round(100.0 * w.health / max(1.0, w.max_health), 1),
                                                              "stamina": round(w.stamina, 1),
                                                              "mana": round(w.mana, 1)} for w in self.warriors}},
            "enemy_elimination": {"eliminated": len(enemies_dead), "total": len(self.enemies),
                                  "names": [e.identity.name for e in enemies_dead]},
            "focus_fire": focus_fire,
            "resources": {"exhausted_engine_events": exhausted_events, "magic_casts": magic_events,
                          "support_requests": support_requests, "hold_actions": regroup_events},
            "invalid_decisions": {"runtime_errors": len(self.runtime_errors), "neural_fallbacks": len(self.fallbacks)},
            "runtime_error_details": self.runtime_errors[:10],
            "fallback_details": self.fallbacks[:10],
        }


def scenario(name: str, notes: str, setup, max_steps: int) -> dict:
    sim = SquadSim()
    sim.load_squad()
    setup(sim)
    metrics = sim.run(max_steps)
    metrics["scenario"] = name
    metrics["notes"] = notes
    return metrics


def main() -> int:
    results = []

    # 1. Five warriors against a larger enemy group (7 hostiles).
    def setup_assault(sim: SquadSim) -> None:
        for i, pos in enumerate([(14, 10), (15, 12), (14, 14), (16, 11), (16, 13), (13, 12), (17, 12)]):
            spec = TANK_SPEC if i == 0 else BRUTE_SPEC
            sim.add_enemy(f"RAIDER_{i + 1}", 4000 + i, spec, BRUTE_PROGRAM, pos)

    results.append(scenario("assault_5_vs_7", "5 gladiators vs 7 raiders, all at full health", setup_assault, 150))

    # 2. A wounded support/artillery warrior (THUNDERMAUL).
    def setup_wounded_artillery(sim: SquadSim) -> None:
        for i, pos in enumerate([(14, 10), (15, 12), (14, 14), (16, 11), (16, 13), (13, 12), (17, 12)]):
            spec = TANK_SPEC if i == 0 else BRUTE_SPEC
            sim.add_enemy(f"RAIDER_{i + 1}", 4000 + i, spec, BRUTE_PROGRAM, pos)
        artillery = sim.warrior("THUNDERMAUL")
        artillery.health = round(0.25 * artillery.max_health, 1)

    results.append(scenario("wounded_artillery", "THUNDERMAUL starts at 25% health; squad must protect and rescue", setup_wounded_artillery, 150))

    # 3. A surrounded tank/commander (BULWARK).
    def setup_surrounded_anchor(sim: SquadSim) -> None:
        bulwark = sim.warrior("BULWARK")
        bulwark.position = (12, 12)
        for i, pos in enumerate([(11, 12), (13, 12), (12, 11), (12, 13)]):
            sim.add_enemy(f"AMBUSHER_{i + 1}", 4100 + i, BRUTE_SPEC, BRUTE_PROGRAM, pos)

    results.append(scenario("surrounded_anchor", "BULWARK starts adjacent to 4 ambushers; squad must relieve him", setup_surrounded_anchor, 120))

    # 4. A weakened enemy that can be finished.
    def setup_weakened_finish(sim: SquadSim) -> None:
        weak = sim.add_enemy("WEAKENED", 4200, BRUTE_SPEC, BRUTE_PROGRAM, (11, 12))
        weak.health = round(0.15 * weak.max_health, 1)
        sim.add_enemy("RAIDER_A", 4201, BRUTE_SPEC, BRUTE_PROGRAM, (15, 11))
        sim.add_enemy("RAIDER_B", 4202, BRUTE_SPEC, BRUTE_PROGRAM, (15, 13))

    results.append(scenario("weakened_finish", "One raider at 15% health must be finished by the squad", setup_weakened_finish, 80))

    # 5. A ranged enemy attacking from a distance.
    def setup_ranged_threat(sim: SquadSim) -> None:
        sim.add_enemy("ARCHON", 4300, RANGED_SPEC, RANGED_PROGRAM, (14, 12))
        sim.add_enemy("RAIDER_ESCORT", 4301, BRUTE_SPEC, BRUTE_PROGRAM, (15, 14))

    results.append(scenario("ranged_threat", "Ranged arcane enemy kites at distance 2-3; THUNDERMAUL must control the range", setup_ranged_threat, 90))

    # 6. One ally temporarily separated from the squad.
    def setup_separated_flanker(sim: SquadSim) -> None:
        sim.warrior("GALECRUISER").position = (18, 16)
        for i, pos in enumerate([(12, 12), (13, 13), (12, 11)]):
            sim.add_enemy(f"RAIDER_{i + 1}", 4400 + i, BRUTE_SPEC, BRUTE_PROGRAM, pos)

    results.append(scenario("separated_flanker", "GALECRUISER starts 10 tiles from the squad while 3 raiders engage", setup_separated_flanker, 100))

    # 7. Low stamina / depleted resources.
    def setup_exhausted(sim: SquadSim) -> None:
        sim.warrior("BULWARK").stamina = 8.0
        sim.warrior("SKYFANG").stamina = 8.0
        sim.warrior("IRONSHOWER").stamina = 6.0
        for i, pos in enumerate([(14, 11), (14, 13), (15, 12), (16, 12)]):
            sim.add_enemy(f"RAIDER_{i + 1}", 4500 + i, BRUTE_SPEC, BRUTE_PROGRAM, pos)

    results.append(scenario("exhausted_storm", "BULWARK/SKYFANG/IRONSHOWER start exhausted (stamina 6-8) vs 4 raiders", setup_exhausted, 120))

    # -- report ------------------------------------------------------------------
    print("=" * 78)
    print("IRONSTORM SQUAD SIMULATION REPORT")
    print("=" * 78)
    for res in results:
        surv = res["squad_survival"]
        elim = res["enemy_elimination"]
        ff = res["focus_fire"]
        inv = res["invalid_decisions"]
        print(f"\n[{res['scenario']}] {res['notes']}")
        print(f"  steps={res['steps_run']}  squad_alive={surv['alive']}/{surv['total']}  "
              f"enemies_eliminated={elim['eliminated']}/{elim['total']}")
        for name, state in surv["members"].items():
            print(f"    {name:<12} alive={str(state['alive']):<5} hp={state['health_percent']:>5}%  "
                  f"stamina={state['stamina']:>6}  mana={state['mana']:>6}")
        print(f"  focus_fire: top_target={ff['top_target_name']} blows={ff['blows_on_top_target']} "
              f"distinct_attackers={ff['distinct_attackers_on_top_target']} shared_targets={ff['shared_target_count']}")
        print(f"  resources: exhausted_events={res['resources']['exhausted_engine_events']} "
              f"magic={res['resources']['magic_casts']} support_requests={res['resources']['support_requests']}")
        print(f"  invalid_decisions: runtime_errors={inv['runtime_errors']} neural_fallbacks={inv['neural_fallbacks']}")
        if res["runtime_error_details"]:
            print(f"  error samples: {res['runtime_error_details'][:3]}")

    report_path = SQUAD_DIR / "simulation_report.json"
    report_path.write_text(json.dumps({"generated_by": "IRONSTORM/run_squad_sim.py", "results": results}, indent=2),
                           encoding="utf-8")
    print(f"\nReport written to {report_path}")

    total_errors = sum(r["invalid_decisions"]["runtime_errors"] for r in results)
    total_fallbacks = sum(r["invalid_decisions"]["neural_fallbacks"] for r in results)
    print(f"TOTAL runtime errors: {total_errors}, neural fallbacks: {total_fallbacks}")
    return 0 if total_errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())