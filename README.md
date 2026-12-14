# Warrior Road Life

```
  ╔═══════════════════════════════════════════════════╗
  ║              WARRIOR  ROAD  LIFE                  ║
  ║          local-first gladiator combat sim         ║
  ╚═══════════════════════════════════════════════════╝

                          /\
                         /  \
                        /    \
                       /      \
                      /        \
                     /          \
                    /____________\
                ____|____________|____
                         |  |
                         |  |
                        _|  |_
                       |______|

        Enter the arena. Forge a genome. Write a ΔCaptN
        program. Fight, evolve and survive as a gladiator
        in a persistent 2D world.
```

## Quick start

```bash
./run.sh                 # venv + deps + server on http://127.0.0.1:5000
# or manually:
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

Open http://127.0.0.1:5000 — Warrior Studio in the browser (12 tabs).
Requires Python 3.10+, Flask, numpy. No other dependencies.

## What's inside

| system             | what it does                                              |
|--------------------|-----------------------------------------------------------|
| ΔCaptN            | bounded warrior behavior language (never Python/shell)    |
| Genome            | inheritable traits, checksums, neural params, lineage     |
| Arena             | combat physics, equipment bonuses, loot                   |
| Ludus             | expandable warrior roster                                 |
| Warrior Studio    | Flask GUI: character creator, ΔCaptN builder, imports     |
| Genome Discovery  | isolated AI research mode (below)                         |

## Genome Discovery — isolated AI research

Farms machine-produced genomes with an LLM (OpenAI-compatible protocol):
**LM Studio** (local, default) or **OpenRouter** (for players without big hardware).

- Fully isolated: own sandbox + own storage file, never touches the live world.
- LLM offline → honest `503 llm_offline`. The deterministic generator is an
  explicit option only — never a silent fallback.
- One controlled bridge back to the game: explicit import-to-ludus,
  provenance-tagged (`origin: genome_discovery`).

```bash
export GENOME_DISCOVERY_LLM_PROVIDER=lmstudio    # or openrouter
# optional overrides:
#   GENOME_DISCOVERY_LLM_BASE_URL / _MODEL / _API_KEY / _TIMEOUT
```

Discovered in the command wiki: `INTERPRETER/command_reference.py` →
`discover_research_modes()` (deliberately not a live ΔCaptN command).

## Tests

```bash
.venv/bin/python -m pytest TESTS/ -q    # 253 passing
```

## Docs

`BUILD_SUMMARY.md` · `docs/` (status, guides, changelog) · `WARRIOR_GUIDE/`