"""Deprecated standalone compiler retained for reference; ΔCaptN runtime uses dcaptn.py."""
import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

@dataclass
class Instruction:
    op: str
    args: List[str] = field(default_factory=list)
    block: List['Instruction'] = field(default_factory=list)
    condition: Optional[str] = None
    else_block: List['Instruction'] = field(default_factory=list)

class ScriptCompiler:
    def __init__(self):
        self.instructions = []
        self.current_block = None
        self.current_condition = None
        self.current_else = False

    def compile(self, script_path: str) -> List[Instruction]:
        with open(script_path, 'r') as f:
            lines = f.readlines()

        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            
            # Handle Headers (e.g., CORE:, LEARN:, STRATEGY:)
            if line.endswith(':'):
                continue

            # Handle Identity (WARRIOR: NAME)
            if line.startswith('WARRIOR:'):
                continue

            # Handle SET (CORE: SET KEY = VAL)
            if line.startswith('SET'):
                parts = re.split(r'[= \t]+', line.replace('SET', '').strip())
                if len(parts) >= 3:
                    self.instructions.append(Instruction(op='SET', args=[parts[0], parts[1]]))
                continue

            # Handle IF
            if line.startswith('IF'):
                cond = line.replace('IF', '').strip()
                self.current_condition = cond
                self.current_block = Instruction(op='IF', condition=cond)
                self.instructions.append(self.current_block)
                continue

            # Handle ELSE
            if line.startswith('ELSE'):
                if self.current_block and self.current_block.op == 'IF':
                    self.current_block.else_block = self.instructions[-1].block # logic simplified for now
                    self.current_block = None
                    self.current_condition = None
                continue

            # Handle RUN
            if line.startswith('RUN'):
                cmd = line.replace('RUN', '').strip()
                new_instr = Instruction(op='RUN', args=[cmd])
                if self.current_block:
                    self.current_block.block.append(new_instr)
                else:
                    self.instructions.append(new_instr)
                continue

            # Handle WAIT, STOP, REPEAT
            for op in ['WAIT', 'STOP', 'REPEAT']:
                if line.startswith(op):
                    new_instr = Instruction(op=op, args=[])
                    if self.current_block:
                        self.current_block.block.append(new_instr)
                    else:
                        self.instructions.append(new_instr)
                    break
                continue

        return self.instructions

