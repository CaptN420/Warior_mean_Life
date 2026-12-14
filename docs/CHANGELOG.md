# Warrior Road Life — Changelog & Delivery Notes

Date: 2026-12-12. Changes are **additive and modular**; no existing working system was removed or replaced. The user save was never overwritten.

---

## Bugs fixed / gaps closed

1. **No shared storage** → added `CORE/vault.py` (`SharedVault`) + Simulation `vault_store/vault_withdraw/vault_transfer` + `/api/vault*`. Atomic; no duplication, no loss, no negative quantities.
2. **No warrior deletion** → added `DELETE /api/warriors/<id>` with a mandatory `confirm` token and explicit item disposal (`vault`/`world`/`destroy`). Removes from Ludus, training pool and simulation; preserves a lineage deletion log; spares unrelated warriors.
3. **No dead-warrior management** → added `GET /api/dead-warriors` + UI tab. Shows death facts, last equipment, preserved genome/lineage, explicit delete. Death is kept distinct from permanent deletion.
4. **No recruitment** → added `POST /api/recruit` + UI panel. Unique UUID identity + starting genome/archetype.
5. **No cause-of-death attribution** → `CombatEngine._record_death` records killer id/name, method (ATTACK/MAGIC), turn, damage, critical on the victim (both ATTACK and MAGIC kill paths).
6. **Equipment could silently reach an ally on death** → verified and locked down: `LootSystem.handle_death` drops to `WORLD`, never to an ally; regression test `test_death_does_not_give_equipment_to_an_ally` enforces it.
7. **Vault not persisted / save format rigid** → `WorldStateStore.save` persists `vault` + `deleted_warriors`; `load()` stays backward-compatible (3-tuple); `load_full()` added; legacy saves load with an empty vault.
8. **No warrior editor / ID copy in UI** → added the Warrior Editor modal (identity, ΔCaptN code editor with validate/install, genome, inventory/equipment with vault store, statistics, memory, danger-zone delete) and copy-to-clipboard ID buttons on every roster entry.

## Features implemented

- Shared Ludus Vault (store / withdraw / transfer / search / filter / sort).
- Warrior lifecycle: recruitment, confirmed deletion, dead-warrior management.
- Death-cause tracking in combat.
- Backward-compatible world-state persistence of vault + deletion log.
- Unified Warrior Studio editor + ID copy buttons.
- New REST endpoints: `DELETE /api/warriors/<id>`, `GET /api/dead-warriors`, `POST /api/recruit`, `GET /api/vault`, `POST /api/vault/store`, `POST /api/vault/withdraw`, `POST /api/vault/transfer`, `GET /api/warriors/<id>/editor`.
- UI tabs: **Shared Vault**, **Dead Warriors**; Recruitment panel in Ludus.
- 15 new regression tests (`TESTS/test_lifecycle_vault.py`) → suite now **51 passing**.

## Files added / changed

- **Added:** `CORE/vault.py`, `TESTS/test_lifecycle_vault.py`, `docs/AUDIT_REPORT.md`, `docs/TEST_REPORT.md`, `docs/CHANGELOG.md`.
- **Changed:** `simulate.py` (vault + delete + dead-list methods), `WORLD/arena/combat_engine.py` (`_record_death`), `CORE/persistence/world_state.py` (vault/deletion-log persistence), `main.py` (globals + 8 endpoints), `UI/templates/index.html` (tabs, editor modal, vault/dead UI, JS).

## Remaining limitations

- Automated suite is **51 tests**, not 100. Expanding automated coverage toward the 100-case matrix is the main remaining item.
- UI is a single vanilla-JS page; the editor is a modal, not a routed view; code editing has no syntax highlighting.
- Recruitment is free (the project has no economy/currency system).
- Deletion is permanent; the deletion log keeps lineage metadata only, not the warrior object (no undo).
- Still local-first with no auth/online boundary — do not expose publicly until that is implemented.

---

## Installation (Pop!_OS 22.04)

The project already ships a working `.venv` (Python 3.14.9, flask + numpy). To recreate it from scratch:

```bash
cd Warrior_Road_Life
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
# dev/test extras (optional):
python -m pip install -r requirements-dev.txt
```

## Launch (Pop!_OS)

```bash
cd Warrior_Road_Life
./run.sh                 # creates/uses .venv, installs deps, runs main.py
# or manually:
source .venv/bin/activate
python main.py
```

Then open `http://127.0.0.1:5000` (or set `WARRIOR_PORT`). The server binds to `127.0.0.1` only.

## Verify

```bash
source .venv/bin/activate
python -m pytest -q TESTS     # expect 51 passed
python audit.py               # expect 7/7
python -m compileall -q CORE WORLD EQUIPMENT EVOLUTION TRAINING INTERPRETER main.py simulate.py
```

## Backup / restore

- Original backup: `../Warrior_Road_Life_BACKUP_20261212_065146/` (includes `data/world.json`).
- To restore the pre-change save: `cp ../Warrior_Road_Life_BACKUP_20261212_065146/Warrior_Road_Life/data/world.json data/world.json`.