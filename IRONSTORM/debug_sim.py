"""Debug IRONSTORM: action distributions, enemy states, damage breakdown."""
from __future__ import annotations
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_squad_sim import SquadSim, BRUTE_PROGRAM, BRUTE_SPEC, TANK_SPEC


def setup_weakened(sim):
    weak = sim.add_enemy("WEAKENED", 4200, BRUTE_SPEC, BRUTE_PROGRAM, (11, 12))
    weak.health = round(0.15 * weak.max_health, 1)
    sim.add_enemy("RAIDER_A", 4201, BRUTE_SPEC, BRUTE_PROGRAM, (15, 11))
    sim.add_enemy("RAIDER_B", 4202, BRUTE_SPEC, BRUTE_PROGRAM, (15, 13))


def setup_assault(sim):
    for i, pos in enumerate([(14, 10), (15, 12), (14, 14), (16, 11), (16, 13), (13, 12), (17, 12)]):
        spec = TANK_SPEC if i == 0 else BRUTE_SPEC
        sim.add_enemy(f"RAIDER_{i + 1}", 4000 + i, spec, BRUTE_PROGRAM, pos)


def analyze(label, setup, max_steps):
    sim = SquadSim()
    sim.load_squad()
    setup(sim)
    sim.run(max_steps)
    print(f"\n=== {label} (steps={sim.step}) ===")
    per_warrior = {}
    for entry in sim.action_log:
        per_warrior.setdefault(entry["name"], Counter())[entry["action"]] += 1
    for name, counts in per_warrior.items():
        print(f"  {name:<12} {dict(counts)}")
    print("  Enemies:")
    for e in sim.enemies:
        print(f"    {e.identity.name:<12} alive={str(e.is_alive):<5} hp={e.health:.1f}/{e.max_health:.1f} pos={e.position}")
    dmg_by_action = Counter()
    for ev in sim.combat.events:
        dmg_by_action[ev.action] += ev.damage
    print(f"  Damage by action: { {k: round(v, 1) for k, v in dmg_by_action.items()} }")
    print(f"  Total events: {len(sim.combat.events)}, total damage: {sum(ev.damage for ev in sim.combat.events):.1f}")
    # how many attacks actually landed (damage > 0)
    landed = sum(1 for ev in sim.combat.events if ev.damage > 0)
    print(f"  Landed blows: {landed}")


if __name__ == "__main__":
    analyze("weakened_finish", setup_weakened, 80)
    analyze("assault_5_vs_7", setup_assault, 150)