"""
Interpreter Engine: Executes compiled instructions for a Warrior.
"""
import time
import logging
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from .script_compiler import ScriptCompiler, Instruction

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

@dataclass
class ExecutionState:
    warrior_id: str
    variables: Dict[str, Any]
    history: List[str]
    is_paused: bool = False
    execution_limit: int = 1000
    current_step: int = 0

class WarriorInterpreter:
    def __init__(self, debug: bool = True):
        self.debug = debug
        self.state = None
        self.instructions: List[Instruction] = []
        self.registry = {
            "ATTACK": lambda ctx: {"msg": "Attacking target", "success": True},
            "BLOCK": lambda ctx: {"msg": "Blocking", "success": True},
            "DODGE": lambda ctx: {"msg": "Dodging", "success": True},
            "DEFEND": lambda ctx: {"msg": "Defending", "success": True},
            "COUNTER": lambda ctx: {"msg": "Countering", "success": True},
            "TRAP": lambda ctx: {"msg": "Trapping", "success": True},
            "MOVE": lambda ctx: {"msg": "Moving", "success": True},
            "PLACE": lambda ctx: {"msg": "Placing", "success": True},
            "EXPLORE": lambda ctx: {"msg": "Exploring", "success": True},
            "ESCAPE": lambda ctx: {"msg": "Escaping", "success": True},
            "RETREAT": lambda ctx: {"msg": "Retreating", "success": True},
            "SCAN": lambda ctx: {"msg": "Scanning", "success": True},
            "OBSERVE": lambda ctx: {"msg": "Observing", "success": True},
            "ANALYZE": lambda ctx: {"msg": "Analyzing", "success": True},
            "LEARN": lambda ctx: {"msg": "Learning", "success": True},
            "REMEMBER": lambda ctx: {"msg": "Remembering", "success": True},
            "FORGET": lambda ctx: {"msg": "Forgetting", "success": True},
            "ADAPT": lambda ctx: {"msg": "Adapting", "success": True},
            "EQUIP": lambda ctx: {"msg": "Equipping", "success": True},
            "UNEQUIP": lambda ctx: {"msg": "Unequipping", "success": True},
            "PICKUP": lambda ctx: {"msg": "Picking up", "success": True},
            "DROP": lambda ctx: {"msg": "Dropping", "success": True},
            "USE": lambda ctx: {"msg": "Using", "success": True},
            "CAST": lambda ctx: {"msg": "Casting", "success": True},
            "CHANNEL": lambda ctx: {"msg": "Channeling", "success": True},
            "RESIST": lambda ctx: {"msg": "Resisting", "success": True},
        }

    def load_script(self, path: str, warrior_id: str):
        compiler = ScriptCompiler()
        self.instructions = compiler.compile(path)
        self.state = ExecutionState(
            warrior_id=warrior_id,
            variables={},
            history=[],
            execution_limit=500
        )
        logger.info(f"Loaded script {path} for {warrior_id}")

    def _evaluate_condition(self, condition: str) -> bool:
        # Simple mock of environment conditions
        mock_env = {
            "ENEMY_NEAR": True,
            "UNDER_ATTACK": False,
            "HEALTH_LOW": False,
            "EMPTY": True
        }
        return mock_env.get(condition, False)

    def run(self):
        if not self.instructions:
            return

        for i in range(min(len(self.instructions), self.state.execution_limit)):
            instr = self.instructions[i]
            
            if self.debug:
                print(f"--- Step {i} ---")
                print(f"Command: {instr.op} | Args: {instr.args}")
                if instr.condition:
                    print(f"Condition: {instr.condition}")

            if instr.op == 'SET':
                key, val = instr.args[0], instr.args[1]
                self.state.variables[key] = int(val)
                print(f"Set {key} = {val}")

            elif instr.op == 'RUN':
                cmd = instr.args[0]
                if cmd in self.registry:
                    result = self.registry[cmd](self.state.variables)
                    print(f"Result: {result['msg']}")
                    self.state.history.append(cmd)
                else:
                    print(f"Error: Unknown command {cmd}")

            elif instr.op == 'WAIT':
                print("Waiting...")
                time.sleep(0.1)

            elif instr.op == 'STOP':
                print("Stopping execution.")
                break
            
            elif instr.op == 'IF':
                if not self._evaluate_condition(instr.condition):
                    print(f"Condition {instr.condition} failed. Skipping block.")
                    continue
                else:
                    print(f"Condition {instr.condition} passed.")
                    for sub_instr in instr.block:
                        if sub_instr.op == 'RUN':
                            res = self.registry[sub_instr.args[0]](self.state.variables)
                            print(f"Block Result: {res['msg']}")

        print("Execution Finished.")

if __name__ == "__main__":
    # Simple test runner
    interpreter = WarriorInterpreter(debug=True)
    interpreter.load_script("/home/captn/Documents/Hermes_Home/Learn_or_DIE/Warrior_Road_Life/INTERPRETER/script/sample_behavior.warrior", "CAPTN_001")
    interpreter.run()
