"""Tests for the Round-Robin Arena (1000 gladiators default, teams of 5, last team standing).

Covers roster determinism, team formation, the fresh-seed-per-combat stream,
single-combat determinism, a small end-to-end tournament, save/verify integrity,
tamper detection and exact replay.
"""
import pytest

from round_robin_arena import (
    ArenaError,
    build_roster,
    compute_checksum,
    form_teams,
    load_tournament,
    match_seed_stream,
    replay_tournament,
    run_match,
    run_tournament,
    save_tournament,
    verify_tournament,
)


# --- roster + teams ---------------------------------------------------------
def test_build_roster_is_deterministic():
    a = build_roster(20, seed=11)
    b = build_roster(20, seed=11)
    assert len(a) == 20
    # Warrior UUIDs are random per run; name + genome seed are the deterministic keys.
    keys_a = [(w.identity.name, w.genome.seed, w.provenance.get("archetype")) for w in a]
    keys_b = [(w.identity.name, w.genome.seed, w.provenance.get("archetype")) for w in b]
    assert keys_a == keys_b


def test_form_teams_sizes_and_determinism():
    warriors = build_roster(20, seed=11)
    t1 = form_teams(warriors, 5, seed=11)
    t2 = form_teams(warriors, 5, seed=11)
    assert len(t1) == 4
    assert all(len(team) == 5 for team in t1)
    assert [[w.identity.name for w in team] for team in t1] == \
           [[w.identity.name for w in team] for team in t2]


def test_form_teams_rejects_uneven_count():
    warriors = build_roster(22, seed=11)
    with pytest.raises(ArenaError):
        form_teams(warriors, 5, seed=11)


# --- fresh seed per combat --------------------------------------------------
def test_seed_stream_gives_distinct_seeds_and_is_reproducible():
    stream = match_seed_stream(2026)
    seeds = [stream.randrange(1, 2**31 - 1) for _ in range(100)]
    assert len(set(seeds)) == 100  # no repeats within a tournament
    stream2 = match_seed_stream(2026)
    again = [stream2.randrange(1, 2**31 - 1) for _ in range(100)]
    assert again == seeds  # same tournament seed -> same stream


# --- single combat ----------------------------------------------------------
def test_run_match_is_deterministic_for_same_seed():
    roster = build_roster(10, seed=99)
    r1 = run_match(roster[:5], roster[5:], seed=1234, step_cap=60)
    fresh = build_roster(10, seed=99)  # fresh objects: warriors carry wounds
    r2 = run_match(fresh[:5], fresh[5:], seed=1234, step_cap=60)
    assert r1 == r2
    assert r1["winner_side"] in ("A", "B", None)
    assert r1["steps"] >= 1


def test_run_match_records_the_combat_seed():
    roster = build_roster(10, seed=99)
    r = run_match(roster[:5], roster[5:], seed=4242, step_cap=60)
    assert r["seed"] == 4242


# --- small end-to-end tournament --------------------------------------------
def test_small_tournament_end_to_end(tmp_path):
    payload = run_tournament(gladiators=40, team_size=5, seed=777,
                             step_cap=60, progress=False)
    # 8 teams -> 7 combats (one elimination per combat)
    assert payload["total_combats"] == 7
    assert len(payload["match_seeds"]) == 7
    assert len(set(payload["match_seeds"])) == 7  # fresh seed per combat
    champ = payload["champion"]["team_id"]
    losses = [m["loser"] for r in payload["rounds"] for m in r["matches"]]
    assert champ not in losses
    assert len(losses) == 7
    assert len(payload["elimination_order"]) == 7

    path = save_tournament(payload, tmp_path / "arena.json")
    loaded = load_tournament(path)
    assert verify_tournament(loaded) == []


def test_verify_detects_tampering(tmp_path):
    payload = run_tournament(gladiators=40, team_size=5, seed=777,
                             step_cap=60, progress=False)
    path = save_tournament(payload, tmp_path / "arena.json")
    loaded = load_tournament(path)
    loaded["champion"]["team_id"] = "TEAM_999"
    problems = verify_tournament(loaded)
    assert any("checksum" in p for p in problems)


def test_checksum_is_stable():
    payload = run_tournament(gladiators=40, team_size=5, seed=777,
                             step_cap=60, progress=False)
    assert compute_checksum(payload) == payload["checksum"]


def test_replay_reproduces_every_combat():
    payload = run_tournament(gladiators=40, team_size=5, seed=777,
                             step_cap=60, progress=False)
    result = replay_tournament(payload)
    assert result["matches_compared"] == 7
    assert result["differences"] == []
    assert result["replay_champion"] == payload["champion"]["team_id"]