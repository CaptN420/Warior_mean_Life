"""Public ΔCaptN language API. The legacy text-command interpreter remains internal."""
from .dcaptn import ΔCaptNInterpreter, ΔCaptNResult, ΔCaptNContext

# Backward-compatible top-level name now points to the native ΔCaptN interpreter.
Interpreter = ΔCaptNInterpreter
__all__ = ["ΔCaptNInterpreter", "ΔCaptNResult", "ΔCaptNContext", "Interpreter"]
