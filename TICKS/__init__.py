"""TICKS — a lightweight, deterministic, tick-based gladiator decision loop.

This package implements the "Captain Deltas" architecture described in the
brief:

  * The gladiator AI is rules + genes only. No language model anywhere.
  * Every tick: observe -> decide -> act -> write a delta.
  * Fully deterministic: a fixed seed makes combat replayable identically.
  * ALL state changes flow through the Captain Deltas interpreter; no module
    mutates ``present`` directly.

Deliverables (one file each):
  1. ``tick_loop.py``  — the tick loop (observer / decider / actor / recorder).
  2. ``memory.py``     — sliding-window memory (present / past / goal).
  3. ``thinker.py``    — 1-step thinker + authorized-transition validation.
  4. ``deltas.py``     — the Captain Deltas interpreter: delta writing + snapshots.
  5. ``test_ticks.py`` — determinism, snapshot replay, forbidden-transition
                         rejection, no-effect recording, bypass detection.

Nothing here imports the existing Warrior Road Life engine; it is a clean,
standalone module that can be run with the project venv:

    .venv/bin/python -m pytest TICKS/test_ticks.py -q
"""