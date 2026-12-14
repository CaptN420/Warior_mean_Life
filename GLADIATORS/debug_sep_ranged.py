"""Debug separated_ally regression and ranged_threat."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from GLADIATORS.run_squad_sim import SquadSim, BRUTE_PROGRAM, BRUTE_SPEC, RANGED_SPEC, RANGED_PROGRAM
from collections import defaultdict


def debug_separated():
    sim = SquadSim()
    sim.load_squad()
    sim.warrior("VANGUARD").position = (18, 16)
    for i, pos in enumerate([(12, 12), (13, 13), (12, 11)]):
        sim.add_enemy(f"RAIDER_{i + 1}", 4400 + i, BRUTE_SPEC, BRUTE_PROGRAM, pos)
    print("=== SEPARATED ALLY ===")
    print("Squad default positions:")
    for w in sim.warriors:
        print(f"  {w.identity.name:<12} {w.position}")
    print("Raiders:")
    for e in sim.enemies:
        print(f"  {e.identity.name:<12} {e.position}")
    for step in range(1, 101):
        sim.run_step()
        if step % 25 == 0:
            eh = {e.identity.name: (round(e.health) if e.is_alive else 'DEAD') for e in sim.enemies}
            sp = {w.identity.name: w.position for w in sim.warriors if w.is_alive}
            print(f"Step {step}: enemies={eh}")
            print(f"          squad_pos={sp}")
        if not any(e.is_alive for e in sim.enemies):
            print(f"All enemies dead at step {step}")
            break
    m = sim.collect_metrics()
    print(f"Survive={m['squad_survival']['alive']}/{m['squad_survival']['total']} kills={m['enemy_elimination']['eliminated']}/{m['enemy_elimination']['total']}")
    ac = defaultdict(int)
    for entry in sim.action_log:
        ac[(entry["name"], entry["action"])] += 1
    print("Actions:")
    for (n, a), c in sorted(ac.items()):
        if c > 3:
            print(f"  {n:<12} {a:<15} {c}")
    es = defaultdict(lambda: {"c": 0, "d": 0.0})
    for ev in sim.combat.events:
        es[ev.action]["c"] += 1
        es[ev.action]["d"] += ev.damage
    print("Combat:")
    for a, s in sorted(es.items()):
        print(f"  {a:<8} count={s['c']:>3} dmg={s['d']:>6.1f}")


def debug_ranged():
    sim = SquadSim()
    sim.load_squad()
    sim.add_enemy("ARCHON", 4300, RANGED_SPEC, RANGED_PROGRAM, (14, 12))
    sim.add_enemy("RAIDER_ESCORT", 4301, BRUTE_SPEC, BRUTE_PROGRAM, (15, 14))
    print("\n=== RANGED THREAT ===")
    print("Squad default positions:")
    for w in sim.warriors:
        print(f"  {w.identity.name:<12} {w.position}")
    archon = sim.enemies[0]
    for step in range(1, 91):
        sim.run_step()
        if step % 20 == 0:
            print(f"Step {step}: ARCHON pos={archon.position} hp={round(archon.health)} mana={round(archon.mana)} alive={archon.is_alive}")
            sp = {w.identity.name: (w.position, round(w.health)) for w in sim.warriors if w.is_alive}
            print(f"          squad={sp}")
        if not any(e.is_alive for e in sim.enemies):
            print(f"All enemies dead at step {step}")
            break
    m = sim.collect_metrics()
    print(f"Survive={m['squad_survival']['alive']}/{m['squad_survival']['total']} kills={m['enemy_elimination']['eliminated']}/{m['enemy_elimination']['total']}")
    ac = defaultdict(int)
    for entry in sim.action_log:
        ac[(entry["name"], entry["action"])] += 1
    print("Actions:")
    for (n, a), c in sorted(ac.items()):
        if c > 3:
            print(f"  {n:<12} {a:<15} {c}")
    # Hunter mana over time
    hunter = sim.warrior("HUNTER")
    print(f"Hunter final mana={round(hunter.mana)} pos={hunter.position}")


if __name__ == "__main__":
    debug_separated()
    debug_ranged()