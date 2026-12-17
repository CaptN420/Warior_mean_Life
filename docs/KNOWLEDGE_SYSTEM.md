# Knowledge System — Behavioral Language 2.0 (Phase 7)

Date: 2026-12-17. Additive and modular. No existing system was removed or replaced;
the user save format is unchanged (knowledge rides on the existing
`Warrior.permanent_knowledge` and `Genome.genetic_knowledge` fields).

The knowledge subsystem gives ΔCaptN warriors structured, persistent, and
inheritable knowledge. It is deterministic and stdlib-only
(`CORE/knowledge/knowledge.py`), and it is wired into the interpreter
(`INTERPRETER/dcaptn.py`) as first-class instructions.

---

## Storage layers

Three independent layers, each with a distinct lifecycle:

| Layer | Lifetime | Mirrored to | Notes |
|-------|----------|-------------|-------|
| **TEMP** | transient (current execution/combat) | nothing (memory only) | scoped, replaceable, TTL `DEFAULT_TEMP_TTL`, capacity `MAX_TEMP_RECORDS`, expired/oldest evicted |
| **PERMANENT** | survives combat + restarts | `Warrior.permanent_knowledge` | provenance/confidence/timestamps/validation; updated when new evidence contradicts old |
| **GENE** | validated, inheritable | `Genome.genetic_knowledge` | **never** produced automatically; conversion needs explicit validation + confidence gate; checksum re-sealed on every change |

## DataRecord schema

Every record carries full provenance (`CORE/knowledge/knowledge.py`):

- `name`, `record_id` (unique UUID hex), `data_type`, `subject`, `value`, `source`
- `created_at`, `updated_at`, `confidence`, `validation_status`
  (`unvalidated` / `validated` / `conflicted`), `layer`, `expiration` (TEMP TTL),
  `observations` (list of collected bundles)

`to_dict()` / `from_dict()` round-trip; partial/legacy records load with defaults,
unknown keys ignored, and `name` falls back to `subject` when absent.

## The 11 data instructions

Handled by the interpreter dispatch (documented in
`INTERPRETER/command_reference.py` → `BEHAVIORAL_SYNTAX`):

1. `OBSERVE subject:` — collect an observation bundle (indented `CHECK` lines).
2. `OBSERVE subject LOOP:` — repeat collection up to `OBSERVE_LOOP_MAX` times so
   repeated findings raise confidence.
3. `MAKE DATA FROM subject` — build a `DataRecord` from the subject's bundle;
   requires a prior `OBSERVE` block.
4. `STORE TEMP name` — commit the pending record to the transient layer.
5. `STORE PERMANENT name` — commit to the persistent layer (syncs the warrior).
6. `STORE GENE name` — commit to the genetic layer (requires validation + confidence).
7. `USE DATA name` — load a record into variables so its fields are readable.
8. `CHECK DATA name[.field]` — test record existence / field truthiness
   (sets `CHECK_RESULT`, `DATA_CHECK_VALUE`).
9. `UPDATE DATA name [field=value ...]` — update fields (contradiction resolution);
   each update re-confirms and raises confidence (bounded at 1.0).
10. `FORGET DATA name [layer]` — remove a record, optionally layer-scoped.
11. `COMPARE DATA a b` — compare two records or a record and a literal
    (sets `DATA_COMPARE_RESULT`, `DATA_COMPARE_EQUAL`).

Plus `VALIDATE DATA name` — mark a record validated (the prerequisite for GENE).

## Learning pipeline

```
OBSERVE (bundle)  ->  MAKE DATA FROM  ->  STORE TEMP|PERMANENT|GENE
```

- An **observation is a learning event, never automatically stored knowledge.**
  `KnowledgeStore.record_learning_event` keeps events distinct from records
  (`converted=False`).
- Confidence starts at `BASE_CONFIDENCE` and grows by `CONFIDENCE_STEP` per
  repeated confirmation (OBSERVE LOOP, UPDATE DATA), bounded at 1.0.

## Knowledge → genome conversion gate

GENE is **never** produced automatically. `STORE GENE` requires, in order:

1. The record is explicitly `VALIDATE DATA`-marked (`validation_status == validated`).
2. `confidence >= MIN_GENE_CONFIDENCE` (0.7).

On success the record is written through the existing genome system and
`Genome.record_evolution(...)` re-seals the checksum, so `genome.validate()`
keeps passing and `genome.mutate(...)` carries `genetic_knowledge` forward.

## Memory bounds (no unbounded growth)

- `MAX_TEMP_RECORDS = 64` (expired first, then oldest-created evicted).
- `MAX_PERMANENT_RECORDS = 256` (lowest-confidence evicted).
- `DEFAULT_TEMP_TTL = 300.0` seconds.
- `OBSERVE_LOOP_MAX = 5` iterations.
- Learning-event buffer capped at 200.

## Tests

`TESTS/test_knowledge_system.py` — 17 areas: DataRecord schema/defaults,
round-trip + legacy load, `get_field`, TEMP transience, TEMP capacity/expiry,
PERMANENT sync, GENE sync + checksum re-seal, GENE validation gate, GENE
confidence gate, OBSERVE bundle, bounded OBSERVE LOOP, MAKE DATA requirements,
USE DATA, CHECK DATA, UPDATE DATA contradiction, FORGET DATA, and the
persistence round-trip with learning-event separation.