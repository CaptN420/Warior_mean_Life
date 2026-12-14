# ΔCaptN Runtime Ownership

`INTERPRETER/dcaptn.py` is the canonical Warrior language runtime. `INTERPRETER/command_reference.py` is the single public instruction catalogue. `INTERPRETER/__init__.py` exposes `ΔCaptNInterpreter` as the top-level `Interpreter` alias.

The older command-oriented interpreter, parser/condition/execution helpers, `INTERPRETER/commands/` classes, `INTERPRETER/legacy_engine/` package and standalone legacy compiler are retained for source compatibility and reference only. They are not used by the arena, training factory or expeditions.

Do not add a second Warrior decision engine. New Warrior behavior instructions must be implemented in the ΔCaptN runtime and listed in `command_reference.py`.
