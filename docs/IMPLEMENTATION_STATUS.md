# Implementation status — December 2026

## Implemented in this build

- Existing persistent Warrior, genome, neural brain, memory, Ludus, combat, expeditions, equipment, package import/export and evolution systems retained.
- Warrior Studio tab with graphical character creation and real genome trait sliders.
- Trait metadata sourced from the engine rather than duplicated in the browser.
- Visual ordered behavior blocks that generate ΔCaptN source.
- Server-side ΔCaptN validation and program installation using the canonical interpreter.
- Beginner/advanced/expert progressive controls.
- Derived condition aliases, including `HEALTH_CRITICAL`; uppercase derived health is authoritative over stale lowercase observations.
- **Knowledge system (Phase 7, 2026-12-17):** structured `DataRecord` + `KnowledgeStore` with TEMP / PERMANENT / GENE layers (`CORE/knowledge/`), wired into ΔCaptN as 11 data instructions plus `OBSERVE`/`OBSERVE LOOP` and `VALIDATE DATA`. PERMANENT persists on `Warrior.permanent_knowledge`; GENE is validated inheritable knowledge written through the genome with the checksum re-sealed. GENE is never produced automatically (explicit validation + confidence gate). Spec: `docs/KNOWLEDGE_SYSTEM.md`; tests: `TESTS/test_knowledge_system.py` (17 areas).
- Regression coverage for the health condition and Studio API (the API test is skipped in environments where Flask is not installed; Flask is declared in `requirements.txt`).

## Not implemented — do not deploy as if these exist

- Full drag-and-drop node canvas with branches, reusable subgraphs and graph persistence.
- Genome mutation workbench, discovery tree, graphical lineage/family tree and side-by-side generation comparison.
- Discovery/mastery unlock states and persistent command provenance.
- Player-generated command definitions/compositions and their versioned safe runtime registry.
- Player accounts, private online Ludus storage, shared Arena matchmaking, network Warrior exchange, synchronization and moderation.
- Cloudflare Tunnel deployment configuration, authentication/authorization, rate limiting, isolated arena workers and signed online packages.

The current app remains local-first and binds to `127.0.0.1` by default. Do not expose it publicly until the online security boundary is implemented.
