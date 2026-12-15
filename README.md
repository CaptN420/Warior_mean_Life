# ⚔ WARRIOR ROAD LIFE
### `genome.road.life` — Autonomous Gladiator Simulation

```text
     ██╗    ██╗ █████╗ ██████╗ ██████╗ ██╗ ██████╗ ██████╗
     ██║    ██║██╔══██╗██╔══██╗██╔══██╗██║██╔═══██╗██╔══██╗
     ██║ █╗ ██║███████║██████╔╝██████╔╝██║██║   ██║██████╔╝
     ██║███╗██║██╔══██║██╔══██╗██╔══██╗██║██║   ██║██╔══██╗
     ╚███╔███╔╝██║  ██║██║  ██║██║  ██║██║╚██████╔╝██║  ██║
      ╚══╝╚══╝ ╚═╝  ╚═╝╚═╝  ╚═╝╚═╝  ╚═╝╚═╝ ╚═════╝ ╚═╝  ╚═╝

                    .       /\       .
                           /  \
                      ____/ /\ \____
                     /    /    \    \
                    /____/  /\  \____\
                         / /  \ \
                        /_/    \_\
                         W A R
                      ───────────────
                      CODE × GENOME
                      ───────────────

        ENTER THE ARENA. FORGE A GENOME.
              WRITE. FIGHT. EVOLVE.
```

An experimental gladiator simulation combining programmable warriors, genetic evolution, autonomous combat, and strategic survival in a persistent 2D world.

Inspired by **NetHack**, **Gladiator: Road to Freedom**, and **Core War**.

---

## ◈ THE CONCEPT

```text
                    ┌───────────────┐
                    │    WARRIOR    │
                    └───────┬───────┘
                            │
                ┌───────────┴───────────┐
                │                       │
          ┌─────▼─────┐           ┌─────▼─────┐
          │   CODE    │           │  GENOME   │
          ├───────────┤           ├───────────┤
          │ Strategy  │           │ Traits    │
          │ Decisions │           │ Mutations │
          │ Behavior  │           │ Inherit.  │
          └─────┬─────┘           └─────┬─────┘
                │                       │
                └───────────┬───────────┘
                            │
                     ┌──────▼──────┐
                     │    ARENA    │
                     ├─────────────┤
                     │ Combat      │
                     │ Equipment   │
                     │ Experience  │
                     └──────┬──────┘
                            │
                     ┌──────▼──────┐
                     │   LINEAGE   │
                     └─────────────┘
```

**Two independent systems. One warrior.**

| System | Responsibility |
|:---|:---|
| ΔCaptN | Warrior behavior and instructions |
| Genome | Inherited traits and mutations |
| Memory | Learned experiences |
| Lineage | Generations and history |
| Equipment | Combat capabilities and resources |
| Arena | Combat simulation and survival |

Warriors can be manually programmed, genetically developed, or built through both approaches.

---

## ◈ SYSTEMS

```text
  ┌─────────────────────────────────────────────────────┐
  │                    WARRIOR ROAD LIFE                 │
  ├──────────────────┬──────────────────────────────────┤
  │ ΔCaptN           │ Custom bounded scripting language│
  │ GENOME           │ Genetics, inheritance, mutations │
  │ ARENA            │ Combat, physics, loot, equipment  │
  │ LUDUS            │ Warrior roster and management     │
  │ STUDIO           │ Browser-based development GUI     │
  │ DISCOVERY        │ Isolated AI genome research       │
  └──────────────────┴──────────────────────────────────┘
```

### ΔCaptN — Warrior programming

A custom scripting language for defining combat behavior, conditions, loops, tactical routines, and decisions.

### Genome — Genetic architecture

Independent genetic profiles containing inheritable traits, neural parameters, mutation data, and lineage information.

### Arena — Combat simulation

Autonomous combat, equipment bonuses, tactical encounters, loot, and survival.

### Ludus — Warrior management

Create, organize, equip, import, and manage your gladiators.

### Warrior Studio — Development environment

A Flask-powered browser interface with 12 tabs for character creation, editing, scripting, and management.

---

## ◈ GENOME DISCOVERY

```text
       ┌──────────────────┐
       │    LLM PROVIDER  │
       │                  │
       │   LM Studio      │
       │   OpenRouter     │
       └────────┬─────────┘
                │
                ▼
       ┌──────────────────┐
       │ GENOME DISCOVERY │
       │                  │
       │  Research        │
       │  Generation      │
       │  Validation      │
       └────────┬─────────┘
                │
          EXPLICIT IMPORT
                │
                ▼
       ┌──────────────────┐
       │       LUDUS      │
       │    LIVE WORLD    │
       └──────────────────┘
```

An isolated AI-assisted research environment for exploring machine-generated genomes.

- OpenAI-compatible API.
- Local inference through LM Studio.
- Remote inference through OpenRouter.
- Separate sandbox and storage.
- Explicit import into the live Ludus.
- Provenance tracking.

Research remains isolated from the live game world.

---

## ◈ INSTALLATION

**Requirements**

- Linux, macOS, or Windows with Python.
- Python 3.10 or newer.
- Git.

### 1. Clone the repository

```bash
git clone https://github.com/CaptN420/Warrior_Road_Life.git

cd Warrior_Road_Life
```

### 2. Start the application

```bash
chmod +x run.sh
./run.sh
```

The launcher prepares the virtual environment, installs dependencies, and starts the server.

### 3. Open Warrior Studio

```text
http://127.0.0.1:5000
```

<text> </text>

```text
  [ BOOT SEQUENCE ]

  ┌──────────────────────────────────────┐
  │  INITIALIZING WARRIOR ROAD LIFE      │
  │                                      │
  │  [OK] Python environment             │
  │  [OK] Dependencies                    │
  │  [OK] Application server              │
  │                                      │
  │  SYSTEM READY                        │
  │  LISTENING: 127.0.0.1:5000            │
  └──────────────────────────────────────┘
```

### Manual installation

If you prefer to configure the environment yourself:

```bash
python3 -m venv .venv

.venv/bin/python -m pip install -r requirements.txt

.venv/bin/python main.py
```

---

## ◈ CONFIGURATION

Genome Discovery supports two provider options.

**Local — LM Studio**

```bash
export GENOME_DISCOVERY_LLM_PROVIDER=lmstudio
```

**Remote — OpenRouter**

```bash
export GENOME_DISCOVERY_LLM_PROVIDER=openrouter
```

Optional environment variables:

```text
GENOME_DISCOVERY_LLM_BASE_URL
GENOME_DISCOVERY_LLM_MODEL
GENOME_DISCOVERY_LLM_API_KEY
GENOME_DISCOVERY_LLM_TIMEOUT
```

If the configured LLM is unavailable, the system reports:

```text
503 llm_offline
```

Deterministic generation is an explicit alternative, never a silent fallback.

---

## ◈ TESTS

Run the test suite:

```bash
.venv/bin/python -m pytest TESTS/ -q
```

Reported baseline: **253 passing tests**.

---

## ◈ DOCUMENTATION

```text
Warrior_Road_Life/
│
├── main.py
├── run.sh
├── requirements.txt
│
├── INTERPRETER/
│   └── command_reference.py
│
├── WARRIOR_GUIDE/
│
├── docs/
│
├── TESTS/
│
└── BUILD_SUMMARY.md
```

See `BUILD_SUMMARY.md`, `docs/`, and `WARRIOR_GUIDE/` for additional documentation.

---

## ◈ INSPIRATIONS

| Project | Inspiration |
|:---|:---|
| NetHack | Procedural exploration and survival |
| Gladiator: Road to Freedom | Gladiatorial progression and combat |
| Core War | Programmable autonomous combatants |

---

## ◈ PHILOSOPHY

```text
               A WARRIOR IS MORE
               THAN ITS ATTRIBUTES.

                 CODE IS BEHAVIOR.
                 GENOME IS HERITAGE.
                 MEMORY IS EXPERIENCE.
                 SURVIVAL IS SELECTION.

             ─────────────────────────

                  WHILE ALIVE:
                      FIGHT
                      LEARN
                      EVOLVE

                 RETURN SURVIVOR.
```

Warrior Road Life is an experimental environment exploring the interaction between programmable behavior and genetic evolution.

**Write the code. Shape the genome. Enter the arena.**
