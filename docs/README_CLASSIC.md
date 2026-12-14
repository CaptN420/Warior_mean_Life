# Warrior Road Life

Warrior Road Life is a local-first artificial-life and combat simulation. Warriors are persistent entities with an identity, a genetic blueprint, memory, equipment/inventory, a ΔCaptN behavior program and a history of experience.

The current implementation is a working foundation, not a finished commercial game. The implemented systems and their limits are listed below honestly.

## Core design

- **ΔCaptN.cn** is the Warrior behavior language. It runs through a bounded interpreter; Warrior programs do not execute Python or shell commands.
- **Warrior Brain** is the shared runtime path used by both arena sides and expeditions: perception → ΔCaptN decision → action → memory/experience. `RUN NEURAL_DECIDE` lets a ΔCaptN program consult the Warrior's inherited neural network.
- **Genome** stores inheritable traits, neural-network parameters, version, checksum, lineage and evolution history.
- **Memory** stores timestamped, categorized experiences.
- **Ludus** manages a collection of Warriors through expandable slots.
- **Warrior Studio (local GUI)** provides a visual character creator with real genome trait controls, a block-based behavior builder that emits ΔCaptN, server-side validation against the canonical interpreter, and direct program installation. Beginner, advanced and expert modes progressively expose controls.
- **Generation Factory** creates diverse archetype-based training populations.
- **Warrior packages** export identity, genome, memory, behavior program, equipment, inventory, statistics and provenance in an integrity-checked `.warriorpack`.
- **Expeditions** run teams of 3–5 Warriors through the same simulation and ΔCaptN pipeline, with mission rewards and persistent memories.
- **Loot and equipment** use item records, rarity, ownership and per-Warrior equipment slots; equipped weapon/armor bonuses affect combat damage.
- **World persistence** saves the active arena, Warrior states, memories, Ludus slots and training pool to `data/world.json` after state-changing API actions.

## Requirements

- Python 3.10 or newer
- NumPy
- Flask
- pytest (development only)

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Run the application

```bash
python main.py
```

Open `http://127.0.0.1:5000`.

The server binds to localhost by default. To expose it to another machine, explicitly set `WARRIOR_HOST=0.0.0.0`; do this only on a trusted network and add authentication before public deployment.

## Run the simulation without the web interface

```bash
python simulate.py
```

## Run tests and audit

```bash
pip install -r requirements-dev.txt
pytest -q TESTS
python audit.py
```

## ΔCaptN language

See [`TEMPLATES/dcaptn_language.md`](TEMPLATES/dcaptn_language.md) for syntax, instruction reference and examples.

A minimal program:

```plaintext
START:
CORE:
    SET identity = "CAPTN"
    SET survival_priority = 100
PERCEPTION:
    RUN OBSERVE
    RUN ANALYZE
STRATEGY:
    IF health_percent < 25 THEN
        RUN RETREAT
    ELSE
        IF enemy_distance <= 1 THEN
            RUN ATTACK
        ELSE
            RUN APPROACH
        END
    END
LEARN:
    RUN LEARN
JUMP PERCEPTION
```

`JUMP` yields execution and resumes at the named section on the next simulation tick. This avoids a Warrior monopolizing the process with an endless loop.

## API overview

| Route | Method | Purpose |
|---|---|---|
| `/api/status` | GET | Arena, Warriors, Ludus and training-pool status |
| `/api/run` | POST | Run one simulation tick |
| `/api/simulate` | POST | Run 1–10,000 ticks |
| `/api/evolve` | POST | Mutate the current population into a new generation |
| `/api/reset` | POST | Reset the local simulation and Ludus |
| `/api/studio/schema` | GET | Real archetype, genome-trait and command metadata for the graphical Studio |
| `/api/studio/create` | POST | Create a custom Warrior from visual creator fields and add it to the Ludus |
| `/api/studio/validate` | POST | Validate generated or hand-written ΔCaptN using the canonical interpreter |
| `/api/commands` | GET | ΔCaptN instruction reference |
| `/api/examples` | GET | Valid ΔCaptN examples |
| `/api/warriors` | GET | Ludus roster |
| `/api/warriors/<id>` | GET | Full Warrior state |
| `/api/warriors/<id>/genome` | GET | Genome data |
| `/api/warriors/<id>/memory` | GET | Memory data |
| `/api/warriors/<id>/inventory` | GET | Inventory, item records and equipment |
| `/api/warriors/<id>/equip` | POST | Equip an owned compatible item |
| `/api/warriors/<id>/unequip` | POST | Unequip a slot |
| `/api/warriors/<id>/genome` | POST | Import a genome into an existing Warrior |
| `/api/warriors/<id>/lineage` | POST | Import ancestry data |
| `/api/warriors/<id>/program` | POST | Validate and install a ΔCaptN program |
| `/api/generate` | POST | Generate a training population |
| `/api/training-pool` | GET | List generated Warriors available for adoption |
| `/api/ludus/expand` | POST | Add Ludus slots |
| `/api/ludus/adopt` | POST | Move a generated training Warrior into the Ludus |
| `/api/import` | POST | Import `.warriorpack` or supported JSON |
| `/api/export/<id>` | GET | Download `.warriorpack` (default), `.warrior`, `.genome` or `.lineage` using `?format=` |
| `/api/breed` | POST | Create a genetic descendant |
| `/api/expedition` | POST | Launch a 3–5 Warrior expedition |

## Current generation modes

- `mixed`: randomly selects among supported archetypes
- `random`: randomized archetype selection and trait variations
- `archetype`: rotates through selected archetypes
- `specialist`: creates stronger archetype signatures and more neural variation
- `adversarial`: requires `target_id` and chooses opponent archetypes against the target's weaker traits
- `evolutionary`: requires at least two `parent_ids` and creates descendants through genetic crossover and mutation

Initial archetypes: berserker, guardian, survivor, tactician, predator, scout, opportunist and adaptive.

## Data and portability

`.warriorpack` is a ZIP archive containing `manifest.json` and `warrior.json`. The manifest contains the format version and SHA-256 checksum. Import validates archive structure, size, checksum, genome integrity and format version. Clone import creates a new entity ID and records the source ID as provenance.

## Implemented vs. not yet complete

### Implemented and covered by tests

- Persistent Warrior data model and serialization
- Genome checksums, mutation, history and parent lineage
- Neural inference and mutation
- ΔCaptN parser/interpreter with bounded execution, sections, variables, conditions, branches, repeat and yield-style jump
- Shared ΔCaptN runtime for both arena sides
- Arena movement and combat actions
- Population generation
- Ludus slots and expansion
- Warrior package import/export
- Genetic crossover and descendants
- Team expeditions (3–5 Warriors)
- Inventory/equipment ownership and loot records
- Automated tests for core workflows
- Graphical Warrior Creator, visual behavior-block builder, ΔCaptN generation/validation/install, and genome trait preview

### Foundation / future work

- Expanded genome laboratory (mutation experiments, trait history, inheritance visualization) and graphical lineage tree
- Full NEAT topology evolution (the current network is a fixed-topology MLP with weight mutation, not full NEAT)
- Rich relationship learning between Warriors
- Persistent interpreter execution state across application restarts
- Native compiler/VM and self-hosting ΔCaptN toolchain (the current custom interpreter is implemented in Python; Warrior programs themselves cannot execute Python)
- Advanced pathfinding, world maps, enemy ecology and expedition events
- Dedicated gauntlet, survival-wave, team-tournament and evolutionary-tournament modes (the current training manager provides basic arena cycles)
- Full item durability degradation and richer equipment effects
- Multiplayer synchronization and online community sharing
- Authentication, permissions and signed package provenance for network sharing
- Complete in-game GUI workflows for every API operation (the new Studio covers custom creation and behavior authoring; remaining workflows still need UI)
- Beginner/advanced/expert modes are currently a progressive control reveal, not a complete guided tutorial
- Command discovery/mastery unlock progression and safe player-authored command-extension packages
- Online hybrid multiplayer, accounts, shared arena, exchange service, authentication and Cloudflare Tunnel deployment

Do not interpret a listed future-work item as already implemented. The code and tests are the source of truth.

## Repository structure

```text
CORE/           Warrior, identity, brain, genome, memory, persistence, Ludus, transfer
INTERPRETER/    Canonical ΔCaptN runtime, instruction reference, quarantined legacy tools
WORLD/          Arena, combat, physics, expeditions
EVOLUTION/      Genetic inheritance and crossover
TRAINING/       Population factory and training orchestration
EQUIPMENT/      Items, inventory, equipment and loot
UI/             Flask dashboard
TEMPLATES/      ΔCaptN language documentation and sample Warrior programs
TESTS/          Automated integration and unit tests
```


## Warrior Studio quick start

1. Start the local app with `python main.py` and open `http://127.0.0.1:5000`.
2. Open **Warrior Studio**. Choose a name and archetype. Trait sliders start at the genome defaults; only sliders you change override the archetype's generated traits.
3. Add or edit behavior blocks, then select **Compile to ΔCaptN**. The generated program is checked by the canonical interpreter before it can be installed.
4. Create the Warrior in the Ludus. Its ID is copied into the Studio target field. You can also select an existing Warrior from the Ludus to load its genome.

The visual behavior builder currently supports ordered condition/action blocks and a default action. Expert mode exposes the generated ΔCaptN text for direct editing. The Studio does not execute user-provided Python, shell commands, or arbitrary generated code.
