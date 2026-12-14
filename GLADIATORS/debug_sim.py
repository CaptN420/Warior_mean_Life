"""Debug instrumentation for the GLADIATORS scenarios. Dumps action distributions,
combat event damage breakdowns and resource timelines. Throwaway diagnostic."""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_squad_sim import SquadSim, BRUTE_PROGRAM, BRUTE_SPEC, TANK_SPEC, RANGED_SPEC, RANGED_PROGRAM


def debug_assault() -> None:
    sim = SquadSim()
    sim.load_squad()
    for i, pos in enumerate([(14, 10), (15, 12), (14, 14), (16, 11), (16, 13), (13, 12), (17, 12)]):
        spec = TANK_SPEC if i == 0 else BRUTE_SPEC
        sim.add_enemy(f"RAIDER_{i + 1}", 4000 + i, spec, BRUTE_PROGRAM, pos)

    timeline = []
    for step in range(1, 151):
        sim.run_step()
        if step % 15 == 0 or step <= 5:
            timeline.append({
                "step": step,
                "squad": {w.identity.name: (round(w.health), round(w.stamina), round(w.mana), w.position)
                          for w in sim.warriors},
                "enemies_alive": sum(1 for e in sim.enemies if e.is_alive),
                "enemy_hp": {e.identity.name: round(e.health) for e in sim.enemies if e.is_alive},
            })
        if not any(w.is_alive for w in sim.warriors) or not any(e.is_alive for e in sim.enemies):
            break

    print("=== ASSAULT TIMELINE ===")
    for row in timeline:
        print(row)

    actions = Counter((a["name"], a["action"]) for a in sim.action_log)
    print("\n=== ACTION COUNTS (warrior, action) ===")
    for (name, action), count in sorted(actions.items()):
        print(f"  {name:<12} {action:<14} {count}")

    events = Counter()
    damage = Counter()
    misses = Counter()
    for ev in sim.combat.events:
        events[ev.action] += 1
        damage[ev.action] += ev.damage
        if ev.damage == 0:
            misses[ev.message] += 1
    print("\n=== COMBAT EVENTS ===")
    for action in sorted(events):
        print(f"  {action:<8} count={events[action]:<4} damage={round(damage[action], 1)}")
    print("\n=== ZERO-DAMAGE EVENTS ===")
    for msg, count in misses.most_common(10):
        print(f"  {count:<4} {msg}")

    print("\n=== FINAL STATE ===")
    for w in sim.warriors:
        print(f"  {w.identity.name:<12} alive={w.is_alive} hp={round(w.health)} "
              f"stamina={round(w.stamina,1)} mana={round(w.mana,1)} kills={w.statistics.get('kills', 0)}")
    for e in sim.enemies:
        print(f"  {e.identity.name:<12} alive={e.is_alive} hp={round(e.health)} "
              f"stamina={round(e.stamina,1)} kills={e.statistics.get('kills', 0)}")


def debug_ranged() -> None:
    sim = SquadSim()
    sim.load_squad()
    sim.add_enemy("ARCHON", 4300, RANGED_SPEC, RANGED_PROGRAM, (14, 12))
    sim.add_enemy("RAIDER_ESCORT", 4301, BRUTE_SPEC, BRUTE_PROGRAM, (15, 14))

    for step in range(1, 91):
        sim.run_step()
        if step % 15 == 0:
            print(f"step {step}: archon hp={round(next(e.health for e in sim.enemies if e.identity.name=='ARCHON'))} "
                  f"pos={next(e.position for e in sim.enemies if e.identity.name=='ARCHON')} "
                  f"mana={round(next(e.mana for e in sim.enemies if e.identity.name=='ARCHON'))} | "
                  f"squad hp=" + ",".join(f"{w.identity.name[:4]}:{round(w.health)}" for w in sim.warriors) +
                  f" stamina=" + ",".join(str(round(w.stamina)) for w in sim.warriors))
        if not any(w.is_alive for w in sim.warriors) or not any(e.is_alive for e in sim.enemies):
            break

    actions = Counter((a["name"], a["action"]) for a in sim.action_log)
    print("\n=== ACTION COUNTS ===")
    for (name, action), count in sorted(actions.items()):
        print(f"  {name:<12} {action:<14} {count}")

    events = Counter()
    damage = Counter()
    for ev in sim.combat.events:
        events[ev.action] += 1
        damage[ev.action] += ev.damage
    print("\n=== COMBAT EVENTS ===")
    for action in sorted(events):
        print(f"  {action:<8} count={events[action]:<4} damage={round(damage[action], 1)}")
    print("\n=== FINAL ===")
    for e in sim.enemies:
        print(f"  {e.identity.name:<12} alive={e.is_alive} hp={round(e.health)} mana={round(e.mana,1)} pos={e.position}")
    for w in sim.warriors:
        print(f"  {w.identity.name:<12} alive={w.is_alive} hp={round(w.health)} stamina={round(w.stamina,1)} mana={round(w.mana,1)} pos={w.position}")


if __name__ == "__main__":
    debug_assault()
    print("\n" + "=" * 70 + "\n")
    debug_ranged()