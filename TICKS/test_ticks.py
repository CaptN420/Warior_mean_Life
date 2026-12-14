"""Deliverable 5 — TICKS test suite.

Covers, with real execution (nothing faked):
  1. determinism (same seed -> identical replay; different seed -> divergence)
  2. snapshot replay (restore a snapshot, continue, match the original)
  3. forbidden-transition rejection (outcome "fail", no state change)
  4. no-effect recording (attack on a dead enemy -> "no_effect" journal line)
  5. bypass detection (present mutated outside the interpreter -> integrity False)
  6. death handling (hp <= 0 -> DEAD state, immediate snapshot, actor stops acting)
  7. journal line format (exact middleware keys)
  8. memory model (past stores only changes; no "future" field anywhere)

Run:
    .venv/bin/python -m pytest TICKS/test_ticks.py -q
"""
from __future__ import annotations

import pytest

from TICKS.deltas import CaptainDeltas
from TICKS.memory import ChangeEvent, SlidingWindowMemory
from TICKS.tick_loop import TickLoop, build_demo_squad
from TICKS.thinker import AUTHORIZED_TRANSITIONS, Thinker, is_authorized


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _single_actor_kernel(seed: int, hp: float = 100.0, enemy_hp: float = 100.0,
                         state: str = "FIGHT") -> CaptainDeltas:
    kernel = CaptainDeltas(seed=seed, snapshot_every=50)
    memory = SlidingWindowMemory("A", initial_state=state, initial_hp=hp,
                                 initial_enemy_hp=enemy_hp)
    present = dict(memory.present())
    present["max_hp"] = hp
    memory.set_present(present)
    kernel.register("A", Thinker("A"), memory)
    return kernel


def _strip_snapshot_id(lines):
    """Journal lines minus snapshot_id (ids can differ across a restore)."""
    return [{k: v for k, v in line.items() if k != "snapshot_id"} for line in lines]


# ---------------------------------------------------------------------------
# 1. determinism
# ---------------------------------------------------------------------------
def test_same_seed_produces_identical_journal():
    a = build_demo_squad(seed=777)
    b = build_demo_squad(seed=777)
    a.run(60)
    b.run(60)
    assert a.kernel.journal == b.kernel.journal
    assert len(a.kernel.journal) > 0


def test_different_seed_diverges():
    a = build_demo_squad(seed=1)
    b = build_demo_squad(seed=2)
    a.run(60)
    b.run(60)
    assert a.kernel.journal != b.kernel.journal


# ---------------------------------------------------------------------------
# 2. snapshot replay
# ---------------------------------------------------------------------------
def test_snapshot_replay_continues_identically():
    original = build_demo_squad(seed=777)
    original.run(10)
    baseline_len = len(original.kernel.journal)

    # Anchor the replay: the t=0 baseline snapshot predates the actors,
    # so force a real snapshot at t=10 before restoring from it.
    snap_id = original.kernel._take_snapshot()
    snap = original.kernel.snapshots[snap_id]
    restored = CaptainDeltas.from_snapshot(snap)  # returns the kernel itself

    original.run(10)   # continue the original past the snapshot point
    restored.run(10)   # replay the same continuation from the snapshot

    original_tail = original.kernel.journal[baseline_len:]
    assert _strip_snapshot_id(original_tail) == _strip_snapshot_id(restored.journal)
    assert len(restored.journal) == len(original_tail)


# ---------------------------------------------------------------------------
# 3. forbidden-transition rejection
# ---------------------------------------------------------------------------
def test_forbidden_transition_is_rejected():
    kernel = _single_actor_kernel(seed=5)
    line = kernel.submit({"actor": "A", "state_before": "DEAD", "action": "attack"})
    assert line["outcome"] == "fail"
    # State untouched.
    assert kernel.actors["A"]["memory"].state() == "FIGHT"


def test_unknown_state_is_rejected():
    kernel = _single_actor_kernel(seed=5)
    line = kernel.submit({"actor": "A", "state_before": "PANIC", "action": "attack"})
    assert line["outcome"] == "fail"


def test_table_covers_all_states():
    for state in ("IDLE", "OBSERVE", "FIGHT", "FLEE", "RECOVER", "DEAD"):
        assert state in AUTHORIZED_TRANSITIONS
    assert AUTHORIZED_TRANSITIONS["DEAD"] == {}


def test_thinker_only_proposes_authorized_actions():
    thinker = Thinker("A", seuil_fuite=0.5, seuil_retour=0.9, seuil_urgence=0.0)
    for state in AUTHORIZED_TRANSITIONS:
        if state == "DEAD":
            continue  # death has no transitions; checked separately below
        present = {"state": state, "hp_self": 10.0, "max_hp": 100.0,
                   "hp_enemy": 50.0, "urgency": 5.0}
        proposal = thinker.propose(present, [])
        assert is_authorized(proposal["state_before"], proposal["action"])

    # DEAD: the thinker proposes the inert "hold". It is never executed —
    # step() skips DEAD actors, and submit() would reject it (empty table).
    dead_proposal = Thinker("A").propose(
        {"state": "DEAD", "hp_self": 0.0, "max_hp": 100.0,
         "hp_enemy": 50.0, "urgency": 0.0}, [])
    assert dead_proposal["action"] == "hold"


# ---------------------------------------------------------------------------
# 4. no-effect recording
# ---------------------------------------------------------------------------
def test_attack_on_dead_enemy_records_no_effect():
    kernel = _single_actor_kernel(seed=9, hp=100.0, enemy_hp=0.0)
    before = dict(kernel.actors["A"]["memory"].present())
    line = kernel.submit({"actor": "A", "state_before": "FIGHT", "action": "attack"})
    assert line["outcome"] == "no_effect"
    after = dict(kernel.actors["A"]["memory"].present())
    assert after["hp_self"] == before["hp_self"]
    assert after["hp_enemy"] == before["hp_enemy"]
    # The no-effect event is still recorded in the journal.
    assert line in kernel.journal


# ---------------------------------------------------------------------------
# 5. bypass detection
# ---------------------------------------------------------------------------
def test_direct_present_mutation_is_detected():
    kernel = _single_actor_kernel(seed=11)
    assert kernel.verify_integrity("A") is True

    # Mutate present WITHOUT going through the interpreter.
    memory = kernel.actors["A"]["memory"]
    tampered = dict(memory.present())
    tampered["hp_self"] = 999.0
    memory.set_present(tampered)

    assert kernel.verify_integrity("A") is False


def test_interpreter_writes_keep_integrity():
    kernel = _single_actor_kernel(seed=11)
    kernel.run(5)
    assert kernel.verify_integrity("A") is True


# ---------------------------------------------------------------------------
# 6. death handling
# ---------------------------------------------------------------------------
def test_death_sets_dead_state_and_snapshots():
    kernel = _single_actor_kernel(seed=42, hp=2.0, enemy_hp=100.0)
    snaps_before = len(kernel.snapshots)

    died = False
    for _ in range(50):
        if kernel.actors["A"]["memory"].state() == "DEAD":
            died = True
            break
        kernel.submit({"actor": "A", "state_before": "FIGHT", "action": "attack"})

    assert died, "actor never died despite tiny hp and repeated attacks"
    assert len(kernel.snapshots) > snaps_before, "death did not trigger a snapshot"
    assert kernel.actors["A"]["memory"].present()["hp_self"] <= 0.0


def test_dead_actor_stops_acting():
    kernel = _single_actor_kernel(seed=42, hp=2.0, enemy_hp=100.0)
    for _ in range(50):
        if kernel.actors["A"]["memory"].state() == "DEAD":
            break
        kernel.submit({"actor": "A", "state_before": "FIGHT", "action": "attack"})

    lines_before = len(kernel.journal)
    kernel.step()  # dead actor must be skipped
    assert len(kernel.journal) == lines_before


# ---------------------------------------------------------------------------
# 7. journal line format
# ---------------------------------------------------------------------------
def test_journal_line_format():
    loop = build_demo_squad(seed=777)
    loop.run(20)
    expected_keys = {"clock", "t", "actor", "state_before", "action",
                     "delta", "outcome", "snapshot_id"}
    allowed_outcomes = {"success", "fail", "no_effect"}
    for line in loop.kernel.journal:
        assert set(line.keys()) == expected_keys
        assert line["clock"] == "tick"
        assert isinstance(line["t"], int)
        assert line["outcome"] in allowed_outcomes


# ---------------------------------------------------------------------------
# 8. memory model: only changes, never a "future" field
# ---------------------------------------------------------------------------
def test_past_stores_only_changes_and_no_future_field():
    kernel = _single_actor_kernel(seed=13)
    kernel.run(8)
    memory = kernel.actors["A"]["memory"]

    assert "future" not in dict(memory.present())
    for entry in memory.past_dicts():
        assert set(entry.keys()) == {"t", "kind", "actor", "data"}
        assert entry["kind"] in {"transition", "damage", "message", "death"}


def test_sliding_window_respects_taille_memoire():
    memory = SlidingWindowMemory("A", taille_memoire=3)
    for i in range(10):
        memory.record_change(ChangeEvent(t=i, kind="transition", actor="A", data={}))
    assert len(memory.past()) == 3
    assert [e.t for e in memory.past()] == [7, 8, 9]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))