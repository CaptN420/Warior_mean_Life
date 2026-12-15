"""Round-Robin Arena — 1000 gladiators, teams of 5, last team standing.

Format
-------
1. Generate ``--gladiators`` (default 1000) warriors with the real
   ``TRAINING.factory.WarriorGenerationFactory`` (deterministic, seeded).
2. Form ``--team-size`` (default 5) man teams.
3. Each round, the surviving teams are paired with a rotating round-robin
   schedule (fresh shuffle every round). Every pairing fights a real 5v5
   battle through the real ``simulate.Simulation`` engine (ΔCaptN interpreter +
   CombatEngine). The losing team is eliminated; a bye advances automatically
   when the team count is odd.
4. **Every combat gets a fresh seed**, drawn one-by-one from a deterministic
   seed stream keyed off the tournament seed. No two combats share a seed, and
   the whole tournament stays reproducible: the consumed seeds are stored in
   the save file.
5. The last team standing is the champion.

Persistence & verification
--------------------------
Results are saved to ``data/arena_tournament.json`` (honors ``WARRIOR_DATA_DIR``)
with a SHA-256 checksum over the canonical payload.

    .venv/bin/python round_robin_arena.py run      # generate + fight + save
    .venv/bin/python round_robin_arena.py verify   # checksum + invariants + roster regen
    .venv/bin/python round_robin_arena.py replay   # re-run and compare every combat

Survivors carry their wounds and XP between rounds (gladiators persist); each
combat still runs in a fresh Simulation with its own fresh seed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from TRAINING.factory import WarriorGenerationFactory
from simulate import Simulation

DEFAULT_GLADIATORS = 1000
DEFAULT_TEAM_SIZE = 5
DEFAULT_SEED = 20261215
DEFAULT_STEP_CAP = 300
DEFAULT_ARENA = (20, 20)
NAME_PREFIX = "ARENA"

# Independent deterministic streams (XOR constants keep them decorrelated).
STREAM_MATCH_SEEDS = 0xA31E5EED
STREAM_TEAM_SHUFFLE = 0x7EA115

FORMAT_TAG = "round_robin_elimination_v1"


class ArenaError(RuntimeError):
    """Raised when the tournament cannot be built or verified."""


# --------------------------------------------------------------------------
# Roster + teams
# --------------------------------------------------------------------------
def build_roster(count: int, seed: int, name_prefix: str = NAME_PREFIX) -> list:
    """Generate ``count`` deterministic gladiators with the real factory."""
    if not 1 <= int(count) <= 5000:
        raise ArenaError("Gladiator count must be between 1 and 5000")
    factory = WarriorGenerationFactory(seed=seed)
    return factory.generate(count=int(count), mode="mixed", name_prefix=name_prefix)


def form_teams(warriors: list, team_size: int, seed: int) -> List[List]:
    """Shuffle (deterministically) and chunk warriors into equal teams."""
    if team_size < 2:
        raise ArenaError("Team size must be at least 2")
    if len(warriors) % team_size != 0:
        raise ArenaError(
            f"Gladiator count ({len(warriors)}) must be divisible by team size ({team_size})")
    rng = random.Random(seed ^ STREAM_TEAM_SHUFFLE)
    order = list(warriors)
    rng.shuffle(order)
    return [order[i:i + team_size] for i in range(0, len(order), team_size)]


def match_seed_stream(tournament_seed: int) -> random.Random:
    """Deterministic stream that yields a FRESH seed for every combat."""
    return random.Random(tournament_seed ^ STREAM_MATCH_SEEDS)


# --------------------------------------------------------------------------
# One 5v5 combat
# --------------------------------------------------------------------------
def run_match(team_a: List, team_b: List, seed: int, step_cap: int,
              arena: Tuple[int, int] = DEFAULT_ARENA) -> Dict:
    """Fight one 5v5 combat in a fresh Simulation with its own fresh seed.

    Winner rules:
    * a team is eliminated when all its members die -> other team wins;
    * at the step cap with both sides alive -> more survivors, then higher
      total HP, then higher total damage dealt, then a seeded coin flip.
    """
    sim = Simulation(width=arena[0], height=arena[1], seed=seed)
    for w in team_a:
        sim.add_warrior(w)
    for w in team_b:
        sim.add_enemy(w)

    steps = 0
    while steps < step_cap:
        a_alive = sum(1 for w in sim.warriors if w.is_alive)
        b_alive = sum(1 for w in sim.enemies if w.is_alive)
        if a_alive == 0 or b_alive == 0:
            break
        sim.run_step()
        steps += 1

    a_alive = sum(1 for w in sim.warriors if w.is_alive)
    b_alive = sum(1 for w in sim.enemies if w.is_alive)

    if a_alive > 0 and b_alive == 0:
        winner_side, reason, tiebreak = "A", "elimination", None
    elif b_alive > 0 and a_alive == 0:
        winner_side, reason, tiebreak = "B", "elimination", None
    elif a_alive == 0 and b_alive == 0:
        winner_side, reason, tiebreak = None, "mutual_destruction", None
    else:
        # Step cap reached with survivors on both sides -> tiebreak.
        a_hp = sum(w.health for w in sim.warriors if w.is_alive)
        b_hp = sum(w.health for w in sim.enemies if w.is_alive)
        a_dmg = sum(float(w.statistics.get("damage_dealt", 0.0)) for w in sim.warriors)
        b_dmg = sum(float(w.statistics.get("damage_dealt", 0.0)) for w in sim.enemies)
        if a_alive != b_alive:
            winner_side, tiebreak = ("A" if a_alive > b_alive else "B"), "survivors"
        elif a_hp != b_hp:
            winner_side, tiebreak = ("A" if a_hp > b_hp else "B"), "total_hp"
        elif a_dmg != b_dmg:
            winner_side, tiebreak = ("A" if a_dmg > b_dmg else "B"), "damage_dealt"
        else:
            coin = random.Random(seed).randrange(2)
            winner_side, tiebreak = ("A" if coin == 0 else "B"), "coin_flip"
        reason = "step_cap"

    return {
        "seed": seed,
        "steps": steps,
        "survivors_a": a_alive,
        "survivors_b": b_alive,
        "winner_side": winner_side,
        "reason": reason,
        "tiebreak": tiebreak,
    }


# --------------------------------------------------------------------------
# Tournament
# --------------------------------------------------------------------------
def run_tournament(gladiators: int = DEFAULT_GLADIATORS, team_size: int = DEFAULT_TEAM_SIZE,
                   seed: int = DEFAULT_SEED, step_cap: int = DEFAULT_STEP_CAP,
                   arena: Tuple[int, int] = DEFAULT_ARENA,
                   progress: bool = True) -> Dict:
    """Run the full round-robin elimination tournament and build the save payload."""
    t0 = time.time()
    roster = build_roster(gladiators, seed)
    teams = form_teams(roster, team_size, seed)
    team_ids = [f"TEAM_{i + 1:03d}" for i in range(len(teams))]
    # Warrior UUIDs are random per run; names + genome seeds are the deterministic keys.
    team_members = {tid: [w.identity.name for w in members]
                    for tid, members in zip(team_ids, teams)}
    team_index = {w.identity.name: tid for tid, members in zip(team_ids, teams) for w in members}
    team_by_id = dict(zip(team_ids, teams))

    seed_stream = match_seed_stream(seed)
    shuffle_rng = random.Random(seed ^ STREAM_TEAM_SHUFFLE ^ 0x0F0F)

    alive = list(team_ids)
    rounds: List[Dict] = []
    match_seeds: List[int] = []
    elimination_order: List[str] = []
    match_no = 0

    while len(alive) > 1:
        order = list(alive)
        shuffle_rng.shuffle(order)
        byes: List[str] = []
        if len(order) % 2 == 1:
            # The middle team of the shuffled order sits out; the fresh shuffle
            # each round rotates who gets the bye.
            byes = [order[len(order) // 2]]
        pairs = [(order[i], order[-1 - i]) for i in range(len(order) // 2)]

        round_matches: List[Dict] = []
        for team_a_id, team_b_id in pairs:
            match_no += 1
            combat_seed = seed_stream.randrange(1, 2**31 - 1)  # fresh seed per combat
            match_seeds.append(combat_seed)
            result = run_match(team_by_id[team_a_id], team_by_id[team_b_id],
                               combat_seed, step_cap, arena)
            if result["winner_side"] is None:
                # Mutual destruction: seeded coin flip decides who is eliminated.
                loser_id = random.Random(combat_seed).choice([team_a_id, team_b_id])
                winner_id = team_b_id if loser_id == team_a_id else team_a_id
                result["winner_side"] = "B" if winner_id == team_b_id else "A"
                result["reason"] = "mutual_destruction_decided"
            else:
                winner_id = team_a_id if result["winner_side"] == "A" else team_b_id
                loser_id = team_b_id if winner_id == team_a_id else team_a_id
            elimination_order.append(loser_id)
            round_matches.append({
                "match": match_no, "round": len(rounds) + 1, "seed": combat_seed,
                "team_a": team_a_id, "team_b": team_b_id,
                "winner": winner_id, "loser": loser_id,
                "steps": result["steps"],
                "survivors_a": result["survivors_a"], "survivors_b": result["survivors_b"],
                "reason": result["reason"], "tiebreak": result["tiebreak"],
            })
            if progress:
                print(f"  R{len(rounds) + 1:02d} M{match_no:03d} "
                      f"{team_a_id} vs {team_b_id} -> {winner_id} "
                      f"({result['steps']} steps, {result['survivors_a']}v{result['survivors_b']}, "
                      f"{result['reason']}, seed={combat_seed})")
        round_losers = {m["loser"] for m in round_matches}
        alive = [tid for tid in order if tid not in round_losers]
        rounds.append({"round": len(rounds) + 1, "matches": round_matches, "byes": byes})
        if progress:
            print(f"Round {len(rounds)}: {len(round_matches)} combats, "
                  f"byes={byes or 'none'}, {len(alive)} teams remain "
                  f"({time.time() - t0:.1f}s)")

    champion_id = alive[0]
    champion_members = [
        {"name": w.identity.name, "archetype": w.provenance.get("archetype"),
         "genome_seed": w.genome.seed,
         "health": round(w.health, 1), "max_health": round(w.max_health, 1)}
        for w in team_by_id[champion_id]
    ]
    payload = {
        "format": FORMAT_TAG,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "config": {
            "gladiators": gladiators, "team_size": team_size, "seed": seed,
            "step_cap": step_cap, "arena": list(arena), "name_prefix": NAME_PREFIX,
        },
        "roster": [
            {"name": w.identity.name, "archetype": w.provenance.get("archetype"),
             "genome_seed": w.genome.seed, "team": team_index[w.identity.name]}
            for w in roster
        ],
        "teams": [{"team_id": tid, "members": team_members[tid]} for tid in team_ids],
        "match_seeds": match_seeds,
        "rounds": rounds,
        "elimination_order": elimination_order,
        "champion": {"team_id": champion_id, "members": champion_members,
                     "losses": 0},
        "total_combats": match_no,
    }
    payload["checksum"] = compute_checksum(payload)
    if progress:
        print(f"Tournament done in {time.time() - t0:.1f}s: {match_no} combats, "
              f"champion {champion_id}")
    return payload


# --------------------------------------------------------------------------
# Save / checksum / verify / replay
# --------------------------------------------------------------------------
def compute_checksum(payload: Dict) -> str:
    body = {k: v for k, v in payload.items() if k != "checksum"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def default_save_path() -> Path:
    data_dir = Path(os.environ.get("WARRIOR_DATA_DIR", str(ROOT / "data")))
    return data_dir / "arena_tournament.json"


def save_tournament(payload: Dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_tournament(path: Path) -> Dict:
    if not path.exists():
        raise ArenaError(f"Save file not found: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ArenaError(f"Save file is not valid JSON: {exc}") from exc


def verify_tournament(payload: Dict) -> List[str]:
    """Check save integrity. Returns a list of problems (empty = PASS)."""
    problems: List[str] = []
    cfg = payload.get("config", {})
    roster = payload.get("roster", [])
    teams = payload.get("teams", [])
    rounds = payload.get("rounds", [])
    champion = payload.get("champion", {})

    # 1) Checksum.
    declared = payload.get("checksum", "")
    actual = compute_checksum(payload)
    if declared != actual:
        problems.append(f"checksum mismatch: declared {declared[:12]}… actual {actual[:12]}…")

    # 2) Roster / team invariants.
    n_gladiators = int(cfg.get("gladiators", 0))
    team_size = int(cfg.get("team_size", 0))
    if len(roster) != n_gladiators:
        problems.append(f"roster has {len(roster)} warriors, config says {n_gladiators}")
    if len(teams) * team_size != len(roster):
        problems.append(f"teams ({len(teams)} x {team_size}) do not cover the roster ({len(roster)})")
    seen_ids = set()
    for team in teams:
        if len(team["members"]) != team_size:
            problems.append(f"{team['team_id']} has {len(team['members'])} members, expected {team_size}")
        for wid in team["members"]:
            if wid in seen_ids:
                problems.append(f"warrior {wid} appears in two teams")
            seen_ids.add(wid)
    roster_names = {entry["name"] for entry in roster}
    if seen_ids != roster_names:
        problems.append("team membership does not match the roster")

    # 3) Combat invariants: every combat has a fresh, unique seed.
    match_seeds = payload.get("match_seeds", [])
    all_match_seeds = [m["seed"] for r in rounds for m in r["matches"]]
    if len(set(all_match_seeds)) != len(all_match_seeds):
        problems.append("two combats share the same seed")
    if match_seeds != all_match_seeds:
        problems.append("stored match_seeds do not match the round records")

    # 4) Elimination invariants.
    total_combats = int(payload.get("total_combats", 0))
    if total_combats != len(all_match_seeds) or total_combats != len(teams) - 1:
        problems.append(f"total_combats {total_combats} != matches {len(all_match_seeds)} "
                        f"!= teams-1 {len(teams) - 1}")
    losses: Dict[str, int] = {}
    for r in rounds:
        for m in r["matches"]:
            if m["team_a"] == m["team_b"]:
                problems.append(f"match {m['match']} pairs a team with itself")
            losses[m["loser"]] = losses.get(m["loser"], 0) + 1
    champion_id = champion.get("team_id")
    for team in teams:
        tid = team["team_id"]
        if tid == champion_id:
            if losses.get(tid, 0) != 0:
                problems.append(f"champion {tid} has {losses[tid]} losses")
        elif losses.get(tid, 0) != 1:
            problems.append(f"team {tid} has {losses.get(tid, 0)} losses, expected exactly 1")
    elim = payload.get("elimination_order", [])
    if len(elim) != total_combats or set(elim) != {t["team_id"] for t in teams} - {champion_id}:
        problems.append("elimination_order does not cover every non-champion team exactly once")

    # 5) Roster regeneration: the save must correspond to its declared seed.
    #    Warrior UUIDs are random per run, so compare the deterministic keys:
    #    (name, genome_seed, archetype) in factory order.
    try:
        fresh = build_roster(n_gladiators, int(cfg.get("seed", 0)),
                             cfg.get("name_prefix", NAME_PREFIX))
        fresh_keys = [(w.identity.name, w.genome.seed, w.provenance.get("archetype"))
                      for w in fresh]
        saved_keys = [(entry["name"], entry["genome_seed"], entry["archetype"])
                      for entry in roster]
        if fresh_keys != saved_keys:
            problems.append("roster does not regenerate from the declared seed (keys differ)")
    except Exception as exc:
        problems.append(f"roster regeneration failed: {exc}")
    return problems


def replay_tournament(payload: Dict) -> Dict:
    """Re-run the tournament from the saved config and compare every combat."""
    cfg = payload.get("config", {})
    fresh = run_tournament(gladiators=int(cfg["gladiators"]), team_size=int(cfg["team_size"]),
                           seed=int(cfg["seed"]), step_cap=int(cfg["step_cap"]),
                           arena=tuple(cfg.get("arena", DEFAULT_ARENA)), progress=False)
    comparisons: List[str] = []
    old_matches = [m for r in payload.get("rounds", []) for m in r["matches"]]
    new_matches = [m for r in fresh.get("rounds", []) for m in r["matches"]]
    if len(old_matches) != len(new_matches):
        comparisons.append(f"combat count differs: {len(old_matches)} vs {len(new_matches)}")
    for old, new in zip(old_matches, new_matches):
        for key in ("seed", "winner", "loser", "steps", "survivors_a", "survivors_b", "reason"):
            if old.get(key) != new.get(key):
                comparisons.append(f"match {old.get('match')} field '{key}': "
                                   f"{old.get(key)!r} vs {new.get(key)!r}")
    if payload.get("champion", {}).get("team_id") != fresh.get("champion", {}).get("team_id"):
        comparisons.append(f"champion differs: {payload.get('champion', {}).get('team_id')} "
                           f"vs {fresh.get('champion', {}).get('team_id')}")
    return {"matches_compared": len(old_matches), "differences": comparisons,
            "replay_champion": fresh.get("champion", {}).get("team_id")}


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Round-Robin Arena: teams of 5, last team standing.")
    parser.add_argument("command", nargs="?", default="run",
                        choices=["run", "verify", "replay"],
                        help="run the tournament, verify the save, or replay it")
    parser.add_argument("--gladiators", type=int, default=DEFAULT_GLADIATORS)
    parser.add_argument("--team-size", type=int, default=DEFAULT_TEAM_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--step-cap", type=int, default=DEFAULT_STEP_CAP)
    parser.add_argument("--out", type=str, default=None, help="save path (default: data/arena_tournament.json)")
    parser.add_argument("--quiet", action="store_true", help="suppress per-combat progress")
    args = parser.parse_args(argv)

    out_path = Path(args.out) if args.out else default_save_path()

    if args.command == "run":
        payload = run_tournament(gladiators=args.gladiators, team_size=args.team_size,
                                 seed=args.seed, step_cap=args.step_cap,
                                 progress=not args.quiet)
        path = save_tournament(payload, out_path)
        print(f"Saved: {path}")
        print(f"Checksum: {payload['checksum']}")
        champ = payload["champion"]
        print(f"Champion: {champ['team_id']} — "
              + ", ".join(m["name"] for m in champ["members"]))
        # Self-check right after saving.
        problems = verify_tournament(load_tournament(path))
        if problems:
            print("POST-SAVE VERIFICATION FAILED:")
            for p in problems:
                print(f"  - {p}")
            return 1
        print("Post-save verification: PASS")
        return 0

    if args.command == "verify":
        payload = load_tournament(out_path)
        problems = verify_tournament(payload)
        if problems:
            print(f"VERIFY FAIL ({len(problems)} problems):")
            for p in problems:
                print(f"  - {p}")
            return 1
        champ = payload.get("champion", {})
        print(f"VERIFY PASS — {payload.get('total_combats')} combats, "
              f"checksum {payload.get('checksum', '')[:16]}…, champion {champ.get('team_id')}")
        return 0

    if args.command == "replay":
        payload = load_tournament(out_path)
        result = replay_tournament(payload)
        if result["differences"]:
            print(f"REPLAY FAIL — {len(result['differences'])} differences:")
            for d in result["differences"][:20]:
                print(f"  - {d}")
            return 1
        print(f"REPLAY PASS — {result['matches_compared']} combats reproduced exactly, "
              f"champion {result['replay_champion']}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())