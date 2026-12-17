"""Behavioral Language 2.0 — Phase 1 language test suite.

Covers the function system (SET name: declarations, RUN/GO TO/JUMP TO),
behavioral instructions (DO/MAKE/TAKE), the conditional system (ELSE IF,
AND/OR/NOT), recursion guards, and validate_structure recognition of the new
syntax. Every assertion reflects verified interpreter behavior; nothing is a
placeholder.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from INTERPRETER.dcaptn import ΔCaptNInterpreter
from INTERPRETER.command_reference import COMMANDS, BEHAVIORAL_SYNTAX


def _engine():
    return ΔCaptNInterpreter()


# ---------------------------------------------------------------- functions

def test_function_declaration_and_run_call_return():
    """RUN <function> calls it and returns to the caller (call + return)."""
    e = _engine()
    r = e.execute("""START:
SET greet:
    DO ATTACK
    SET x = 1
RUN greet
SET after = 2
""")
    assert r.success, r.error
    assert e.context.variables["ACTION"] == "attack"
    assert e.context.variables["x"] == 1
    assert e.context.variables["after"] == 2  # caller resumed after the call


def test_function_body_is_not_executed_inline():
    """A declaration's body must not run during normal program flow."""
    e = _engine()
    r = e.execute("""START:
SET helper:
    SET leaked = 99
SET main_var = 5
""")
    assert r.success, r.error
    assert "leaked" not in e.context.variables
    assert e.context.variables["main_var"] == 5


def test_function_names_are_case_insensitive():
    e = _engine()
    r = e.execute("""START:
SET Guard:
    DO BLOCK
RUN guard
""")
    assert r.success, r.error
    assert e.context.variables["ACTION"] == "block"


def test_nested_function_calls():
    e = _engine()
    r = e.execute("""START:
SET inner:
    SET depth = 2
SET outer:
    RUN inner
    SET depth = 1
RUN outer
""")
    assert r.success, r.error
    assert e.context.variables["depth"] == 1  # outer's line ran after inner returned


def test_go_to_transfers_without_return():
    """GO TO enters the body on the next tick and stops at the body end."""
    prog = "START:\nSET berserk:\n    DO ATTACK\nGO TO berserk\n"
    e = _engine()
    r1 = e.execute(prog, {})
    assert r1.success, r1.error
    assert r1.data["resume_label"] == "fn:BERSERK"
    r2 = e.execute(prog, {})  # next tick resumes into the body
    assert r2.success, r2.error
    assert e.context.variables["ACTION"] == "attack"


def test_jump_to_transfers_and_clears_call_stack():
    prog = "START:\nSET finisher:\n    DO DODGE\nJUMP TO finisher\n"
    e = _engine()
    r1 = e.execute(prog, {})
    assert r1.success, r1.error
    assert r1.data["resume_label"] == "fn:FINISHER"
    assert e._call_stack == []  # stack cleared to avoid corruption
    r2 = e.execute(prog, {})
    assert r2.success, r2.error
    assert e.context.variables["ACTION"] == "dodge"


def test_run_recursion_is_guarded():
    e = _engine()
    r = e.execute("START:\nSET loop:\n    RUN loop\nRUN loop\n")
    assert not r.success
    assert "Uncontrolled recursion" in (r.error or "")


def test_undefined_function_reference_fails():
    e = _engine()
    r = e.execute("START:\nRUN ghost\n")
    assert not r.success
    assert "GHOST" in (r.error or "").upper()


def test_duplicate_function_declaration_is_rejected():
    e = _engine()
    r = e.execute("START:\nSET a:\n    DO ATTACK\nSET a:\n    DO DODGE\n")
    assert not r.success
    assert "Duplicate function" in (r.error or "")


def test_empty_function_body_is_rejected():
    e = _engine()
    r = e.execute("START:\nSET empty:\n")
    assert not r.success
    assert "empty body" in (r.error or "")


def test_reserved_function_name_is_rejected():
    e = _engine()
    r = e.execute("START:\nSET RUN:\n    DO ATTACK\n")
    assert not r.success
    assert "reserved" in (r.error or "")


def test_function_name_colliding_with_operation_is_rejected():
    e = _engine()
    op = sorted(e._ops)[0]  # a real registered operation
    r = e.execute(f"START:\nSET {op}:\n    DO ATTACK\n")
    assert not r.success
    assert "collides" in (r.error or "")


# ------------------------------------------------------- behavioral actions

def test_do_action_valid_and_unknown():
    e = _engine()
    r = e.execute("START:\nDO ATTACK\n")
    assert r.success, r.error
    assert e.context.variables["ACTION"] == "attack"

    e = _engine()
    r = e.execute("START:\nDO FLY\n")
    assert not r.success  # ambiguous/unknown action must not silently succeed
    assert "Unknown DO action" in (r.error or "")


def test_make_creates_strategy_and_rejects_data():
    e = _engine()
    r = e.execute("START:\nMAKE flank_strategy\n")
    assert r.success, r.error
    assert "flank_strategy" in e.context.variables["_STRATEGIES"]

    # MAKE DATA now belongs to the knowledge system: it requires FROM <subject>.
    e = _engine()
    r = e.execute("START:\nMAKE DATA profile\n")
    assert not r.success
    assert "FROM <subject>" in (r.error or "")

    # MAKE DATA FROM <subject> without prior observations is also rejected.
    e = _engine()
    r = e.execute("START:\nMAKE DATA FROM enemy\n")
    assert not r.success
    assert "no observations" in (r.error or "")


def test_take_value_and_resource_are_distinct():
    e = _engine()
    r = e.execute("START:\nSET hp = 42\nTAKE hp\n")
    assert r.success, r.error
    assert e.context.variables["TAKE_RESULT"] == 42

    e = _engine()
    r = e.execute("START:\nTAKE loot\n")
    assert r.success, r.error
    kinds = [h.get("kind") for h in e.context.history if h.get("instruction") == "TAKE"]
    assert "resource" in kinds


# ---------------------------------------------------------- conditional flow

def test_else_if_runs_only_first_true_branch():
    e = _engine()
    r = e.execute("""START:
IF hp > 50
    SET branch = high
ELSE IF hp > 20
    SET branch = mid
ELSE
    SET branch = low
END
""", {"hp": 10})
    assert r.success, r.error
    assert e.context.variables["branch"] == "low"

    e = _engine()
    r = e.execute("""START:
IF hp > 50
    SET branch = high
ELSE IF hp > 20
    SET branch = mid
ELSE
    SET branch = low
END
""", {"hp": 30})
    assert r.success, r.error
    assert e.context.variables["branch"] == "mid"


def test_and_or_not_in_conditions():
    e = _engine()
    r = e.execute("START:\nIF enemy_near AND health_low\n    SET b = both\nEND\n",
                  {"enemy_near": True, "health_low": True})
    assert r.success, r.error
    assert e.context.variables["b"] == "both"

    e = _engine()
    r = e.execute("START:\nIF enemy_near OR health_low\n    SET b = either\nEND\n",
                  {"enemy_near": False, "health_low": True})
    assert r.success, r.error
    assert e.context.variables["b"] == "either"

    e = _engine()
    r = e.execute("START:\nIF NOT enemy_near\n    SET b = safe\nEND\n", {"enemy_near": False})
    assert r.success, r.error
    assert e.context.variables["b"] == "safe"


# ------------------------------------------------------ validate_structure

def test_validate_structure_recognizes_behavioral_syntax():
    e = _engine()
    report = e.validate_structure("""START:
SET berserk:
    DO ATTACK
SET retreat_path:
    RUN berserk
IF enemy_near
    DO BLOCK
ELSE IF health_low
    RUN retreat_path
ELSE
    MAKE flank
END
TAKE loot
GO TO berserk
JUMP TO retreat_path
""")
    assert report["valid"], [i for i in report["issues"] if i["severity"] == "error"]


def test_validate_structure_detects_undefined_functions():
    e = _engine()
    for code in ("START:\nGO TO ghost\n", "START:\nJUMP TO ghost\n", "START:\nRUN ghost\n"):
        report = e.validate_structure(code)
        assert not report["valid"]
        assert any(i["severity"] == "error" for i in report["issues"])


def test_validate_structure_detects_bad_do_action():
    e = _engine()
    report = e.validate_structure("START:\nDO FLY\n")
    assert not report["valid"]
    assert any("Unknown DO action" in i["issue"] for i in report["issues"])


def test_validate_structure_still_flags_missing_end_and_unknown_run():
    e = _engine()
    report = e.validate_structure("START:\nIF HEALTH_LOW THEN\n    RUN RETREAT\n")
    assert not report["valid"]
    assert any(i["severity"] == "error" for i in report["issues"])

    report = e.validate_structure("START:\n    RUN FAKE_COMMAND\n")
    assert not report["valid"]


# ------------------------------------------------ reference / registry parity

def test_behavioral_syntax_is_documented():
    assert "GO TO" in BEHAVIORAL_SYNTAX
    assert "JUMP TO" in BEHAVIORAL_SYNTAX
    assert "FUNCTION DECLARATION" in BEHAVIORAL_SYNTAX
    assert "DO" in BEHAVIORAL_SYNTAX
    assert "MAKE" in BEHAVIORAL_SYNTAX
    assert "TAKE" in BEHAVIORAL_SYNTAX
    assert "ELSE IF" in BEHAVIORAL_SYNTAX


def test_command_registry_parity_is_preserved():
    """New behavioral keywords stay OUT of COMMANDS so registry parity holds."""
    syntax = {"START", "SET", "RUN", "CHECK", "IF", "ELSE", "END", "REPEAT", "JUMP"}
    assert set(COMMANDS) - syntax == set(ΔCaptNInterpreter()._ops)
    # behavioral instructions are documented separately, not in COMMANDS
    for kw in ("GO TO", "JUMP TO", "DO", "MAKE", "TAKE", "ELSE IF"):
        assert kw not in COMMANDS