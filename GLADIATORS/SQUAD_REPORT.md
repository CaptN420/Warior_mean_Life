# GLADIATORS — Tactical Squad Final Report

**Project:** Warrior_Road_Life · **Squad:** GLADIATORS · **Generated:** 2026-12-12
**Builder:** `GLADIATORS/build_squad.py` (deterministic, real pipeline) · **Harness:** `GLADIATORS/run_squad_sim.py`

Every warrior is built through the project's real raid-warrior pipeline
(`CORE.transfer.raid_warrior`), every program is validated by the real ΔCaptN
interpreter, and every simulation run executes the real `Squad` / `CombatView` /
`CombatEngine` / `Arena` with the real `ΔCaptNInterpreter`. Nothing is faked.

---

## 1. Squad overview

| Field | Value |
|---|---|
| Name | GLADIATORS |
| Leader | WARLORD |
| Formation | wedge (tip forward toward the enemy) |
| Members | 5 (WARLORD, EXECUTIONER, WARDEN, HUNTER, VANGUARD) |
| Doctrine | team 95 · combat 100 · survival 95 · extraction 100 · loot 60 |

Doctrine flags (from `GLADIATORS.squad.json`): `finish_hostiles`,
`protect_allies_before_loot`, `verify_defeat_before_secure`, `never_abandon_member`,
`loot_suspended_during_combat`, `retreat_on_unacceptable_risk` — all true. Loot is
subordinate to combat and survival; shared team knowledge never overwrites an
individual warrior's memory/genome/personality.

---

## 2. The five warriors and their roles

| Warrior | Role | Personality | Weapon / Armor | HP / STA / MANA |
|---|---|---|---|---|
| **WARLORD** | Tactical Commander / Frontline Tank | Extremely analytical, aggressive leadership, prioritizes team survival over personal glory | Heavy shield + mace / Heavy plate | 135 / 142.5 / 138 |
| **EXECUTIONER** | Heavy Damage / Opportunistic Assassin | Ruthless, patient until the right opportunity, brutal on vulnerable targets | Greatsword / Reinforced leather | 110 / 130 / 122 |
| **WARDEN** | Support / Combat Medic / Defensive Specialist | Protective, highly observant, survival-oriented, aggression only when necessary | Mace + sacred focus / Chain + talisman | 122 / 136 / 140 |
| **HUNTER** | Long-Range Damage / Battlefield Control | Extremely analytical, patient, strategic, prefers controlled engagements | Longbow + arcane bolts / Light hardened leather | 106 / 128 / 142 |
| **VANGUARD** | Mobile Bruiser / Interceptor / Flanker | Aggressive, opportunistic, adaptive, strong protective instincts | Twin axes / Medium plate | 126 / 138 / 124 |

Each warrior has a **distinct raid genome** (separate `genomes/*.genome.json`), a
distinct ΔCaptN behavior program, and a role-specific doctrine embedded in its
`CORE:` section. No two warriors run the same strategy.

Raid trait highlights (0–100 scale, normalized to genome 0.0–1.0; `endurance`
derived from `robustness`, `intelligence` from `analysis`):
- WARLORD — robustness 85, defense 82, analysis 88, leadership 92.
- EXECUTIONER — strength 92, agility 85, speed 88, opportunism 95.
- WARDEN — cooperation 95, affinity 92, empathy 90, control 88, analysis 90.
- HUNTER — perception 96, analysis 92, agility 82, speed 86, focus 85.
- VANGUARD — speed 92, agility 88, cooperation 90, instinct 85, adaptability 80.

---

## 3. ΔCaptN program design (only recognized operations, canonical syntax)

All programs use **only** operations present in the live 123-op `_ops` registry and
condition aliases the interpreter actually evaluates. Structural validation returns
**0 errors and 0 warnings** for all five programs.

**Operations used** (all registered): `OBSERVE`, `EVALUATE_THREAT_LEVEL`,
`CHECK_ALLY_HEALTH`, `CHECK_TEAM_INTEGRITY`, `EVALUATE_TEAM_STATUS`, `EVALUATE_DISTANCE`,
`CHECK_TARGET_HEALTH`, `PRIORITIZE_TARGET`, `SHARE_TARGET`, `SHARE_THREAT`,
`REQUEST_SUPPORT`, `FINISH_OPPONENT`, `SELECT_TARGET`, `EXECUTE_COMBO`,
`FLANK_OPPONENT`, `PROTECT_ALLY`, `INTERCEPT_ATTACK`, `ASSIST_ALLY`, `ATTACK`,
`COUNTER`, `BLOCK`, `DODGE`, `MAGIC`, `APPROACH`, `RETREAT`, `HOLD_POSITION`,
`EMERGENCY_SURVIVAL`, `SECURE_AREA`, `RECORD_RAID_RESULT`, `ELECT_TEAM_LEADER`,
`LEARN`, `REVIEW_MEMORY`, `IDENTIFY_PATTERNS`, `SAVE_EXPERIENCE`, `RECORD_EVOLUTION`.

**Conditions used** (all live aliases): `HEALTH_CRITICAL` (≤25%), `HEALTH_DANGER`
(≤40%), `STAMINA_LOW` (≤20), `UNDER_ATTACK`, `ALLY_IN_DANGER`, `OPPONENT_PRESENT`,
`OPPONENT_VULNERABLE`, `OUTNUMBERED`, `TEAM_OUTNUMBERED`, `TEAM_COMPLETE`,
`AREA_SAFE`, `RAID_ACTIVE`, plus namespaced comparisons `WARRIOR.mana >= 10`,
`OPPONENT.distance <= N`.

**Canonical syntax decisions** (why the programs look the way they do):
- `WARRIOR.mana` (namespaced) instead of bare `mana` — bare `mana` is only bound once
  observations load, so it warns during observation-less structural validation; the
  namespaced form resolves from the warrior object and validates cleanly.
- No `RUN BLOCK` immediately followed by `RUN HOLD_POSITION` — `HOLD_POSITION` sets
  `ACTION="hold"` and would cancel the block. Defensive and repositioning actions are
  never chained into a no-op.
- `OUTNUMBERED` never forces retreat/hold by itself. In a 5-vs-7 it is *always* true,
  so gating commitment on it made the whole squad passive exactly when outnumbered.
  Commitment is the default; retreat is a conditional survival gate only.

**Doctrine principles baked into every program:**
1. **Engage by default** — a hunting unit commits (attack nearest / finish weakest).
2. **Focus fire** — `PRIORITIZE_TARGET` + `SHARE_TARGET` rank and broadcast the target;
   `FINISH_OPPONENT` strikes the weakest living enemy. The harness honors the warrior's
   selected `TARGET_ID`, so this concentrates damage instead of being decorative.
3. **Protect the endangered** — `ALLY_IN_DANGER` triggers rescue (engage the threat,
   `PROTECT_ALLY` / `INTERCEPT_ATTACK` / `ASSIST_ALLY`, `REQUEST_SUPPORT`).
4. **Survival gates** — `HEALTH_CRITICAL` → emergency survival; `HEALTH_DANGER` +
   under attack → block/dodge; the squad disengages only when it cannot win.
5. **Stamina-free fallback** — melee warriors switch to `MAGIC` when `STAMINA_LOW` and a
   target is in range, so exhaustion stops silencing them (mana is a separate pool).

---

## 4. Coordination

The squad coordinates through shared team knowledge and target discipline, not a
single hard-coded script:

- **Target sharing:** `SHARE_TARGET` broadcasts each warrior's chosen `TARGET_ID`; the
  simulation resolves attacks against the selected target, so multiple warriors converge
  on one enemy (focus fire is measurable — see §6).
- **Threat sharing:** `SHARE_THREAT` + `EVALUATE_THREAT_LEVEL` keep everyone aligned on
  the most dangerous opponent.
- **Support calls:** `REQUEST_SUPPORT` is raised when outnumbered or when an ally is
  endangered; the `Squad` layer records these (hundreds per engagement).
- **Protection:** the WARLORD holds the line and interrupts; the VANGUARD intercepts and
  flanks; the WARDEN mitigates (`BLOCK`/`DODGE`) and backs endangered allies; the HUNTER
  controls the range from a distance.
- **Retreat discipline:** `retreat_on_unacceptable_risk` — individuals save themselves at
  `HEALTH_CRITICAL` rather than feeding deaths.

A visual coordination diagram is provided in `GLADIATORS/coordination_diagram.html`.

---

## 5. Parser / interpreter validation (real execution)

- `validate_raid_program` on all five programs: **valid = true, 0 errors, 0 warnings**.
- Round-trip: every `.warrior` file reloads via `load_raid_warrior_file`, every genome
  reloads via `GenomeSerializer.load(...).validate()`, and each program smoke-executes
  once against a fresh interpreter — **all pass** (`load_ok`, `genome_file_valid`,
  `solo_execute_success` = true).
- Squad assembly: `build_squad_from_config(GLADIATORS.squad.json)` loads all five
  warriors into a real `Squad` — confirmed by the harness running.
- Across all 7 simulation scenarios: **0 ΔCaptN runtime errors, 0 neural fallbacks**.
  Every decision came from the ΔCaptN programs, never from the neural fallback path.

---

## 6. Simulation results (real runs, seed 777, 24×24 arena)

| # | Scenario | Survive | Kills | Steps | Runtime err | Fallback |
|---|---|---|---|---|---|---|
| 1 | assault_5_vs_7 (5 vs 7 raiders) | **4/5** | 3/7 | 150 | 0 | 0 |
| 2 | wounded_warden (Warden at 25%) | 2/5 | 1/7 | 150 | 0 | 0 |
| 3 | surrounded_warlord (4 ambushers) | **4/5** | **3/4** | 120 | 0 | 0 |
| 4 | weakened_finish (raider at 15%) | **5/5** | 2/3 | 80 | 0 | 0 |
| 5 | ranged_threat (kiting ARCHON) | **5/5** | 0/2 | 90 | 0 | 0 |
| 6 | separated_ally (Vanguard 10 tiles away) | **5/5** | **3/3** | 62 | 0 | 0 |
| 7 | exhausted_squad (stamina 6–8) | **5/5** | **4/4** | 22 | 0 | 0 |

**Coordination evidence (focus fire):**
- assault_5_vs_7: 115 blows land on the top target **RAIDER_2** from **3 distinct attackers**.
- separated_ally: 56 blows on **RAIDER_3** from **4 distinct attackers** (all 3 raiders killed).
- weakened_finish: 53 blows on the weakened **RAIDER_B** from 3 attackers (finish behavior works).
- exhausted_squad: the stamina-free magic fallback produces 29 magic casts and wipes all 4 raiders in 22 steps.

**Honest notes on the hard scenarios:**
- *wounded_warden* and *ranged_threat* are the two weak results. Both involve an enemy
  that **flees or kites**: a retreating equal-mobility enemy is effectively uncatchable in
  this engine (§7), so the squad survives (5/5 in ranged_threat) but cannot always finish the
  target. In wounded_warden the squad is overwhelmed 5-vs-7 while protecting a 25%-HP Warden.
- These are engine/terrain limitations as much as tactic limitations; the programs still
  execute cleanly and the squad does not passively feed deaths.

---

## 7. Missing / limited engine capabilities (observed, not invented)

1. **No stamina recovery reachable from ΔCaptN.** `REST` and `RECOVER` are **not** in the
   123-op `_ops` registry (verified by probe), yet the project's own `simulate.py`
   `DEFAULT_BEHAVIOR` emits `RUN REST` — which silently fails and drops to neural thinking.
   Stamina is a finite per-warrior budget; there is no in-combat recovery operation. The
   squad compensates with the `MAGIC` stamina-free fallback and survival gates.
2. **Magic wastes mana out of range.** `WORLD/arena/combat_engine.py` deducts 10 mana
   *before* the range check, so out-of-range magic burns mana for zero damage. Programs must
   range-gate `MAGIC` (`OPPONENT.distance <= 3`), which they do.
3. **Equal-mobility kiting stalemate.** `_move_away` (retreat) and `_approach` both move one
   tile per step, so a retreating enemy of equal mobility cannot be caught. This is the root
   cause of the weak *ranged_threat* and wounded-fleeing results.
4. **No healing operation.** The Warden is a "combat medic" but the engine has no heal op;
   the medic role is limited to mitigation (`BLOCK`/`DODGE`) and magic damage.

---

## 8. Artifacts

| File | Purpose |
|---|---|
| `WARLORD.warrior`, `EXECUTIONER.warrior`, `WARDEN.warrior`, `HUNTER.warrior`, `VANGUARD.warrior` | The five warriors (loadable via `load_raid_warrior_file`) |
| `genomes/*.genome.json` | Separate raid genomes (loadable via `GenomeSerializer`) |
| `GLADIATORS.squad.json` | Squad config (loadable via `build_squad_from_config`) |
| `build_squad.py` | Deterministic builder + validator + round-trip checker |
| `run_squad_sim.py` | 7-scenario simulation harness (real engine classes) |
| `simulation_report.json` | Machine-readable simulation results |
| `coordination_diagram.html` | Visual squad coordination diagram |
| `debug_sim.py`, `debug_failing.py`, `debug_sep_ranged.py` | Diagnostic instrumentation used to root-cause the failures |

**Reproduce:**
```
.venv/bin/python GLADIATORS/build_squad.py     # build + validate + round-trip
.venv/bin/python GLADIATORS/run_squad_sim.py   # run 7 scenarios, write report
```