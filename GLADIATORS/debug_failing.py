"""Diagnostic for wounded_warden and ranged_threat scenarios."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from GLADIATORS.run_squad_sim import SquadSim, BRUTE_PROGRAM, BRUTE_SPEC, TANK_SPEC, RANGED_SPEC, RANGED_PROGRAM


def debug_wounded_warden():
    sim = SquadSim(seed=999)
    sim.load_squad()
    for i, pos in enumerate([(14, 10), (15, 12), (14, 14), (16, 11), (16, 13), (13, 12), (17, 12)]):
        spec = TANK_SPEC if i == 0 else BRUTE_SPEC
        sim.add_enemy(f"RAIDER_{i + 1}", 4000 + i, spec, BRUTE_PROGRAM, pos)
    warden = sim.warrior("WARDEN")
    warden.health = round(0.25 * warden.max_health, 1)
    
    print("=== WOUNDED WARDEN DIAGNOSTIC ===")
    print(f"Warden starts at {warden.health}/{warden.max_health} HP")
    
    for step in range(1, 151):
        sim.run_step()
        if step % 30 == 0:
            squad_hp = {w.identity.name: round(100.0 * w.health / w.max_health) for w in sim.warriors if w.is_alive}
            enemy_hp = {e.identity.name: round(100.0 * e.health / e.max_health) for e in sim.enemies if e.is_alive}
            print(f"Step {step}: squad={squad_hp} enemies={enemy_hp}")
        
        if not any(w.is_alive for w in sim.warriors) or not any(e.is_alive for e in sim.enemies):
            print(f"Battle ended at step {step}")
            break
    
    metrics = sim.collect_metrics()
    print(f"\nFinal: squad_alive={metrics['squad_survival']['alive']}/{metrics['squad_survival']['total']}")
    print(f"Enemies eliminated={metrics['enemy_elimination']['eliminated']}/{metrics['enemy_elimination']['total']}")
    
    print("\n=== ACTION DISTRIBUTION ===")
    action_counts = {}
    for entry in sim.action_log:
        key = (entry["name"], entry["action"])
        action_counts[key] = action_counts.get(key, 0) + 1
    for (name, action), count in sorted(action_counts.items()):
        if count > 5:
            print(f"  {name:<12} {action:<15} {count}")
    
    print("\n=== COMBAT EVENTS SUMMARY ===")
    from collections import defaultdict
    event_stats = defaultdict(lambda: {"count": 0, "damage": 0.0})
    for event in sim.combat.events:
        event_stats[event.action]["count"] += 1
        event_stats[event.action]["damage"] += event.damage
    for action, stats in sorted(event_stats.items()):
        print(f"  {action:<10} count={stats['count']:>3}  damage={stats['damage']:>6.1f}")
    
    print("\n=== FINAL STATE ===")
    for w in sim.warriors:
        status = "ALIVE" if w.is_alive else "DEAD"
        print(f"  {w.identity.name:<12} {status} hp={w.health:>5.1f}/{w.max_health:>5.1f} stamina={w.stamina:>5.1f}")
    for e in sim.enemies:
        status = "ALIVE" if e.is_alive else "DEAD"
        print(f"  {e.identity.name:<12} {status} hp={e.health:>5.1f}/{e.max_health:>5.1f}")


def debug_ranged_threat():
    sim = SquadSim(seed=888)
    sim.load_squad()
    sim.add_enemy("ARCHON", 4300, RANGED_SPEC, RANGED_PROGRAM, (14, 12))
    sim.add_enemy("RAIDER_ESCORT", 4301, BRUTE_SPEC, BRUTE_PROGRAM, (15, 14))
    
    print("\n=== RANGED THREAT DIAGNOSTIC ===")
    archon = sim.enemies[0]
    print(f"ARCHON starts at {archon.position}, mana={archon.mana}")
    
    for step in range(1, 91):
        sim.run_step()
        if step % 20 == 0:
            archon_hp = round(100.0 * archon.health / archon.max_health) if archon.is_alive else 0
            archon_mana = round(archon.mana)
            squad_hp = {w.identity.name: round(100.0 * w.health / w.max_health) for w in sim.warriors if w.is_alive}
            print(f"Step {step}: ARCHON hp={archon_hp}% mana={archon_mana} pos={archon.position} | squad={squad_hp}")
        
        if not any(w.is_alive for w in sim.warriors) or not any(e.is_alive for e in sim.enemies):
            print(f"Battle ended at step {step}")
            break
    
    metrics = sim.collect_metrics()
    print(f"\nFinal: squad_alive={metrics['squad_survival']['alive']}/{metrics['squad_survival']['total']}")
    print(f"Enemies eliminated={metrics['enemy_elimination']['eliminated']}/{metrics['enemy_elimination']['total']}")
    
    print("\n=== ACTION DISTRIBUTION ===")
    action_counts = {}
    for entry in sim.action_log:
        key = (entry["name"], entry["action"])
        action_counts[key] = action_counts.get(key, 0) + 1
    for (name, action), count in sorted(action_counts.items()):
        if count > 3:
            print(f"  {name:<12} {action:<15} {count}")
    
    print("\n=== COMBAT EVENTS SUMMARY ===")
    from collections import defaultdict
    event_stats = defaultdict(lambda: {"count": 0, "damage": 0.0})
    for event in sim.combat.events:
        event_stats[event.action]["count"] += 1
        event_stats[event.action]["damage"] += event.damage
    for action, stats in sorted(event_stats.items()):
        print(f"  {action:<10} count={stats['count']:>3}  damage={stats['damage']:>6.1f}")
    
    print("\n=== FINAL STATE ===")
    for w in sim.warriors:
        status = "ALIVE" if w.is_alive else "DEAD"
        print(f"  {w.identity.name:<12} {status} hp={w.health:>5.1f}/{w.max_health:>5.1f} stamina={w.stamina:>5.1f} mana={w.mana:>5.1f}")
    for e in sim.enemies:
        status = "ALIVE" if e.is_alive else "DEAD"
        print(f"  {e.identity.name:<12} {status} hp={e.health:>5.1f}/{e.max_health:>5.1f} mana={e.mana:>5.1f}")
    
    print("\n=== ARCHON TARGETING ===")
    archon_interpreter = sim.interpreters[archon.id]
    print(f"ARCHON combat_view attached: {archon_interpreter.combat_view is not None}")
    if archon_interpreter.combat_view:
        nearest = archon_interpreter.combat_view.nearest_opponent()
        if nearest:
            dist = abs(nearest.position[0] - archon.position[0]) + abs(nearest.position[1] - archon.position[1])
            print(f"ARCHON nearest opponent: {nearest.identity.name} at distance {dist}")


if __name__ == "__main__":
    debug_wounded_warden()
    debug_ranged_threat()