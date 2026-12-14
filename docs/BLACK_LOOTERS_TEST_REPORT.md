# BLACK LOOTERS — Automated Test Report

**Date:** 2026-12-12
**Suite:** `TESTS/` (pytest)
**Result:** ✅ **103 passed, 0 failed, 0 errors** (0.55 s)

Every test below actually ran and passed; no results are reported that were not executed.

## Summary by file

| Test file | Tests | Scope |
|---|---|---|
| `TESTS/test_warrior_road_life.py` | 26 | Pre-existing core behaviour (regression) |
| `TESTS/test_g001_regressions.py` | 10 | Pre-existing G001 regression guard |
| `TESTS/test_lifecycle_vault.py` | 15 | Pre-existing lifecycle / vault behaviour |
| `TESTS/test_black_looters.py` | **52** | **New — raid expansion (this task)** |
| **Total** | **103** | |

The 51 pre-existing tests were **not modified**; they still pass against the expanded
interpreter, confirming no existing functionality was broken.

## New coverage (`test_black_looters.py`, 52 tests)

### Command registry (Phase 2C/2D/2E/2F)
- Every one of the **37 new raid commands** is present in the registry and dispatchable
  (`FINISH_OPPONENT`, `SELECT_TARGET`, `PRIORITIZE_TARGET`, `PROTECT_ALLY`,
  `INTERCEPT_ATTACK`, `HOLD_POSITION`, `MAINTAIN_DISTANCE`, `FLANK_OPPONENT`,
  `EXECUTE_COMBO`, `CHECK_TARGET_HEALTH`, `CHECK_ALLY_HEALTH`, `EVALUATE_THREAT_LEVEL`,
  `CONFIRM_KILL`, `VERIFY_OPPONENT_DEFEATED`, `SHARE_DISCOVERY`, `SHARE_TARGET`,
  `SHARE_THREAT`, `REQUEST_SUPPORT`, `ASSIST_ALLY`, `REGROUP_TEAM`, `FORMATION_MOVE`,
  `PROTECT_REAR`, `CHECK_TEAM_INTEGRITY`, `ELECT_TEAM_LEADER`, `UPDATE_TEAM_KNOWLEDGE`,
  `START_RAID`, `SCAN_RAID_AREA`, `IDENTIFY_RAID_OBJECTIVES`, `DETECT_TRAPS`,
  `DETECT_HIDDEN_LOOT`, `EVALUATE_LOOT_VALUE`, `COLLECT_LOOT`, `SECURE_AREA`,
  `CHECK_EXTRACTION_ROUTE`, `EXTRACT_TEAM`, `RECORD_RAID_RESULT`, `UPDATE_RAID_KNOWLEDGE`).
- A representative sample of pre-existing commands still resolves.
- An unknown `RUN` command is rejected with a clear error.

### Conditions (Phase 2B)
- Every one of the **21 condition aliases** is recognised (no "Unknown variable").
- `AND` / `OR` / `NOT` / parentheses over real observation variables.
- Numeric comparisons (`<=`, `>=`, `<`, `>`, `==`, `!=`).
- Nested `IF/ELSE/END` blocks select the correct branch.
- Unknown condition variables raise a useful error.
- Derived `ALLY_IN_DANGER` / `OPPONENT_VULNERABLE` reflect real warrior state.

### Variables / genome access (Phase 2A)
- Namespaced access `WARRIOR.health`, `WARRIOR.genome.<trait>`, `TEAM.member_count`.
- Unknown namespace variable and unknown bare variable both raise.
- Boolean, numeric, float and string values; arithmetic in `SET`.

### Execution safety (Phase 2G)
- `REPEAT` count bounds (0–50) enforced.
- `REPEAT` block budget and per-cycle instruction budget enforced.
- Invalid jump label rejected.
- Missing `END` / unknown command detected by `validate_structure`.
- Execution log is bounded.

### Team coordination (Phase 2E / 5)
- Shared knowledge lands in the squad, never overwrites personal memory or genome.
- `SHARE_DISCOVERY` / `SHARE_THREAT` / `SHARE_TARGET` populate squad intel.
- `CHECK_TEAM_INTEGRITY`, `ELECT_TEAM_LEADER`, `REQUEST_SUPPORT` behave correctly.

### Loot (Phase 2F)
- Value ordering by rarity (Legendary > Common).
- Loot suspended while combat is active; blocked reason recorded.
- `COLLECT_LOOT` refused during combat, succeeds when area is secure.
- Inventory capacity limit enforced.

### Combat doctrine (Phase 3)
- `FINISH_OPPONENT` targets the weakest alive opponent.
- Defeat is **verified**, never assumed from an issued attack.
- `PROTECT_ALLY` shields a wounded member.
- `SECURE_AREA` requires verified defeat of all opponents.
- `FORMATION_MOVE` validates the formation name.

### Import / export
- Raid warrior round-trip (write → load) preserves identity, program, genome, provenance.
- Raid genome normalises and validates.
- All five `BLACK_LOOTERS` files load, validate, and pass `validate_raid_program`.

## Integration scenarios (Phase 8, TESTS 1–10) — all passed

| # | Scenario | Result |
|---|---|---|
| 1 | SHADE discovers an enemy and reports it to the squad | ✅ |
| 2 | GRIMJAW engages an enemy and protects an ally | ✅ |
| 3 | FALCON identifies and attacks the highest-priority target | ✅ |
| 4 | MERCY detects a wounded ally and prioritizes protection | ✅ |
| 5 | MIMIC detects legendary loot but waits until the area is secure | ✅ |
| 6 | Two warriors attack the same enemy without corrupting target state | ✅ |
| 7 | A wounded ally causes the team to interrupt optional looting | ✅ |
| 8 | The squad finishes hostile opponents and verifies their defeat | ✅ |
| 9 | The squad extracts together when the raid becomes too dangerous | ✅ |
| 10 | All five warriors retain separate memories and genomes after a raid | ✅ |

## How to reproduce

```bash
cd Warrior_Road_Life
.venv/bin/python -m pytest TESTS/ -q
# -> 103 passed
```