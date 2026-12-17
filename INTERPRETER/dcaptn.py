"""ΔCaptN: bounded, deterministic interpreter for Warrior behavior programs.

Supported syntax includes section labels (CORE:, PERCEPTION:, STRATEGY:), SET,
RUN, CHECK, IF/THEN/ELSE/END, legacy indented IF blocks, and JUMP label.
Imported programs execute only these registered operations; Python/eval/shell are
never exposed to Warrior code.
"""
from __future__ import annotations
import ast
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Optional
from CORE.memory.memory import MemoryType
from CORE.infection import (active_infections, has_transmissible_infection,
                            stage_label, SYMPTOMS)
from CORE.genome_evolution import GenomeEvolution, EVOLUTION_MODES, MUTATION_PRIORITIES
from CORE import spells as _spells
# Phase 7: structured data & knowledge system (TEMP / PERMANENT / GENE).
from CORE.knowledge import (DataRecord, KnowledgeStore, TEMP, PERMANENT, GENE,
                            VALIDATED, UNVALIDATED, OBSERVE_LOOP_MAX,
                            BASE_CONFIDENCE, CONFIDENCE_STEP, MIN_GENE_CONFIDENCE)

logger = logging.getLogger(__name__)

@dataclass
class ΔCaptNContext:
    variables: Dict[str, Any] = field(default_factory=dict)
    memory: Dict[str, Any] = field(default_factory=dict)
    history: list[dict] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    running: bool = True
    observations: Dict[str, Any] = field(default_factory=dict)

@dataclass
class ΔCaptNResult:
    success: bool
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

class ΔCaptNInterpreter:
    VERSION = "1.0"
    MAX_INSTRUCTIONS = 500
    # Wall-clock execution timeout in seconds. None keeps execution deterministic
    # (the default); a number adds a hard safety stop against runaway programs.
    EXECUTION_TIMEOUT_SECONDS: float | None = None
    # Hard ceiling on the detailed execution log so it cannot grow without bound.
    MAX_LOG_ENTRIES = 200
    ACTION_ALIASES = {
        "ATTACK": "attack", "EXECUTE_ATTACK": "attack", "BLOCK": "block",
        "DEFEND": "block", "EXECUTE_DEFENSE": "block", "DODGE": "dodge",
        "MAGIC": "magic", "RETREAT": "retreat", "SURVIVE": "retreat",
        "APPROACH": "approach", "EXPLORE": "explore", "CONTINUE_EXPLORATION": "explore",
        "REST": "rest", "RECOVER": "rest", "COUNTER": "attack",
        "MOVE_UP": "move_up", "MOVE_DOWN": "move_down", "MOVE_LEFT": "move_left",
        "MOVE_RIGHT": "move_right", "EXPLORE": "explore", "OBSERVE": "observe",
    }
    SECTIONS = {"CORE", "MEMORY", "LEARN", "STRATEGY", "PERCEPTION", "ANALYSIS",
                "COMBAT", "TEAM", "EXPEDITION", "GENETICS", "EVOLUTION", "SURVIVAL",
                "IDENTITY", "SAVE", "LOOP", "TRAINING", "RAID", "EXTRACTION", "LOOT"}
    # Loot valuation model used by EVALUATE_LOOT_VALUE (rarity -> base value).
    # "Unknown" is a valid category for un-inspected containers.
    LOOT_BASE_VALUE = {"Common": 5.0, "Uncommon": 12.0, "Rare": 30.0, "Epic": 75.0,
                       "Legendary": 200.0, "Unknown": 3.0}
    # Default carry capacity (item count) used by loot evaluation.
    MAX_INVENTORY_ITEMS = 20

    def __init__(self, warrior=None, max_instructions: int | None = None,
                 squad=None, combat_view=None):
        self.warrior = warrior
        # Optional raid context. Duck-typed (Squad / CombatView from CORE.squad)
        # so the interpreter stays decoupled and there are no circular imports.
        self.squad = squad
        self.combat_view = combat_view
        self.context = ΔCaptNContext()
        self.max_instructions = max_instructions or self.MAX_INSTRUCTIONS
        self._resume_label: str | None = None
        self._labels: dict[str, int] = {}
        self._ops = self._build_operations()
        self.execution_log: list[dict] = []
        self._started_at: float | None = None
        # --- Behavioral Language 2.0 (Phase 1): functions, control flow, actions ---
        # Function declarations registered by `SET name:` + indented body. Bodies are
        # stored with indent normalized relative to the declaration so they can run as
        # standalone blocks. Definition lines are skipped by the main execution loop.
        self._functions: dict[str, dict] = {}
        self._function_lines: set[int] = set()
        # Call stack for RUN/GO TO/JUMP TO. Bounded to prevent uncontrolled recursion.
        self._call_stack: list[str] = []
        self.MAX_CALL_DEPTH = 32          # absolute nested-call ceiling
        self.MAX_RECURSION = 8            # repeated calls of a single function
        self._no_rescan = False           # nested calls reuse the parent registry
        self._goto_body_end: int | None = None  # GO TO/JUMP TO inline-body stop index
        # --- Behavioral Language 2.0 (Phase 7): structured data & knowledge ---
        # KnowledgeStore bridges the interpreter to the warrior's persistent
        # fields (permanent_knowledge / genetic_knowledge). Observation bundles
        # hold the structured findings collected by OBSERVE blocks; _pending_data
        # holds the record built by MAKE DATA awaiting a STORE decision.
        self.knowledge = KnowledgeStore(warrior=warrior)
        self._observation_bundles: dict[str, list] = {}
        self._pending_data: dict[str, DataRecord] = {}

    def _build_operations(self):
        return {
            "OBSERVE": self._observe, "SCAN_ENVIRONMENT": self._observe,
            "NEURAL_DECIDE": self._neural_decide,
            "ANALYZE": self._analyze, "ANALYZE_OPPONENT": self._analyze,
            "ANALYZE_BEHAVIOR": self._analyze, "ANALYZE_MOVEMENT": self._analyze,
            "ANALYZE_ATTACK_PATTERNS": self._analyze, "ANALYZE_WEAKNESSES": self._analyze,
            "PREDICT_NEXT_ACTION": self._predict, "LEARN": self._learn,
            "REVIEW_MEMORY": self._review_memory, "CONSOLIDATE_MEMORY": self._review_memory,
            "IDENTIFY_IMPROVEMENTS": self._identify_improvements,
            "IDENTIFY_PATTERNS": self._identify_improvements, "STORE_PATTERN": self._store_pattern,
            "SAVE_EXPERIENCE": self._save_experience, "STORE_MEMORY": self._save_experience,
            "EXECUTE_ATTACK": self._set_action, "ATTACK": self._set_action, "COUNTER": self._set_action,
            "EXECUTE_DEFENSE": self._set_action, "BLOCK": self._set_action, "APPROACH": self._set_action, "EXPLORE": self._set_action, "CONTINUE_EXPLORATION": self._set_action,
            "DEFEND": self._set_action, "DODGE": self._set_action, "MAGIC": self._set_action,
            "RETREAT": self._set_action, "SURVIVE": self._set_action,
            "SEEK_SAFETY": self._set_action, "SEEK_SAFE_POSITION": self._set_action,
            "EMERGENCY_SURVIVAL": self._set_action,
            "MOVE_UP": self._set_action, "MOVE_DOWN": self._set_action,
            "MOVE_LEFT": self._set_action, "MOVE_RIGHT": self._set_action,
            "EVALUATE_HEALTH": self._evaluate_health, "CHECK_HEALTH": self._evaluate_health,
            "EVALUATE_STAMINA": self._evaluate_stamina, "CHECK_STAMINA": self._evaluate_stamina,
            "EVALUATE_DISTANCE": self._evaluate_distance, "EVALUATE_POSITION": self._evaluate_position,
            "EVALUATE_EXPERIENCE": self._identify_improvements,
            "EVALUATE_STRATEGY": self._identify_improvements,
            "RECORD_COMBAT_RESULT": self._save_experience,
            "RECORD_EVOLUTION": self._record_evolution,
            "SELF_ANALYZE": self._identify_improvements,
            "INSPECT_GENOME": self._inspect_genome,
            "ANALYZE_GENETIC_TRAITS": self._inspect_genome,
            "PRESERVE_LINEAGE": self._inspect_genome,
            "VERIFY_IDENTITY": self._verify_identity,
            "VERIFY_GENOME": self._verify_genome,
            "VERIFY_LINEAGE": self._verify_identity,
            "HALT_EXECUTION": self._halt,
            "CHECK_OPPONENT_LOOP": self._observe,
            "DETECT_THREATS": self._detect_threats,
            "DETECT_ALLIES": self._detect_allies,
            "IDENTIFY_ALLIES": self._detect_allies,
            "EVALUATE_TEAM_STATUS": self._detect_allies,
            "PRIORITIZE_TEAM_SURVIVAL": self._team_survival,
            "EVALUATE_COORDINATION": self._detect_allies,
            "DETECT_RESOURCES": self._detect_resources,
            "SCAN_TERRITORY": self._observe, "MAP_ENVIRONMENT": self._observe,
            "IDENTIFY_RESOURCES": self._detect_resources, "DETECT_DANGERS": self._detect_threats,
            "EVALUATE_LOOT": self._detect_resources, "EVALUATE_RISK": self._detect_threats,
            "EVALUATE_RETREAT": self._evaluate_distance,
            "CONTINUE_EXPLORATION": self._set_action, "RECORD_DISCOVERY": self._save_experience,
            "CHECK_INVENTORY": self._check_inventory, "CHECK_EQUIPMENT": self._check_equipment,
            "EVALUATE_EQUIPMENT_REPLACEMENT": self._check_equipment,
            "SAVE_STRATEGY": self._save_experience, "SAVE_GENOME": self._inspect_genome,
            "SAVE_HISTORY": self._save_experience, "UPDATE_KNOWLEDGE": self._learn,
            "SELECT_ALTERNATIVE_STRATEGY": self._select_alternative,
            "EVALUATE_MUTATIONS": self._inspect_genome, "EVALUATE_EVOLUTION": self._inspect_genome,
            "VALIDATE_MUTATION": self._verify_genome, "UPDATE_CORE": self._propose_core_update,
            "LOAD": self._load_memory, "EXECUTE": self._execute_loaded,
            # --- Raid combat doctrine (Phase 2D) ---
            "FINISH_OPPONENT": self._finish_opponent, "SELECT_TARGET": self._select_target,
            "PRIORITIZE_TARGET": self._prioritize_target, "PROTECT_ALLY": self._protect_ally,
            "INTERCEPT_ATTACK": self._intercept_attack, "HOLD_POSITION": self._hold_position,
            "MAINTAIN_DISTANCE": self._maintain_distance, "FLANK_OPPONENT": self._flank_opponent,
            "EXECUTE_COMBO": self._execute_combo, "CHECK_TARGET_HEALTH": self._check_target_health,
            "CHECK_ALLY_HEALTH": self._check_ally_health, "EVALUATE_THREAT_LEVEL": self._evaluate_threat_level,
            "CONFIRM_KILL": self._confirm_kill, "VERIFY_OPPONENT_DEFEATED": self._verify_opponent_defeated,
            # --- Team coordination (Phase 2E) ---
            "SHARE_DISCOVERY": self._share_discovery, "SHARE_TARGET": self._share_target,
            "SHARE_THREAT": self._share_threat, "REQUEST_SUPPORT": self._request_support,
            "ASSIST_ALLY": self._assist_ally, "REGROUP_TEAM": self._regroup_team,
            "FORMATION_MOVE": self._formation_move, "PROTECT_REAR": self._protect_rear,
            "CHECK_TEAM_INTEGRITY": self._check_team_integrity, "ELECT_TEAM_LEADER": self._elect_team_leader,
            "UPDATE_TEAM_KNOWLEDGE": self._update_team_knowledge,
            # --- Raid / exploration (Phase 2F) ---
            "START_RAID": self._start_raid, "SCAN_RAID_AREA": self._scan_raid_area,
            "IDENTIFY_RAID_OBJECTIVES": self._identify_raid_objectives, "DETECT_TRAPS": self._detect_traps,
            "DETECT_HIDDEN_LOOT": self._detect_hidden_loot, "EVALUATE_LOOT_VALUE": self._evaluate_loot_value,
            "COLLECT_LOOT": self._collect_loot, "SECURE_AREA": self._secure_area,
            "CHECK_EXTRACTION_ROUTE": self._check_extraction_route, "EXTRACT_TEAM": self._extract_team,
            "RECORD_RAID_RESULT": self._record_raid_result, "UPDATE_RAID_KNOWLEDGE": self._update_raid_knowledge,
            # --- Genome evolution, infection & spell commands (master prompt) ---
            "ANALYZE_GENOME": self._run_analyze_genome, "ANALYZE_MUTATION": self._run_analyze_genome,
            "ANALYZE_INFECTION": self._run_analyze_infection,
            "ADAPT_VAMPIRE_GENOME": self._run_adapt_vampire, "ADAPT_WEREWOLF_GENOME": self._run_adapt_werewolf,
            "VALIDATE_GENOME": self._run_validate_genome, "PRESERVE_GENOME": self._run_preserve_genome,
            "STABILIZE_GENOME": self._run_stabilize_genome, "REJECT_MUTATION": self._run_reject_mutation,
            "CAST_SPELL": self._run_cast_spell, "CHECK_SPELLS": self._run_check_spells,
            "LEARN_SPELLBOOK": self._run_learn_spellbook,
        }

    def execute(self, code: str, observations: Optional[dict] = None) -> ΔCaptNResult:
        if not isinstance(code, str) or not code.strip():
            return self._result(False, "Empty ΔCaptN program", error="Empty program")
        if observations:
            self.context.observations.update(observations)
            self.context.variables.update(observations)
            self.context.variables.update({str(k).upper(): v for k, v in observations.items()})
        lines = []
        for raw in code.splitlines():
            line = raw.split("#", 1)[0].rstrip()
            if line.strip():
                # ENDIF is accepted as an alias of END (master-prompt syntax).
                if line.strip().upper() == "ENDIF":
                    indent = len(line) - len(line.lstrip())
                    line = " " * indent + "END"
                lines.append((len(line) - len(line.lstrip()), line.strip()))
        labels = {}
        for i, (_, text) in enumerate(lines):
            m = re.fullmatch(r"([A-Za-z_][\w]*)\s*:", text)
            if m:
                labels[m.group(1).upper()] = i
        self._labels = labels
        executed = 0
        self._started_at = time.time()
        if_stack: list[dict] = []
        try:
            if not self._no_rescan:
                self._scan_functions(lines)
            self._goto_body_end = None
            if self._resume_label:
                if self._resume_label.startswith("fn:"):
                    fname = self._resume_label[3:]
                    self._require_function(fname)
                    fn = self._functions[fname]
                    pc = fn["body_start"]
                    # GO TO/JUMP TO entered the body inline: let its lines run and
                    # stop at the body end (no fall-through, no return to caller).
                    for k in range(fn["body_start"], fn["body_end"]):
                        self._function_lines.discard(k)
                    self._goto_body_end = fn["body_end"]
                else:
                    pc = labels.get(self._resume_label, 0)
            else:
                pc = 0
            self._resume_label = None
            while pc < len(lines) and self.context.running:
                executed += 1
                if executed > self.max_instructions:
                    return self._result(False, "Instruction budget exceeded", error="MAX_INSTRUCTIONS")
                if self.EXECUTION_TIMEOUT_SECONDS is not None and time.time() - self._started_at > self.EXECUTION_TIMEOUT_SECONDS:
                    return self._result(False, "Execution timeout exceeded", error="TIMEOUT")
                if self._goto_body_end is not None and pc >= self._goto_body_end:
                    break
                indent, line = lines[pc]
                upper = line.upper()
                if pc in self._function_lines:
                    pc += 1; continue
                if re.fullmatch(r"[A-Za-z_][\w]*\s*:", line):
                    pc += 1; continue
                if upper in {"START", "ELSE", "END"}:
                    if upper == "ELSE":
                        if if_stack and if_stack[-1].get("taken", if_stack[-1]["condition"]):
                            pc = self._find_matching_end(lines, pc, if_stack[-1]["indent"]) + 1
                            if_stack.pop(); continue
                    elif upper == "END" and if_stack:
                        if_stack.pop()
                    pc += 1; continue
                if re.match(r"^ELSE\s+IF\s+", line, re.I):
                    expr = re.sub(r"^ELSE\s+IF\s+", "", line, flags=re.I).strip()
                    condition = self._evaluate_condition(expr, literal_mode="all")
                    if not if_stack:
                        raise ValueError("ELSE IF without matching IF")
                    top = if_stack[-1]
                    if top["taken"]:
                        # An earlier branch already executed; skip this branch to END.
                        pc = self._find_matching_end(lines, pc, top["indent"]) + 1
                        if_stack.pop(); continue
                    if condition:
                        top["taken"] = True
                        pc += 1; continue
                    boundary = self._find_branch_boundary(lines, pc, top["indent"])
                    pc = self._advance_branch(lines, pc, top["indent"], boundary, if_stack)
                    continue
                if upper.startswith("IF "):
                    expr = re.sub(r"^IF\s+", "", line, flags=re.I).strip()
                    has_then = bool(re.search(r"\s+THEN\s*$", expr, re.I))
                    expr = re.sub(r"\s+THEN\s*$", "", expr, flags=re.I).strip()
                    condition = self._evaluate_condition(expr, literal_mode="all")
                    has_end = self._has_matching_end(lines, pc, indent)
                    if has_end or has_then:
                        if_stack.append({"condition": condition, "indent": indent, "taken": condition})
                        if not condition:
                            boundary = self._find_branch_boundary(lines, pc, indent)
                            if boundary is None:
                                # Unterminated IF with no ELSE: skip the whole indented
                                # body, matching the legacy indented-IF false branch.
                                if_stack.pop()
                                pc += 1
                                while pc < len(lines) and lines[pc][0] > indent:
                                    pc += 1
                            else:
                                pc = self._advance_branch(lines, pc, indent, boundary, if_stack)
                            continue
                    elif not condition:
                        pc += 1
                        while pc < len(lines) and lines[pc][0] > indent:
                            pc += 1
                        continue
                    pc += 1; continue
                if upper.startswith("SET "):
                    self._execute_set(line)
                elif re.match(r"^CHECK\s+DATA\b", line, re.I):
                    self._check_data(re.sub(r"^CHECK\s+DATA\s*", "", line, flags=re.I))
                elif upper.startswith("CHECK "):
                    expr = line[6:].strip()
                    self.context.variables["CHECK_RESULT"] = self._evaluate_condition(expr, literal_mode="sentinels")
                elif upper.startswith("RUN "):
                    parts = line[4:].strip().split()
                    op = parts[0].upper()
                    # Extra tokens become RUN arguments (e.g. CAST_SPELL fire_bolt,
                    # LEARN_SPELLBOOK book_1, REJECT_MUTATION strength).
                    self.context.variables["_RUN_ARGS"] = [p.strip("\"'") for p in parts[1:]]
                    if op in self._functions:
                        self._call_function(op)   # call + return; caller resumes here
                    else:
                        self._run_operation(op)
                elif upper.startswith("JUMP "):
                    rest = line[5:].strip()
                    if re.match(r"^TO\s+", rest, re.I):
                        # JUMP TO <function>: unconditional transfer, stack reset.
                        fname = re.sub(r"^TO\s+", "", rest, flags=re.I).strip()
                        self._require_function(fname)
                        self._call_stack.clear()
                        self._resume_label = "fn:" + fname.upper()
                        self.context.history.append({"instruction": "JUMP_TO", "function": fname.upper()})
                        break
                    target = rest.upper()
                    if target not in labels:
                        raise ValueError(f"Unknown section label: {target}")
                    self._resume_label = target
                    self.context.history.append({"instruction": "JUMP", "target": target})
                    break
                elif re.match(r"^GO\s+TO\s+", line, re.I):
                    # GO TO <function>: transfer, no automatic return to the caller.
                    fname = re.sub(r"^GO\s+TO\s+", "", line, flags=re.I).strip()
                    self._require_function(fname)
                    self._resume_label = "fn:" + fname.upper()
                    self.context.history.append({"instruction": "GO_TO", "function": fname.upper()})
                    break
                elif upper.startswith("DO "):
                    self._do_action(line[3:])
                elif upper.startswith("MAKE "):
                    self._make(line[5:])
                elif upper.startswith("TAKE "):
                    self._take(line[5:])
                elif upper.startswith("REPEAT "):
                    # Explicit repeat is intentionally bounded; it repeats the next indented statement.
                    count_text = line[7:].strip()
                    count = int(self._resolve_value(count_text))
                    if not 0 <= count <= 50:
                        raise ValueError("REPEAT count must be between 0 and 50")
                    if count and pc + 1 < len(lines):
                        next_indent = lines[pc + 1][0]
                        end = pc + 1
                        while end + 1 < len(lines) and lines[end + 1][0] > indent:
                            end += 1
                        block = "\n".join(" " * lines[j][0] + lines[j][1] for j in range(pc + 1, end + 1))
                        if count * max(1, end - pc) > self.max_instructions:
                            raise ValueError("REPEAT block exceeds the execution budget")
                        for _ in range(count):
                            nested = ΔCaptNInterpreter(self.warrior, max_instructions=self.max_instructions)
                            nested.context = self.context
                            result = nested.execute(block, self.context.observations)
                            if not result.success: raise RuntimeError(result.error)
                        pc = end
                elif upper.startswith("WARRIOR:") or upper.startswith("SEED:") or upper.startswith("PERSONALITY:") or upper.startswith("PRIORITY:"):
                    pass
                # --- Behavioral Language 2.0 (Phase 7): structured data & knowledge ---
                elif re.match(r"^OBSERVE\s+\w+\s*(LOOP\s*)?:", line, re.I):
                    # OBSERVE <subject>: / OBSERVE <subject> LOOP: block. Consumes the
                    # indented CHECK body; pc is moved to the last body line so the
                    # trailing pc += 1 lands after the block.
                    pc = self._observe_block(line, lines, pc)
                elif re.match(r"^STORE\s+(TEMP|PERMANENT|GENE)\b", line, re.I):
                    self._store(re.sub(r"^STORE\s+", "", line, flags=re.I))
                elif re.match(r"^USE\s+DATA\b", line, re.I):
                    self._use_data(re.sub(r"^USE\s+DATA\s*", "", line, flags=re.I))
                elif re.match(r"^UPDATE\s+DATA\b", line, re.I):
                    self._update_data(re.sub(r"^UPDATE\s+DATA\s*", "", line, flags=re.I))
                elif re.match(r"^FORGET\s+DATA\b", line, re.I):
                    self._forget_data(re.sub(r"^FORGET\s+DATA\s*", "", line, flags=re.I))
                elif re.match(r"^COMPARE\s+DATA\b", line, re.I):
                    self._compare_data(re.sub(r"^COMPARE\s+DATA\s*", "", line, flags=re.I))
                elif re.match(r"^VALIDATE\s+DATA\b", line, re.I):
                    self._validate_data(re.sub(r"^VALIDATE\s+DATA\s*", "", line, flags=re.I))
                elif upper in self._ops:
                    self._run_operation(upper)
                else:
                    raise ValueError(f"Unknown ΔCaptN instruction: {line}")
                pc += 1
            return self._result(True, "Execution completed")
        except Exception as exc:
            logger.exception("ΔCaptN execution failed")
            self.execution_log.append({"error": str(exc), "timestamp": round(time.time(), 3)})
            self._trim_log()
            return self._result(False, str(exc), error=str(exc))

    def _result(self, success, message, error=None):
        return ΔCaptNResult(success, message, {
            "variables": dict(self.context.variables),
            "decisions": self.context.decisions[-20:],
            "history_length": len(self.context.history),
            "resume_label": self._resume_label,
        }, error)

    def _execute_set(self, line):
        match = re.match(r"SET\s+([A-Za-z_]\w*)\s*=\s*(.+)$", line, re.I)
        if not match: raise ValueError(f"Invalid SET syntax: {line}")
        self.context.variables[match.group(1)] = self._resolve_value(match.group(2))

    # ------------------------------------------------------------------
    # Behavioral Language 2.0 (Phase 1): functions, control flow, actions
    # ------------------------------------------------------------------
    _RESERVED_FUNCTION_NAMES = {
        "IF", "ELSE", "END", "THEN", "RUN", "JUMP", "GO", "TO", "DO", "MAKE",
        "TAKE", "CHECK", "SET", "REPEAT", "START", "STOP", "ENDIF",
        "WARRIOR", "SEED", "PERSONALITY", "PRIORITY",
    }

    def _scan_functions(self, lines):
        """Register `SET name:` function declarations and their indented bodies.

        A definition is not executed inline: its declaration and body lines are
        recorded in ``self._function_lines`` and skipped by the main loop. The body
        is stored with indent normalized relative to the declaration so it can run
        as a standalone block via ``_call_function``.
        """
        self._functions = {}
        self._function_lines = set()
        n = len(lines)
        i = 0
        while i < n:
            indent, text = lines[i]
            m = re.match(r"^SET\s+([A-Za-z_]\w*)\s*:\s*$", text, re.IGNORECASE)
            if not m:
                i += 1
                continue
            name = m.group(1)
            self._validate_function_name(name, i)
            body = []
            j = i + 1
            while j < n and lines[j][0] > indent:
                body.append((lines[j][0] - indent, lines[j][1]))
                j += 1
            if not body:
                raise ValueError(f"Function '{name}' has an empty body (line {i + 1})")
            if name.upper() in self._functions:
                raise ValueError(f"Duplicate function declaration: '{name}' (line {i + 1})")
            self._functions[name.upper()] = {"name": name, "body": body, "decl": i, "body_start": i + 1, "body_end": j}
            for k in range(i, j):
                self._function_lines.add(k)
            i = j

    def _validate_function_name(self, name, line_index):
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise ValueError(f"Invalid function name '{name}' (line {line_index + 1})")
        if name.upper() in self._RESERVED_FUNCTION_NAMES:
            raise ValueError(f"Function name '{name}' is reserved (line {line_index + 1})")
        if name.upper() in self._ops:
            raise ValueError(f"Function name '{name}' collides with an operation (line {line_index + 1})")

    def _require_function(self, name):
        if name.upper() not in self._functions:
            raise ValueError(f"Undefined function: '{name}'")

    def _call_function(self, name):
        """Execute a declared function body with a bounded, cycle-guarded call stack.

        RUN semantics: call + return — the caller resumes at the statement after the
        call. Uncontrolled recursion raises a controlled error instead of hanging.
        """
        key = name.upper()
        self._require_function(key)
        if self._call_stack.count(key) >= self.MAX_RECURSION:
            raise ValueError(f"Uncontrolled recursion in function '{key}' (max {self.MAX_RECURSION} nested calls)")
        if len(self._call_stack) >= self.MAX_CALL_DEPTH:
            raise ValueError(f"Call stack depth exceeded ({self.MAX_CALL_DEPTH})")
        self._call_stack.append(key)
        try:
            body = self._functions[key]["body"]
            block = "\n".join(" " * ind + text for ind, text in body)
            nested = ΔCaptNInterpreter(self.warrior, max_instructions=self.max_instructions,
                                       squad=self.squad, combat_view=self.combat_view)
            nested.context = self.context
            nested._functions = self._functions
            nested._call_stack = self._call_stack
            nested._no_rescan = True
            result = nested.execute(block, None)
            if not result.success:
                raise RuntimeError(result.error)
            return result
        finally:
            self._call_stack.pop()

    def _do_action(self, target):
        """DO <action>: perform an available game action by setting ACTION."""
        target = target.strip()
        if not target:
            raise ValueError("DO requires an action")
        key = target.upper()
        if key not in self.ACTION_ALIASES:
            raise ValueError(f"Unknown DO action: '{target}'")
        action = self.ACTION_ALIASES[key]
        self.context.variables["ACTION"] = action
        self.context.decisions.append({"action": action, "reason": f"DO {target}"})
        self.context.history.append({"instruction": "DO", "action": action})

    def _make(self, target):
        """MAKE <name>: construct a named behavioral construct (strategy).

        Creates a real, queryable record so later instructions and the game can
        reference it. `MAKE DATA FROM <subject>` belongs to the Phase 7 knowledge
        system and builds a structured DataRecord instead of a strategy.
        """
        target = target.strip()
        if not target:
            raise ValueError("MAKE requires a target")
        if target.upper().startswith("DATA"):
            # MAKE DATA FROM <subject>: build a structured record (Phase 7).
            self._make_data(target[4:])
            return
        if not re.fullmatch(r"[A-Za-z_]\w*", target):
            raise ValueError(f"Invalid MAKE target: '{target}'")
        strategies = self.context.variables.setdefault("_STRATEGIES", {})
        strategies[target] = {"created_at": len(self.context.history), "status": "defined"}
        self.context.variables[target] = target
        self.context.history.append({"instruction": "MAKE", "target": target})

    def _take(self, target):
        """TAKE <target>: acquire a resource or retrieve a value.

        `TAKE LOOT`/`TAKE RESOURCE`/`TAKE ITEM` performs resource acquisition
        (collects detected loot). Any other target is resolved as a value — a
        variable or a namespaced field (WARRIOR.health, OPPONENT.distance) — and
        stored in TAKE_RESULT and the named variable. Resource acquisition is kept
        distinct from reading a value.
        """
        target = target.strip()
        if not target:
            raise ValueError("TAKE requires a target")
        if target.upper() in ("LOOT", "RESOURCE", "ITEM"):
            self._run_operation("COLLECT_LOOT")
            self.context.history.append({"instruction": "TAKE", "target": target, "kind": "resource"})
            return
        value = self._resolve_value(target)
        self.context.variables["TAKE_RESULT"] = value
        self.context.variables[target] = value
        self.context.history.append({"instruction": "TAKE", "target": target, "kind": "value"})

    def _find_branch_boundary(self, lines, start, indent):
        """Index of the next ELSE IF / ELSE / END at `indent`, else None."""
        for i in range(start + 1, len(lines)):
            if lines[i][0] != indent:
                continue
            u = lines[i][1].upper()
            if u == "ELSE" or u == "END" or u.startswith("ELSE IF"):
                return i
        return None

    def _advance_branch(self, lines, pc, indent, boundary, if_stack):
        """Move pc past the current unelected branch to the next boundary."""
        if boundary is None:
            pc += 1
            while pc < len(lines) and lines[pc][0] > indent:
                pc += 1
            return pc
        target = lines[boundary][1].upper()
        if target.startswith("ELSE IF"):
            return boundary
        if target == "ELSE":
            return boundary + 1
        if_stack.pop()
        return boundary + 1

    def _resolve_value(self, raw):
        value = raw.strip()
        if value.upper() in {"TRUE", "FALSE"}: return value.upper() == "TRUE"
        if value.upper() in {"NULL", "NONE"}: return None
        try: return ast.literal_eval(value)
        except (ValueError, SyntaxError): pass
        try: return float(value) if "." in value else int(value)
        except ValueError: pass
        if re.fullmatch(r"[A-Za-z_]\w*(?:\s*[+*/-]\s*(?:[A-Za-z_]\w*|\d+(?:\.\d+)?))+", value):
            names = dict(self.context.variables)
            names.update({str(k).upper(): v for k, v in self.context.variables.items()})
            return self._safe_eval(ast.parse(value, mode="eval").body, names)
        # Namespaced reference, e.g. WARRIOR.health or WARRIOR.genome.agility.
        # Known namespace roots must resolve or raise a useful error; an unknown
        # root is treated as a literal token rather than a variable reference.
        if re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", value):
            root = value.split(".", 1)[0].upper()
            if root in {"WARRIOR", "TEAM", "OPPONENT", "ENVIRONMENT", "LOOT"}:
                names = self._namespace_snapshot()
                names.update(dict(self.context.variables))
                return self._safe_eval(ast.parse(value, mode="eval").body, names)
            return value
        return self.context.variables.get(value, value)

    def _evaluate_condition(self, expression, literal_mode="strict"):
        # Uppercase derived values (e.g. from EVALUATE_HEALTH) take precedence
        # over the raw observation snapshot when both are present.
        health_percent = float(self.context.variables.get(
            "HEALTH_PERCENT", self.context.variables.get("health_percent",
            self.context.variables.get("OWN_HEALTH", self.context.variables.get("own_health", 100)))) or 0)
        enemy_count = int(self.context.variables.get("enemy_count", self.context.variables.get("ENEMY_COUNT", 0)) or 0)
        ally_count = int(self.context.variables.get("ally_count", self.context.variables.get("ALLY_COUNT", 0)) or 0)
        # Live namespace snapshot drives the derived state indicators below so they
        # reflect verified squad/combat/raid state rather than a stale variable.
        ns = self._namespace_snapshot()
        env, loot, team, opp = ns["ENVIRONMENT"], ns["LOOT"], ns["TEAM"], ns["OPPONENT"]
        aliases = {"ENEMY_NEAR": bool(self.context.variables.get("enemy_near", self.context.variables.get("ENEMY_NEAR", False))),
                   "UNDER_ATTACK": bool(self.context.variables.get("under_attack", self.context.variables.get("UNDER_ATTACK", False))),
                   "HEALTH_LOW": health_percent < 30,
                   "HEALTH_CRITICAL": health_percent <= 25,
                   "HEALTH_DANGER": health_percent <= 40,
                   "STAMINA_LOW": float(self.context.variables.get("stamina", self.context.variables.get("STAMINA", 100)) or 0) <= 20,
                   "OUTNUMBERED": enemy_count > ally_count + 1,
                   "TEAM_OUTNUMBERED": enemy_count > ally_count,
                   "WEAPON_AVAILABLE": bool(self.context.variables.get("weapon_available", self.context.variables.get("WEAPON_AVAILABLE", False))),
                   "POSITION_UNSAFE": not bool(self.context.variables.get("POSITION_SAFE", True)),
                   "EMPTY": enemy_count == 0,
                   # Derived state indicators (reusable for any raid squad).
                   "AREA_SAFE": bool(env["area_safe"]),
                   "LOOT_DETECTED": bool(loot["detected"]),
                   "ALLY_IN_DANGER": bool(team["ally_in_danger"]),
                   "OPPONENT_VULNERABLE": bool(opp["vulnerable"]),
                   "OPPONENT_DEFEATED": bool(opp["is_defeated"]),
                   "OPPONENT_PRESENT": bool(opp["health"] > 0 or opp["count"] > 0),
                   "TRAPS_DETECTED": bool(env["traps_detected"]),
                   "EXTRACTION_ROUTE_CLEAR": bool(env["extraction_route_clear"]),
                   "THREAT_ACTIVE": bool(env["threat_active"]),
                   "RAID_ACTIVE": bool(team["raid_active"]),
                   # Genome / infection state indicators (master prompt extension).
                   "GENOME_STABILITY": self._genome_stability_value(),
                   "GENOME_VERSION": self.warrior.genome.version if self.warrior else 0,
                   "INFECTION": self._active_infection_name(),
                   "IS_INFECTED": bool(self._active_infection_name()),
                   "HAS_TRANSMISSIBLE": bool(self.warrior and has_transmissible_infection(self.warrior)),
                   "SPELLS_KNOWN": len(self.warrior.known_spells) if self.warrior else 0}
        expression = expression.strip()
        # `IF INFECTION = VAMPIRE` style equality: a lone `=` is treated as `==`.
        if "=" in expression and "==" not in expression and "!=" not in expression:
            expression = re.sub(r"(?<![=!<>])=(?!=)", "==", expression)
        if expression.upper() in aliases: return aliases[expression.upper()]
        # ΔCaptN documents AND/OR/NOT as logical operators; Python's ast only
        # knows lowercase and/or/not, so normalize standalone keywords first.
        expression = re.sub(r"\b(AND|OR|NOT)\b", lambda m: m.group(1).lower(), expression, flags=re.I)
        names = ns
        names.update(dict(self.context.variables))
        names.update({str(k).upper(): v for k, v in self.context.variables.items()})
        names.update(aliases)

        class _LiteralQuoter(ast.NodeTransformer):
            """Literal handling for condition evaluation:
            - "strict" (default, CHECK/legacy): unknown names stay variable
              references and raise Unknown variable — preserves the existing
              contract that typos fail loudly.
            - "sentinels" (CHECK): TRUE/FALSE/NONE resolve as literals so
              `CHECK INFECTION == NONE` works without weakening strictness.
            - "all" (IF, master-prompt syntax): unknown bare names become
              string literals so `IF INFECTION = VAMPIRE` compares values.
            Runtime variables (stamina, ...) resolve normally at execution time;
            the validator downgrades comparison errors to warnings."""
            _RESERVED = {"and", "or", "not"}
            _SENTINELS = {"TRUE": True, "FALSE": False, "NONE": None}

            def visit_Name(self, node: ast.Name) -> ast.AST:
                up = node.id.upper()
                if node.id in names or up in names or node.id in self._RESERVED:
                    return node
                if up in self._SENTINELS and literal_mode in ("sentinels", "all"):
                    return ast.Constant(value=self._SENTINELS[up])
                if literal_mode == "all":
                    return ast.Constant(value=node.id)
                return node

        try:
            tree = ast.parse(expression, mode="eval")
            tree = _LiteralQuoter().visit(tree)
            ast.fix_missing_locations(tree)
            node = tree.body
            return bool(self._safe_eval(node, names))
        except Exception as exc:
            raise ValueError(f"Invalid condition '{expression}': {exc}") from exc

    def _safe_eval(self, node, names):
        if isinstance(node, ast.Constant): return node.value
        if isinstance(node, ast.Name):
            if node.id in names: return names[node.id]
            if node.id.upper() in names: return names[node.id.upper()]
            raise ValueError(f"Unknown variable: {node.id}")
        if isinstance(node, ast.Attribute):
            # Namespaced variable access, e.g. WARRIOR.health, TEAM.member_count,
            # OPPONENT.distance, WARRIOR.genome.agility (nested). Resolved against
            # the namespace snapshot; unknown paths raise a useful error instead of
            # silently evaluating to false.
            container = self._safe_eval(node.value, names)
            root = getattr(node.value, "id", None) or "?"
            if isinstance(container, dict):
                if node.attr in container:
                    return container[node.attr]
                raise ValueError(f"Unknown namespace variable: {root}.{node.attr}")
            raise ValueError(f"Cannot read '{node.attr}' from a non-namespace value")
        if isinstance(node, ast.Compare):
            left = self._safe_eval(node.left, names)
            for op, comp in zip(node.ops, node.comparators):
                right = self._safe_eval(comp, names)
                ok = (left == right if isinstance(op, ast.Eq) else left != right if isinstance(op, ast.NotEq)
                      else left < right if isinstance(op, ast.Lt) else left <= right if isinstance(op, ast.LtE)
                      else left > right if isinstance(op, ast.Gt) else left >= right if isinstance(op, ast.GtE)
                      else None)
                if ok is None: raise ValueError("Unsupported comparison")
                if not ok: return False
                left = right
            return True
        if isinstance(node, ast.BoolOp):
            vals = [bool(self._safe_eval(v, names)) for v in node.values]
            return all(vals) if isinstance(node.op, ast.And) else any(vals) if isinstance(node.op, ast.Or) else False
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not): return not self._safe_eval(node.operand, names)
        if isinstance(node, ast.BinOp):
            left, right = self._safe_eval(node.left, names), self._safe_eval(node.right, names)
            if isinstance(node.op, ast.Add): return left + right
            if isinstance(node.op, ast.Sub): return left - right
            if isinstance(node.op, ast.Mult): return left * right
            if isinstance(node.op, ast.Div): return left / right
        raise ValueError("Unsupported expression syntax")

    def _run_operation(self, name):
        handler = self._ops.get(name)
        if handler is None: raise ValueError(f"Unknown RUN operation: {name}")
        self._current_operation = name
        handler()
        self.context.history.append({"instruction": "RUN", "operation": name})
        self.execution_log.append({"operation": name, "timestamp": round(time.time(), 3)})
        self._trim_log()

    # ------------------------------------------------- genome / infection ops
    def _evolution_service(self) -> GenomeEvolution:
        service = getattr(self, "_evolution", None)
        if service is None:
            service = GenomeEvolution()
            self._evolution = service
        return service

    def _genome_stability_value(self) -> float:
        if not self.warrior:
            return 100.0
        try:
            return round(self._evolution_service().stability(self.warrior), 1)
        except Exception:
            return 100.0

    def _active_infection_name(self) -> Optional[str]:
        if not self.warrior:
            return None
        active = active_infections(self.warrior)
        if not active:
            return None
        worst = max(active.items(), key=lambda kv: kv[1].get("severity", 0.0))
        return worst[0].upper()

    def _run_analyze_genome(self):
        if not self.warrior:
            return
        analysis = self._evolution_service().analyze(self.warrior)
        self.context.variables["GENOME_ANALYSIS"] = analysis
        self.context.variables["GENOME_STABILITY"] = analysis.get(
            "stability_percent", self._genome_stability_value())

    def _run_analyze_infection(self):
        if not self.warrior:
            return
        report: Dict[str, Any] = {}
        for itype, rec in active_infections(self.warrior).items():
            stage = rec.get("stage", "")
            report[itype] = {
                "stage": stage,
                "stage_label": stage_label(itype, stage),
                "severity": rec.get("severity", 0.0),
                "symptoms": SYMPTOMS.get(itype, {}).get(stage, []),
                "transmissible": stage in ("infected", "mutating"),
            }
        self.context.variables["INFECTION_REPORT"] = report
        self.context.variables["INFECTION"] = self._active_infection_name() or "NONE"
        self.context.variables["IS_INFECTED"] = bool(report)

    def _run_adapt_vampire(self):
        self._run_adapt("vampire")

    def _run_adapt_werewolf(self):
        self._run_adapt("werewolf")

    def _run_adapt(self, infection_type: str):
        if not self.warrior:
            return
        evo = self._evolution_service()
        mode = str(self.context.variables.get("EVOLUTION_MODE") or "ADAPTIVE").upper()
        if mode not in EVOLUTION_MODES:
            mode = "ADAPTIVE"
        priority = str(self.context.variables.get("MUTATION_PRIORITY") or "BALANCE").upper()
        if priority not in MUTATION_PRIORITIES:
            priority = "BALANCE"
        try:
            threshold = float(self.context.variables.get("EVOLUTION_THRESHOLD") or 75.0)
        except (TypeError, ValueError):
            threshold = 75.0
        if mode == "PRESERVE":
            result = evo.preserve(self.warrior)
        else:
            result = evo.adapt(self.warrior, priority.lower(), rng=None, threshold=threshold,
                               cause=f"{infection_type}_exposure", environment=infection_type)
        self.context.variables["EVOLUTION_RESULT"] = result
        self.context.variables["GENOME_STABILITY"] = self._genome_stability_value()

    def _run_validate_genome(self):
        if not self.warrior:
            return
        ok = bool(self.warrior.genome.validate())
        self.context.variables["GENOME_VALID"] = ok
        if not ok:
            # Structure drifted (e.g. hand-edited save): re-seal instead of failing.
            self.warrior.genome._update_checksum()

    def _run_preserve_genome(self):
        if not self.warrior:
            return
        self.context.variables["PRESERVE_RESULT"] = self._evolution_service().preserve(self.warrior)

    def _run_stabilize_genome(self):
        if not self.warrior:
            return
        self.context.variables["STABILIZE_RESULT"] = self._evolution_service().stabilize(self.warrior)

    def _run_reject_mutation(self):
        if not self.warrior:
            return
        args = self.context.variables.get("_RUN_ARGS") or []
        self.context.variables["REJECT_RESULT"] = self._evolution_service().reject(
            self.warrior, args or None)

    # ------------------------------------------------- spell ops
    def _run_cast_spell(self):
        if not self.warrior:
            return
        args = self.context.variables.get("_RUN_ARGS") or []
        spell_id = args[0].lower() if args else (self.warrior.active_spell or "")
        self.context.variables["CAST_RESULT"] = _spells.cast(self.warrior, spell_id)

    def _run_check_spells(self):
        if not self.warrior:
            return
        spell_list = _spells.known_spells(self.warrior)
        self.context.variables["SPELL_LIST"] = spell_list
        self.context.variables["SPELLS_KNOWN"] = len(spell_list)

    def _run_learn_spellbook(self):
        if not self.warrior:
            return
        args = self.context.variables.get("_RUN_ARGS") or []
        if not args:
            self.context.variables["LEARN_RESULT"] = {"learned": False, "error": "no spellbook item id given"}
            return
        result = self.warrior.use_spellbook(args[0])
        self.context.variables["LEARN_RESULT"] = result
        self.context.variables["SPELL_LIST"] = _spells.known_spells(self.warrior)

    def _observe(self):
        if self.warrior:
            observations = self.warrior.last_observations or self.warrior.get_observations()
            self.context.observations.update(observations)
            self.context.variables.update(observations)
            self.context.variables.update({str(k).upper(): v for k, v in observations.items()})
        self.context.memory["last_observation"] = dict(self.context.observations)

    def _neural_decide(self):
        if not self.warrior:
            self.context.variables["ACTION"] = "observe"
            return
        action = self.warrior.think(self.context.observations)
        self.context.variables["ACTION"] = action
        self.context.decisions.append({"action": action, "source": "genome_neural_network"})

    def _analyze(self):
        obs = self.context.observations
        self.context.variables["THREAT_LEVEL"] = 100 if obs.get("under_attack") else 60 if obs.get("enemy_near") else 0
        self.context.variables["OPPONENT_WEAK"] = obs.get("enemy_health", 100) < 30

    def _predict(self):
        obs = self.context.observations
        self.context.variables["PREDICTED_ACTION"] = "attack" if obs.get("enemy_near") else "approach"
        self.context.variables["PREDICTION_CONFIDENCE"] = 0.5

    def _learn(self):
        if self.warrior:
            self.warrior.remember(MemoryType.LEARNING, "ΔCaptN learning cycle completed", 0.4, ["learning"], "dcaptn")
        self.context.variables["LEARNING_EVENTS"] = int(self.context.variables.get("LEARNING_EVENTS", 0)) + 1

    def _review_memory(self):
        self.context.variables["MEMORY_COUNT"] = self.warrior.memory.count() if self.warrior else 0

    def _identify_improvements(self):
        self.context.variables["IMPROVEMENT_REVIEWED"] = True
        self.context.memory["last_review"] = dict(self.context.variables)

    def _store_pattern(self):
        pattern = self.context.variables.get("PATTERN", self.context.variables.get("PREDICTED_ACTION", "unknown"))
        self.context.memory.setdefault("patterns", []).append(pattern)

    def _save_experience(self):
        if self.warrior:
            self.warrior.remember(MemoryType.COMBAT, f"Experience snapshot: {self.context.variables.get('ACTION', 'observe')}", 0.5, ["experience"], "dcaptn")

    # ------------------------------------------- Phase 7: structured data & knowledge
    def _subject_source(self, subject):
        """Observable data source for a subject: namespaced view + observations.

        Returns a flat dict of the fields actually available for the subject.
        Fields that are not observable are simply absent (never fabricated).
        """
        s = str(subject).lower()
        ns = self._namespace_snapshot()
        obs = self.context.observations
        src: dict = {}
        if s in ("enemy", "opponent", "foe", "target", "adversary"):
            src.update(ns.get("OPPONENT", {}))
            for k, v in obs.items():
                kl = str(k).lower()
                if kl.startswith("enemy_") or kl.startswith("opponent_"):
                    src[kl.split("_", 1)[1]] = v
        elif s in ("self", "warrior", "me", "player"):
            src.update(ns.get("WARRIOR", {}))
        elif s in ("team", "allies", "squad", "party"):
            src.update(ns.get("TEAM", {}))
        elif s in ("environment", "zone", "area", "world"):
            src.update(ns.get("ENVIRONMENT", {}))
        elif s in ("loot", "treasure", "rewards"):
            src.update(ns.get("LOOT", {}))
        else:
            for k, v in obs.items():
                kl = str(k).lower()
                if kl.startswith(s + "_"):
                    src[kl[len(s) + 1:]] = v
        return src

    def _observe_block(self, line, lines, pc):
        """OBSERVE <subject>: / OBSERVE <subject> LOOP: — structured observation.

        Collects the indented CHECK lines into an observation bundle. The LOOP
        variant repeats collection up to OBSERVE_LOOP_MAX times (bounded, so it
        cannot loop forever) so repeated findings can raise confidence. Returns
        the index of the last body line; the caller's pc += 1 lands after it.
        """
        m = re.match(r"^OBSERVE\s+(\w+)\s*(LOOP\s*)?:", line, re.I)
        if not m:
            raise ValueError(f"Invalid OBSERVE block: '{line}'")
        subject = m.group(1)
        loop = bool(m.group(2))
        indent = lines[pc][0]
        j = pc + 1
        while j < len(lines) and lines[j][0] > indent:
            j += 1
        body = lines[pc + 1:j]
        fields = []
        for _, text in body:
            cm = re.match(r"^CHECK\s+(\w+)\.(\w+)", text, re.I)
            if cm and cm.group(1).lower() == subject.lower():
                fields.append(cm.group(2))
        iterations = OBSERVE_LOOP_MAX if loop else 1
        bundle = []
        for it in range(iterations):
            src = self._subject_source(subject)
            snapshot = {f: src.get(f.lower()) for f in fields} if fields else dict(src)
            snapshot["_iteration"] = it + 1
            bundle.append(snapshot)
        self._observation_bundles[subject.lower()] = bundle
        # Learning event: an observation is NOT automatically stored knowledge.
        self.knowledge.record_learning_event(subject, {
            "fields": fields or "all", "iterations": iterations})
        self.context.variables["OBSERVED_SUBJECT"] = subject
        self.context.variables["OBSERVATION_ITERATIONS"] = iterations
        self.context.variables["OBSERVED_FIELDS"] = len(fields) if fields else len(self._subject_source(subject))
        self.context.history.append({"instruction": "OBSERVE", "subject": subject,
                                     "loop": loop, "iterations": iterations, "fields": fields})
        return j - 1

    def _make_data(self, rest):
        """MAKE DATA FROM <subject> — build a DataRecord from the observation bundle."""
        rest = rest.strip()
        m = re.match(r"^FROM\s+(\w+)", rest, re.I)
        if not m:
            raise ValueError("MAKE DATA requires 'FROM <subject>'")
        subject = m.group(1)
        bundle = self._observation_bundles.get(subject.lower())
        if not bundle:
            raise ValueError(
                f"MAKE DATA FROM {subject}: no observations collected. "
                f"Add an 'OBSERVE {subject}:' block first.")
        value: dict = {}
        for snap in bundle:
            for k, v in snap.items():
                if k == "_iteration":
                    continue
                if v is not None:
                    value.setdefault(k, v)
        # Repeated confirmation raises confidence (bounded at 1.0).
        confidence = min(1.0, BASE_CONFIDENCE + CONFIDENCE_STEP * max(0, len(bundle) - 1))
        record = DataRecord(
            name=f"{subject.lower()}_data", subject=subject, value=value,
            source="observation", confidence=confidence, layer=TEMP,
            observations=[dict(s) for s in bundle])
        self._pending_data[subject.lower()] = record
        self.context.variables["PENDING_DATA"] = record.name
        self.context.variables["PENDING_DATA_SUBJECT"] = subject
        self.context.variables["PENDING_DATA_CONFIDENCE"] = confidence
        self.context.history.append({"instruction": "MAKE_DATA", "subject": subject,
                                     "record": record.name, "confidence": confidence})

    def _store(self, rest):
        """STORE TEMP|PERMANENT|GENE <name> — commit the pending record to a layer."""
        rest = rest.strip()
        m = re.match(r"^(TEMP|PERMANENT|GENE)\s+(\w+)", rest, re.I)
        if not m:
            raise ValueError("STORE requires 'TEMP|PERMANENT|GENE <name>'")
        layer = m.group(1).upper()
        name = m.group(2)
        # Commit the most recently built pending record.
        record = None
        for rec in self._pending_data.values():
            record = rec
        if record is None:
            raise ValueError(
                f"STORE {layer} {name}: no pending data. Use 'MAKE DATA FROM <subject>' first.")
        if layer == GENE:
            # Controlled knowledge-to-genome conversion: explicit validation gate.
            if record.validation_status != VALIDATED:
                raise ValueError(
                    f"STORE GENE {name}: record '{record.name}' is not validated. "
                    f"Run 'VALIDATE DATA {record.name}' first.")
            if record.confidence < MIN_GENE_CONFIDENCE:
                raise ValueError(
                    f"STORE GENE {name}: confidence {record.confidence:.2f} below the "
                    f"genetic threshold {MIN_GENE_CONFIDENCE:.2f}.")
        record.layer = layer
        self.knowledge.store(layer, name, record)
        self.context.variables[f"STORED_{layer}"] = name
        self.context.history.append({"instruction": "STORE", "layer": layer,
                                     "name": name, "record": record.name})

    def _use_data(self, rest):
        """USE DATA <name> — load a record into variables so conditions can read it."""
        rest = rest.strip()
        if not rest:
            raise ValueError("USE DATA requires a record name")
        name = rest.split()[0].strip("\"'")
        record = self.knowledge.peek(name)
        if record is None:
            raise ValueError(f"USE DATA: unknown data record '{name}'")
        # Expose the record value so '<name>.<field>' resolves in conditions.
        self.context.variables[name] = record.value
        self.context.variables[name.upper()] = record.value
        self.context.variables["DATA_USED"] = name
        self.context.variables["DATA_USED_CONFIDENCE"] = record.confidence
        self.context.variables["DATA_USED_VALIDATION"] = record.validation_status
        self.context.history.append({"instruction": "USE_DATA", "name": name})

    def _check_data(self, rest):
        """CHECK DATA <name>[.field] — test a record's existence or a field value."""
        rest = rest.strip()
        if not rest:
            raise ValueError("CHECK DATA requires a record reference")
        ref = rest.split()[0].strip("\"'")
        if "." in ref:
            name, field = ref.split(".", 1)
            record = self.knowledge.peek(name)
            if record is None:
                self.context.variables["CHECK_RESULT"] = False
                self.context.variables["DATA_CHECK_VALUE"] = None
                return
            val = record.get_field(field)
            self.context.variables["CHECK_RESULT"] = bool(val)
            self.context.variables["DATA_CHECK_VALUE"] = val
        else:
            record = self.knowledge.peek(ref)
            self.context.variables["CHECK_RESULT"] = record is not None
            self.context.variables["DATA_CHECK_VALUE"] = record.value if record else None
        self.context.history.append({"instruction": "CHECK_DATA", "ref": ref})

    def _update_data(self, rest):
        """UPDATE DATA <name> [field=value ...] — update a record (contradiction resolution).

        Keys that are DataRecord attributes (confidence, source, subject, ...) are set
        directly; any other key updates a field inside the record's ``value`` mapping.
        """
        rest = rest.strip()
        if not rest:
            raise ValueError("UPDATE DATA requires a record name")
        parts = rest.split()
        name = parts[0].strip("\"'")
        record = self.knowledge.peek(name)
        if record is None:
            raise ValueError(f"UPDATE DATA: unknown data record '{name}'")
        attr_fields = set(DataRecord.__dataclass_fields__)
        attr_changes: dict = {}
        value_changes: dict = {}
        for tok in parts[1:]:
            if "=" in tok:
                key, _, val = tok.partition("=")
                key = key.strip()
                v = self._resolve_value(val.strip().strip("\"'"))
                if key in attr_fields:
                    attr_changes[key] = v
                else:
                    value_changes[key] = v
        # Value-field updates go into the record's value mapping.
        if value_changes:
            if isinstance(record.value, dict):
                for k, v in value_changes.items():
                    record.value[k] = v
            elif record.value is None:
                record.value = dict(value_changes)
            else:
                record.value = {"value": record.value, **value_changes}
        # Any update re-confirms the record: confidence grows, bounded at 1.0.
        if value_changes or attr_changes:
            attr_changes.setdefault("confidence", min(1.0, record.confidence + CONFIDENCE_STEP))
            attr_changes["source"] = "updated"
        self.knowledge.update(name, **attr_changes)  # sets attrs + re-syncs the layer
        record.touch()
        self.context.variables["DATA_UPDATED"] = name
        self.context.history.append({"instruction": "UPDATE_DATA", "name": name,
                                     "changes": {**value_changes, **attr_changes}})

    def _forget_data(self, rest):
        """FORGET DATA <name> [layer] — remove a record from memory."""
        rest = rest.strip()
        if not rest:
            raise ValueError("FORGET DATA requires a record name")
        parts = rest.split()
        name = parts[0].strip("\"'")
        layer = parts[1].upper() if len(parts) > 1 and parts[1].upper() in ("TEMP", "PERMANENT", "GENE") else None
        removed = self.knowledge.forget(name, layer)
        self.context.variables["DATA_FORGOTTEN"] = name
        self.context.variables["DATA_FORGOT_RESULT"] = removed
        self.context.history.append({"instruction": "FORGET_DATA", "name": name,
                                     "layer": layer, "removed": removed})

    def _compare_data(self, rest):
        """COMPARE DATA <a> <b> — compare two records (or a record and a literal)."""
        rest = rest.strip()
        parts = rest.split()
        if len(parts) < 2:
            raise ValueError("COMPARE DATA requires two operands")
        result = self.knowledge.compare(parts[0].strip("\"'"), parts[1].strip("\"'"))
        self.context.variables["DATA_COMPARE_RESULT"] = result
        self.context.variables["DATA_COMPARE_EQUAL"] = result["equal"]
        self.context.history.append({"instruction": "COMPARE_DATA", "a": parts[0], "b": parts[1],
                                     "equal": result["equal"]})

    def _validate_data(self, rest):
        """VALIDATE DATA <name> — mark a record validated (prerequisite for GENE)."""
        rest = rest.strip()
        if not rest:
            raise ValueError("VALIDATE DATA requires a record name")
        name = rest.split()[0].strip("\"'")
        record = self.knowledge.validate(name)
        self.context.variables["DATA_VALIDATED"] = name
        self.context.variables["DATA_VALIDATION_STATUS"] = record.validation_status
        self.context.history.append({"instruction": "VALIDATE_DATA", "name": name})

    def _set_action(self):
        # The operation name is supplied by the current instruction line.
        line = getattr(self, "_current_operation", "")
        action = self.ACTION_ALIASES.get(line, line.lower())
        self.context.variables["ACTION"] = action
        self.context.decisions.append({"action": action})

    def _evaluate_health(self):
        if self.warrior:
            self.context.variables["HEALTH_PERCENT"] = 100 * self.warrior.health / max(1, self.warrior.max_health)

    def _evaluate_stamina(self):
        if self.warrior: self.context.variables["STAMINA_PERCENT"] = 100 * self.warrior.stamina / max(1, self.warrior.max_stamina)

    def _evaluate_distance(self):
        self.context.variables["DISTANCE_EVALUATED"] = self.context.observations.get("enemy_distance", 999)

    def _evaluate_position(self):
        self.context.variables["POSITION_SAFE"] = not bool(self.context.observations.get("under_attack", False))
        if self.warrior: self.context.variables["POSITION"] = list(self.warrior.position)

    def _record_evolution(self):
        if self.warrior: self.warrior.genome.record_evolution("behavioral_review", {"learning_events": self.context.variables.get("LEARNING_EVENTS", 0)})

    def _inspect_genome(self):
        if self.warrior: self.context.variables["GENOME_VALID"] = self.warrior.genome.validate()

    def _verify_identity(self):
        self.context.variables["IDENTITY_VALID"] = bool(self.warrior and self.warrior.identity.warrior_id)

    def _verify_genome(self):
        self.context.variables["GENOME_VALID"] = bool(self.warrior and self.warrior.genome.validate())

    def _halt(self): self.context.running = False
    def _detect_threats(self): self._analyze()
    def _detect_allies(self): self.context.variables["ALLY_COUNT"] = self.context.observations.get("ally_count", 0)
    def _team_survival(self): self.context.variables["TEAM_SURVIVAL_PRIORITY"] = True
    def _detect_resources(self): self.context.variables["RESOURCES_DETECTED"] = True
    def _check_inventory(self): self.context.variables["INVENTORY_COUNT"] = sum(self.warrior.inventory.values()) if self.warrior else 0
    def _check_equipment(self): self.context.variables["EQUIPMENT_COUNT"] = len(self.warrior.equipment) if self.warrior else 0
    def _select_alternative(self): self.context.variables["STRATEGY_ALTERNATIVE"] = "defensive" if self.context.variables.get("ACTION") == "attack" else "aggressive"
    def _propose_core_update(self): self.context.variables["CORE_UPDATE_PROPOSED"] = True
    def _load_memory(self): self.context.variables["LOADED_MEMORY_COUNT"] = self.warrior.memory.count() if self.warrior else 0
    def _execute_loaded(self):
        loaded = self.context.variables.get("LOADED_ACTION")
        if loaded: self.context.variables["ACTION"] = str(loaded)

    def _find_matching_end(self, lines, start, indent):
        for i in range(start + 1, len(lines)):
            if lines[i][0] == indent and lines[i][1].upper() == "END": return i
        return len(lines) - 1

    def _has_matching_end(self, lines, start, indent):
        return any(lines[i][0] == indent and lines[i][1].upper() == "END" for i in range(start + 1, len(lines)))

    def _find_else_or_end(self, lines, start, indent):
        for i in range(start + 1, len(lines)):
            if lines[i][0] == indent and lines[i][1].upper() in {"ELSE", "END"}: return i
        return None

    # ------------------------------------------------------------------ helpers
    def _trim_log(self):
        if len(self.execution_log) > self.MAX_LOG_ENTRIES:
            self.execution_log = self.execution_log[-self.MAX_LOG_ENTRIES:]

    def _raid_key(self, key, default=None):
        if self.squad is not None:
            return self.squad.knowledge(key, default)
        return self.context.variables.get(key, default)

    def _raid_set(self, key, value):
        if self.squad is not None:
            self.squad.update_knowledge(self.warrior.id if self.warrior else "solo", key, value)
        self.context.variables[key.upper()] = value
        self.context.variables[key] = value

    def _warrior_id(self) -> str:
        return self.warrior.id if self.warrior else "solo"

    # ------------------------------------------- namespaced variable system (2A)
    def _namespace_snapshot(self) -> dict:
        return {
            "WARRIOR": self._warrior_namespace(),
            "OPPONENT": self._opponent_namespace(),
            "TEAM": self._team_namespace(),
            "ENVIRONMENT": self._environment_namespace(),
            "LOOT": self._loot_namespace(),
        }

    def _warrior_namespace(self) -> dict:
        w = self.warrior
        if not w:
            return {"id": None, "name": None, "health": 0.0, "max_health": 0.0,
                    "health_percent": 0.0, "stamina": 0.0, "max_stamina": 0.0,
                    "stamina_percent": 0.0, "mana": 0.0, "max_mana": 0.0,
                    "is_alive": False, "position": [0, 0], "inventory_count": 0,
                    "equipment_count": 0, "genome": {}, "memory_count": 0}
        try:
            genome = {name: trait.value for name, trait in w.genome.traits.items()}
        except Exception:
            genome = {}
        return {
            "id": w.id, "name": w.identity.name,
            "health": float(w.health), "max_health": float(w.max_health),
            "health_percent": 100.0 * w.health / max(1.0, w.max_health),
            "stamina": float(w.stamina), "max_stamina": float(w.max_stamina),
            "stamina_percent": 100.0 * w.stamina / max(1.0, w.max_stamina),
            "mana": float(w.mana), "max_mana": float(w.max_mana),
            "is_alive": bool(w.is_alive),
            "position": [w.position[0], w.position[1]],
            "inventory_count": sum(w.inventory.values()),
            "equipment_count": len(w.equipment),
            "genome": genome,
            "memory_count": w.memory.count(),
        }

    def _opponent_namespace(self) -> dict:
        cv = self.combat_view
        obs = self.context.observations
        if cv is not None:
            nearest = cv.nearest_opponent()
            if nearest is not None and self.warrior:
                dist = abs(nearest.position[0] - self.warrior.position[0]) + abs(nearest.position[1] - self.warrior.position[1])
                hp = 100.0 * nearest.health / max(1.0, nearest.max_health)
                return {"id": nearest.id, "name": nearest.identity.name,
                        "health": float(nearest.health), "health_percent": hp,
                        "distance": float(dist), "count": cv.opponent_count(),
                        "is_defeated": bool((not nearest.is_alive) or nearest.health <= 0),
                        "vulnerable": hp < 30, "threat_level": max(0.0, 100.0 - hp)}
            return {"id": None, "name": None, "health": 0.0, "health_percent": 0.0,
                    "distance": 999.0, "count": cv.opponent_count(),
                    "is_defeated": True, "vulnerable": False, "threat_level": 0.0}
        # Fallback when no combat view is attached: derive from observations.
        enemy_health = float(obs.get("enemy_health", 0.0) or 0.0)
        return {"id": obs.get("opponent_id"), "name": obs.get("opponent_name"),
                "health": enemy_health, "health_percent": enemy_health,
                "distance": float(obs.get("enemy_distance", 999.0) or 999.0),
                "count": int(obs.get("enemy_count", 0) or 0),
                "is_defeated": enemy_health <= 0,
                "vulnerable": 0 < enemy_health < 30,
                "threat_level": max(0.0, 100.0 - enemy_health)}

    def _team_namespace(self) -> dict:
        squad = self.squad
        cv = self.combat_view
        obs = self.context.observations
        member_count = 0
        ally_in_danger = False
        if cv is not None:
            member_count = len(cv.alive_allies) + (1 if self.warrior and self.warrior.is_alive else 0)
            ally_in_danger = len(cv.allies_in_danger()) > 0
        elif self.warrior:
            member_count = 1 + int(obs.get("ally_count", 0) or 0)
        ns = {"member_count": member_count, "alive_count": member_count,
              "ally_in_danger": ally_in_danger, "leader_id": None, "formation": "line",
              "extraction_status": "none", "shared_knowledge_count": 0,
              "threat_count": 0, "raid_active": False}
        if squad is not None:
            ns["leader_id"] = squad.leader()
            ns["formation"] = squad.formation
            ns["extraction_status"] = squad.extraction_status
            ns["shared_knowledge_count"] = len(squad.shared_memory)
            ns["threat_count"] = len(squad.enemy_intel)
            ns["raid_active"] = bool(squad.knowledge("raid_active", False))
        return ns

    def _environment_namespace(self) -> dict:
        squad = self.squad
        obs = self.context.observations
        ns = {"area_safe": False, "traps_detected": False, "loot_detected": False,
              "extraction_route_clear": False,
              "threat_active": bool(obs.get("enemy_near") or obs.get("under_attack")),
              "enemy_count": int(obs.get("enemy_count", 0) or 0)}
        if squad is not None:
            ns["area_safe"] = bool(squad.knowledge("area_safe", False))
            ns["traps_detected"] = bool(squad.knowledge("traps_detected", False))
            ns["loot_detected"] = bool(squad.knowledge("loot_detected", False))
            ns["extraction_route_clear"] = bool(squad.knowledge("extraction_route_clear", False))
        return ns

    def _loot_namespace(self) -> dict:
        squad = self.squad
        ns = {"detected": False, "count": 0, "value": 0.0, "best_rarity": "Unknown",
              "capacity_ok": True, "worth_collecting": False}
        if squad is not None:
            ns["detected"] = bool(squad.knowledge("loot_detected", False))
            ns["count"] = int(squad.knowledge("loot_count", 0) or 0)
            ns["value"] = float(squad.knowledge("loot_value", 0.0) or 0.0)
            ns["best_rarity"] = squad.knowledge("loot_best_rarity", "Unknown")
            ns["worth_collecting"] = bool(squad.knowledge("loot_worth_collecting", False))
        if self.warrior:
            ns["capacity_ok"] = sum(self.warrior.inventory.values()) < self.MAX_INVENTORY_ITEMS
        return ns

    # --------------------------------------------- raid combat doctrine (2D)
    def _finish_opponent(self):
        cv = self.combat_view
        target = cv.highest_threat() if cv is not None else None
        if target is not None:
            self.context.variables["TARGET_ID"] = target.id
            self.context.variables["TARGET_NAME"] = target.identity.name
            self.context.variables["TARGET_HEALTH"] = float(target.health)
            self.context.variables["ACTION"] = "attack"
            self.context.decisions.append({"action": "attack", "target": target.id, "reason": "finish"})
        else:
            self.context.variables["TARGET_ID"] = None
            self.context.variables["FINISH_AVAILABLE"] = False

    def _select_target(self):
        cv = self.combat_view
        target = cv.nearest_opponent() if cv is not None else None
        if target is not None:
            self.context.variables["TARGET_ID"] = target.id
            self.context.variables["TARGET_NAME"] = target.identity.name
        else:
            self.context.variables["TARGET_ID"] = self.context.observations.get("opponent_id")

    def _prioritize_target(self):
        cv = self.combat_view
        if cv is None:
            self.context.variables["TARGET_PRIORITY"] = self.context.observations.get("opponent_id")
            return
        alive = cv.alive_opponents
        if not alive:
            self.context.variables["TARGET_PRIORITY"] = None
            self.context.variables["TARGET_COUNT"] = 0
            return
        ranked = sorted(alive, key=lambda o: o.health)
        self.context.variables["TARGET_PRIORITY"] = ranked[0].id
        self.context.variables["TARGET_COUNT"] = len(alive)

    def _protect_ally(self):
        cv = self.combat_view
        danger = cv.allies_in_danger() if cv is not None else []
        if danger:
            ally = danger[0]
            self.context.variables["PROTECTING_ALLY_ID"] = ally.id
            self.context.variables["PROTECTING_ALLY_NAME"] = ally.identity.name
            self.context.variables["ACTION"] = "block"
            self.context.decisions.append({"action": "block", "protect": ally.id, "reason": "ally_in_danger"})
        else:
            self.context.variables["PROTECTING_ALLY_ID"] = None

    def _intercept_attack(self):
        self.context.variables["ACTION"] = "block"
        self.context.variables["INTERCEPTING"] = True
        self.context.decisions.append({"action": "block", "reason": "intercept"})

    def _hold_position(self):
        self.context.variables["ACTION"] = "hold"
        self.context.variables["HOLDING_POSITION"] = True

    def _maintain_distance(self):
        cv = self.combat_view
        if cv is not None and self.warrior:
            nearest = cv.nearest_opponent()
            if nearest:
                dist = abs(nearest.position[0] - self.warrior.position[0]) + abs(nearest.position[1] - self.warrior.position[1])
                self.context.variables["MAINTAIN_DISTANCE"] = True
                self.context.variables["ACTION"] = "retreat" if dist < 2 else "approach"
                return
        self.context.variables["MAINTAIN_DISTANCE"] = True
        self.context.variables["ACTION"] = "approach"

    def _flank_opponent(self):
        self._select_target()
        self.context.variables["ACTION"] = "attack"
        self.context.variables["FLANKING"] = True
        self.context.decisions.append({"action": "attack", "reason": "flank"})

    def _execute_combo(self):
        self._select_target()
        self.context.variables["ACTION"] = "attack"
        self.context.variables["COMBO_ACTIVE"] = True
        self.context.decisions.append({"action": "attack", "reason": "combo"})

    def _check_target_health(self):
        cv = self.combat_view
        target_id = self.context.variables.get("TARGET_ID") or self.context.observations.get("opponent_id")
        if cv is not None:
            target = cv.opponent_by_id(target_id)
            if target is not None:
                self.context.variables["TARGET_HEALTH"] = float(target.health)
                self.context.variables["TARGET_HEALTH_PERCENT"] = 100.0 * target.health / max(1.0, target.max_health)
                self.context.variables["TARGET_DEFEATED"] = bool((not target.is_alive) or target.health <= 0)
                return
        self.context.variables["TARGET_HEALTH"] = float(self.context.observations.get("enemy_health", 0.0) or 0.0)
        self.context.variables["TARGET_DEFEATED"] = self.context.variables["TARGET_HEALTH"] <= 0

    def _check_ally_health(self):
        cv = self.combat_view
        if cv is not None:
            allies = cv.alive_allies
            self.context.variables["ALLY_HEALTH_MIN"] = min((100.0 * a.health / max(1.0, a.max_health) for a in allies), default=100.0)
            self.context.variables["ALLIES_IN_DANGER"] = len(cv.allies_in_danger())
            return
        self.context.variables["ALLY_HEALTH_MIN"] = 100.0
        self.context.variables["ALLIES_IN_DANGER"] = 0

    def _evaluate_threat_level(self):
        cv = self.combat_view
        if cv is not None:
            alive = cv.alive_opponents
            threat = max((100.0 - 100.0 * o.health / max(1.0, o.max_health) for o in alive), default=0.0)
            self.context.variables["THREAT_LEVEL"] = threat
            self.context.variables["THREAT_COUNT"] = len(alive)
            return
        obs = self.context.observations
        self.context.variables["THREAT_LEVEL"] = 100 if obs.get("under_attack") else 60 if obs.get("enemy_near") else 0

    def _confirm_kill(self):
        self._check_target_health()
        defeated = bool(self.context.variables.get("TARGET_DEFEATED", False))
        self.context.variables["KILL_CONFIRMED"] = defeated
        if defeated and self.warrior:
            self.warrior.remember(MemoryType.COMBAT,
                                  f"Confirmed elimination of {self.context.variables.get('TARGET_NAME', 'opponent')}",
                                  0.7, ["kill", "verified"], "dcaptn")

    def _verify_opponent_defeated(self):
        target_id = self.context.variables.get("TARGET_ID") or self.context.observations.get("opponent_id")
        cv = self.combat_view
        if cv is not None:
            defeated = cv.is_defeated(target_id)
            source = "combat_view"
        else:
            defeated = float(self.context.observations.get("enemy_health", 1.0) or 0.0) <= 0
            source = "observations"
        self.context.variables["OPPONENT_DEFEATED"] = defeated
        self.context.variables["VERIFY_DEFEAT_SOURCE"] = source

    # ------------------------------------------------- team coordination (2E)
    def _share_discovery(self):
        kind = str(self.context.variables.get("DISCOVERY_KIND", "general"))
        detail = str(self.context.variables.get("DISCOVERY_DETAIL", ""))
        if self.squad is not None:
            self.squad.share_discovery(self._warrior_id(), kind, detail)
        self.context.variables["DISCOVERY_SHARED"] = True
        self.context.variables["DISCOVERY_KIND"] = kind

    def _share_target(self):
        target_id = self.context.variables.get("TARGET_ID") or self.context.observations.get("opponent_id")
        priority = int(self.context.variables.get("TARGET_PRIORITY_VALUE", 0) or 0)
        if target_id and self.squad is not None:
            self.squad.share_target(self._warrior_id(), str(target_id), priority)
        self.context.variables["TARGET_SHARED"] = bool(target_id)

    def _share_threat(self):
        threat_id = self.context.variables.get("THREAT_ID") or self.context.observations.get("opponent_id")
        severity = float(self.context.variables.get("THREAT_LEVEL", 0.0) or 0.0)
        if threat_id and self.squad is not None:
            self.squad.share_threat(self._warrior_id(), str(threat_id), severity)
        self.context.variables["THREAT_SHARED"] = bool(threat_id)

    def _request_support(self):
        reason = str(self.context.variables.get("SUPPORT_REASON", "assistance"))
        if self.squad is not None:
            self.squad.request_support(self._warrior_id(), reason)
        self.context.variables["SUPPORT_REQUESTED"] = True

    def _assist_ally(self):
        self._check_ally_health()
        if int(self.context.variables.get("ALLIES_IN_DANGER", 0) or 0) > 0:
            self.context.variables["ACTION"] = "block"
            self.context.variables["ASSISTING_ALLY"] = True
            self.context.decisions.append({"action": "block", "reason": "assist_ally"})
        else:
            self.context.variables["ASSISTING_ALLY"] = False

    def _regroup_team(self):
        if self.squad is not None:
            self.squad.formation = "regroup"
        self.context.variables["REGROUPED"] = True
        self.context.variables["ACTION"] = "hold"

    def _formation_move(self):
        formation = str(self.context.variables.get("FORMATION", "line")).lower()
        valid = {"line", "wedge", "column", "circle", "regroup", "scatter"}
        if formation not in valid:
            raise ValueError(f"Invalid formation: {formation}")
        if self.squad is not None:
            self.squad.formation = formation
        self.context.variables["FORMATION"] = formation

    def _protect_rear(self):
        self.context.variables["PROTECTING_REAR"] = True
        self.context.variables["ACTION"] = "block"

    def _check_team_integrity(self):
        squad = self.squad
        if squad is not None:
            total = squad.member_count()
            alive = squad.alive_member_count()
            self.context.variables["TEAM_INTEGRITY"] = alive
            self.context.variables["TEAM_MEMBER_COUNT"] = total
            self.context.variables["TEAM_COMPLETE"] = total > 0 and alive == total
            return
        self.context.variables["TEAM_INTEGRITY"] = 1 + int(self.context.observations.get("ally_count", 0) or 0)
        self.context.variables["TEAM_COMPLETE"] = True

    def _elect_team_leader(self):
        if self.warrior is None:
            raise ValueError("Cannot elect a leader without a warrior")
        if self.squad is not None and self.warrior.id in self.squad.member_status:
            self.squad.elect_leader(self.warrior.id)
        self.context.variables["TEAM_LEADER"] = self.warrior.id
        self.context.variables["LEADER_ELECTED"] = True

    def _update_team_knowledge(self):
        key = str(self.context.variables.get("KNOWLEDGE_KEY", "general"))
        value = self.context.variables.get("KNOWLEDGE_VALUE", True)
        if self.squad is not None:
            self.squad.update_knowledge(self._warrior_id(), key, value)
        self.context.variables["KNOWLEDGE_UPDATED"] = True

    # --------------------------------------------------- raid / exploration (2F)
    def _start_raid(self):
        if self.squad is not None:
            self.squad.update_knowledge(self._warrior_id(), "raid_active", True)
            self.squad.extraction_status = "none"
        self.context.variables["RAID_ACTIVE"] = True
        self.context.variables["RAID_PHASE"] = "started"

    def _scan_raid_area(self):
        obs = self.context.observations
        enemy_count = int(obs.get("enemy_count", 0) or 0)
        threats = enemy_count > 0
        self.context.variables["THREATS_DETECTED"] = threats
        self.context.variables["THREAT_COUNT"] = enemy_count
        traps = bool(obs.get("traps_detected", self._raid_key("traps_detected", False)))
        loot = bool(obs.get("loot_detected", self._raid_key("loot_detected", False)))
        route = bool(obs.get("extraction_route_clear", self._raid_key("extraction_route_clear", True)))
        if self.squad is not None:
            wid = self._warrior_id()
            self.squad.update_knowledge(wid, "traps_detected", traps)
            self.squad.update_knowledge(wid, "loot_detected", loot)
            self.squad.update_knowledge(wid, "extraction_route_clear", route)
            if threats:
                self.squad.share_threat(wid, str(obs.get("opponent_id") or "unknown"),
                                        float(self.context.variables.get("THREAT_LEVEL", 0.0) or 0.0))
        self.context.variables["TRAPS_DETECTED"] = traps
        self.context.variables["LOOT_DETECTED"] = loot
        self.context.variables["RAID_PHASE"] = "scanned"

    def _identify_raid_objectives(self):
        objectives = []
        if int(self.context.variables.get("THREAT_COUNT", self.context.observations.get("enemy_count", 0)) or 0) > 0:
            objectives.append("eliminate_threats")
        if bool(self.context.variables.get("LOOT_DETECTED", self._raid_key("loot_detected", False))):
            objectives.append("collect_loot")
        if bool(self.context.variables.get("TRAPS_DETECTED", self._raid_key("traps_detected", False))):
            objectives.append("disarm_traps")
        objectives.append("verify_area_secure")
        self.context.variables["RAID_OBJECTIVES"] = objectives
        self.context.variables["OBJECTIVES_IDENTIFIED"] = True

    def _detect_traps(self):
        traps = bool(self.context.observations.get("traps_detected", self._raid_key("traps_detected", False)))
        self.context.variables["TRAPS_DETECTED"] = traps
        if self.squad is not None:
            self.squad.update_knowledge(self._warrior_id(), "traps_detected", traps)

    def _detect_hidden_loot(self):
        obs = self.context.observations
        loot = bool(obs.get("loot_detected", self._raid_key("loot_detected", False)))
        rarity = str(obs.get("loot_rarity", self._raid_key("loot_rarity", "Unknown")))
        self.context.variables["LOOT_DETECTED"] = loot
        self.context.variables["LOOT_RARITY"] = rarity
        if self.squad is not None:
            wid = self._warrior_id()
            self.squad.update_knowledge(wid, "loot_detected", loot)
            self.squad.update_knowledge(wid, "loot_rarity", rarity)

    def _evaluate_loot_value(self):
        """Composite loot valuation across rarity, value, weight, capacity,
        usefulness, quest relevance, collection risk and team needs. Loot never
        overrides an active combat emergency."""
        v = self.context.variables
        rarity = str(v.get("LOOT_RARITY", self._raid_key("loot_rarity", "Unknown")))
        if rarity not in self.LOOT_BASE_VALUE:
            rarity = "Unknown"
        base = self.LOOT_BASE_VALUE[rarity]
        weight = float(v.get("LOOT_WEIGHT", 1.0) or 1.0)
        usefulness = float(v.get("LOOT_USEFULNESS", 0.5) or 0.5)
        quest_relevant = bool(v.get("LOOT_QUEST_RELEVANT", False))
        risk = float(v.get("LOOT_RISK", 0.0) or 0.0)
        team_needs = float(v.get("TEAM_NEEDS", 0.5) or 0.5)
        capacity_ok = True
        if self.warrior:
            capacity_ok = sum(self.warrior.inventory.values()) < self.MAX_INVENTORY_ITEMS
        combat_active = (bool(v.get("THREATS_DETECTED", False))
                         or int(v.get("THREAT_COUNT", self.context.observations.get("enemy_count", 0)) or 0) > 0
                         or bool(self.context.observations.get("enemy_near")))
        score = base * (0.5 + usefulness) * (1.25 if quest_relevant else 1.0) * (1.0 + team_needs * 0.5)
        score -= risk * 10.0
        if not capacity_ok:
            score *= 0.25
        worth = (score > 0) and capacity_ok and not combat_active
        v["LOOT_VALUE"] = round(score, 2)
        v["LOOT_CATEGORY"] = rarity
        v["LOOT_CAPACITY_OK"] = capacity_ok
        v["LOOT_COMBAT_SUSPENDED"] = combat_active
        v["LOOT_WORTH_COLLECTING"] = worth
        if self.squad is not None:
            wid = self._warrior_id()
            self.squad.update_knowledge(wid, "loot_value", v["LOOT_VALUE"])
            self.squad.update_knowledge(wid, "loot_best_rarity", rarity)
            self.squad.update_knowledge(wid, "loot_worth_collecting", worth)

    def _collect_loot(self):
        """Collect loot ONLY if the area is safe and no combat emergency is active."""
        v = self.context.variables
        self._evaluate_loot_value()
        if not v.get("LOOT_WORTH_COLLECTING", False):
            v["LOOT_COLLECTED"] = False
            if v.get("LOOT_COMBAT_SUSPENDED"):
                v["LOOT_BLOCKED_REASON"] = "combat_active"
            elif not v.get("LOOT_CAPACITY_OK", True):
                v["LOOT_BLOCKED_REASON"] = "no_capacity"
            else:
                v["LOOT_BLOCKED_REASON"] = "not_worthwhile"
            return
        if self.warrior:
            item_id = str(v.get("LOOT_ITEM_ID", "raid_loot"))
            self.warrior.inventory[item_id] = self.warrior.inventory.get(item_id, 0) + 1
            self.warrior.inventory_items[item_id] = {
                "name": v.get("LOOT_NAME", f"{v.get('LOOT_CATEGORY', 'Unknown')} loot"),
                "item_type": "MISC", "rarity": v.get("LOOT_CATEGORY", "Unknown"),
                "value": v.get("LOOT_VALUE", 0.0), "weight": float(v.get("LOOT_WEIGHT", 1.0) or 1.0)}
        v["LOOT_COLLECTED"] = True
        if self.squad is not None:
            self.squad.record_loot({"rarity": v.get("LOOT_CATEGORY", "Unknown"),
                                    "value": v.get("LOOT_VALUE", 0.0), "by": self._warrior_id()})

    def _secure_area(self):
        """Declare the area secure ONLY after verifying all opponents are defeated."""
        v = self.context.variables
        cv = self.combat_view
        if cv is not None:
            secure = cv.all_defeated()
        else:
            secure = int(self.context.observations.get("enemy_count", 1) or 0) == 0
        v["AREA_SECURE"] = secure
        v["AREA_SECURE_VERIFIED"] = secure
        if self.squad is not None:
            self.squad.update_knowledge(self._warrior_id(), "area_safe", secure)
        v["RAID_PHASE"] = "secure" if secure else "engaged"

    def _check_extraction_route(self):
        route = bool(self.context.observations.get("extraction_route_clear",
                                                  self._raid_key("extraction_route_clear", True)))
        self.context.variables["EXTRACTION_ROUTE_CLEAR"] = route
        if self.squad is not None:
            self.squad.update_knowledge(self._warrior_id(), "extraction_route_clear", route)

    def _extract_team(self):
        v = self.context.variables
        route_clear = bool(v.get("EXTRACTION_ROUTE_CLEAR", self._raid_key("extraction_route_clear", True)))
        if self.squad is not None:
            self.squad.extraction_status = "in_progress" if route_clear else "blocked"
        v["EXTRACTION_INITIATED"] = route_clear
        v["RAID_PHASE"] = "extracting" if route_clear else "extraction_blocked"
        v["ACTION"] = "retreat"

    def _record_raid_result(self):
        v = self.context.variables
        result = {"success": bool(v.get("AREA_SECURE", False)),
                  "loot_value": float(v.get("LOOT_VALUE", 0.0) or 0.0),
                  "threats": int(v.get("THREAT_COUNT", 0) or 0), "by": self._warrior_id()}
        if self.squad is not None:
            self.squad.record_raid(result)
            self.squad.update_knowledge(self._warrior_id(), "raid_active", False)
        v["RAID_RESULT_RECORDED"] = True
        v["RAID_ACTIVE"] = False

    def _update_raid_knowledge(self):
        key = str(self.context.variables.get("RAID_KNOWLEDGE_KEY", "general"))
        value = self.context.variables.get("RAID_KNOWLEDGE_VALUE", True)
        if self.squad is not None:
            self.squad.update_knowledge(self._warrior_id(), key, value)
        self.context.variables["RAID_KNOWLEDGE_UPDATED"] = True

    # ------------------------------------------------------- structural safety
    def validate_structure(self, code: str) -> dict:
        """Detect structural problems WITHOUT executing the program: missing END,
        unknown RUN commands, invalid JUMP/GO TO/JUMP TO targets, undefined or
        duplicate function declarations, invalid SET syntax, unknown DO actions and
        unknown namespaced variables. Used by Warrior Studio validation.
        Returns {"valid": bool, "issues": [...], "labels": [...]}."""
        issues: list[dict] = []
        lines = []
        for raw in (code or "").splitlines():
            line = raw.split("#", 1)[0].rstrip()
            if line.strip():
                if line.strip().upper() == "ENDIF":
                    indent = len(line) - len(line.lstrip())
                    line = " " * indent + "END"
                lines.append((len(line) - len(line.lstrip()), line.strip()))
        labels: dict[str, int] = {}
        for i, (_, text) in enumerate(lines):
            m = re.fullmatch(r"([A-Za-z_][\w]*)\s*:", text)
            if m:
                labels[m.group(1).upper()] = i
        declared_functions: set[str] = set()
        for _, text in lines:
            m_fn = re.match(r"^SET\s+([A-Za-z_]\w*)\s*:\s*$", text, re.I)
            if m_fn:
                declared_functions.add(m_fn.group(1).upper())
        seen_functions: set[str] = set()
        if_stack: list[int] = []
        # Phase 7: OBSERVE <subject>: blocks own an indented CHECK body; those
        # lines are field selectors, not standalone instructions, so skip them.
        observe_body_lines: set[int] = set()
        for i, (indent, text) in enumerate(lines):
            if re.match(r"^OBSERVE\s+\w+\s*(LOOP\s*)?:", text, re.I):
                j = i + 1
                while j < len(lines) and lines[j][0] > indent:
                    observe_body_lines.add(j)
                    j += 1
        for i, (indent, text) in enumerate(lines):
            upper = text.upper()
            if i in observe_body_lines:
                continue
            if re.fullmatch(r"[A-Za-z_][\w]*\s*:", text):
                continue
            if upper in {"START", "ELSE", "END"}:
                if upper == "END":
                    if if_stack:
                        if_stack.pop()
                    else:
                        issues.append({"line": i + 1, "issue": "END without matching IF", "severity": "error"})
                elif upper == "ELSE" and not if_stack:
                    issues.append({"line": i + 1, "issue": "ELSE without matching IF", "severity": "error"})
                continue
            if upper.startswith("IF "):
                expr = re.sub(r"^IF\s+", "", text, flags=re.I).strip()
                has_then = bool(re.search(r"\s+THEN\s*$", expr, re.I))
                expr = re.sub(r"\s+THEN\s*$", "", expr, flags=re.I).strip()
                has_end = any(lines[j][0] == indent and lines[j][1].upper() == "END" for j in range(i + 1, len(lines)))
                if not (has_end or has_then):
                    issues.append({"line": i + 1, "issue": "IF without END or THEN", "severity": "error"})
                try:
                    self._evaluate_condition(expr, literal_mode="all")
                except (ValueError, TypeError) as e:
                    msg = str(e)
                    # Unknown variables and comparison-type errors (e.g. a runtime
                    # variable quoted as a literal during validation) are advisory;
                    # they resolve at execution time.
                    severity = ("warning" if "Unknown variable" in msg
                                or "not supported between" in msg else "error")
                    issues.append({"line": i + 1, "issue": msg, "severity": severity})
                if_stack.append(indent)
                continue
            if upper.startswith("ELSE IF "):
                if not if_stack:
                    issues.append({"line": i + 1, "issue": "ELSE IF without matching IF", "severity": "error"})
                expr = re.sub(r"^ELSE\s+IF\s+", "", text, flags=re.I).strip()
                expr = re.sub(r"\s+THEN\s*$", "", expr, flags=re.I).strip()
                try:
                    self._evaluate_condition(expr, literal_mode="all")
                except (ValueError, TypeError) as e:
                    msg = str(e)
                    severity = ("warning" if "Unknown variable" in msg
                                or "not supported between" in msg else "error")
                    issues.append({"line": i + 1, "issue": msg, "severity": severity})
                continue
            if upper.startswith("RUN "):
                op = text[4:].strip().split()[0].upper()
                if op not in self._ops and op not in declared_functions:
                    issues.append({"line": i + 1, "issue": f"Unknown command: {op}", "severity": "error"})
                continue
            if upper.startswith("JUMP "):
                rest = text[5:].strip()
                if re.match(r"^TO\s+", rest, re.I):
                    fname = re.sub(r"^TO\s+", "", rest, flags=re.I).strip().upper()
                    if fname not in declared_functions:
                        issues.append({"line": i + 1, "issue": f"Undefined function: {fname}", "severity": "error"})
                    continue
                target = rest.upper()
                if target not in labels:
                    issues.append({"line": i + 1, "issue": f"Invalid jump target: {target}", "severity": "error"})
                continue
            if re.match(r"^GO\s+TO\s+", text, re.I):
                fname = re.sub(r"^GO\s+TO\s+", "", text, flags=re.I).strip().upper()
                if fname not in declared_functions:
                    issues.append({"line": i + 1, "issue": f"Undefined function: {fname}", "severity": "error"})
                continue
            m_fn = re.match(r"^SET\s+([A-Za-z_]\w*)\s*:\s*$", text, re.I)
            if m_fn:
                name = m_fn.group(1)
                if name.upper() in self._RESERVED_FUNCTION_NAMES:
                    issues.append({"line": i + 1, "issue": f"Function name '{name}' is reserved", "severity": "error"})
                elif name.upper() in self._ops:
                    issues.append({"line": i + 1, "issue": f"Function name '{name}' collides with an operation", "severity": "error"})
                elif name.upper() in seen_functions:
                    issues.append({"line": i + 1, "issue": f"Duplicate function declaration: '{name}'", "severity": "error"})
                else:
                    seen_functions.add(name.upper())
                continue
            if upper.startswith("DO "):
                action = text[3:].strip().upper()
                if not action or action not in self.ACTION_ALIASES:
                    issues.append({"line": i + 1, "issue": f"Unknown DO action: {text[3:].strip()}", "severity": "error"})
                continue
            if upper.startswith("MAKE "):
                target = text[5:].strip()
                if not target:
                    issues.append({"line": i + 1, "issue": "MAKE requires a target", "severity": "error"})
                elif target.upper().startswith("DATA"):
                    # MAKE DATA FROM <subject> is valid (Phase 7); bare MAKE DATA is not.
                    if not re.match(r"^DATA\s+FROM\s+\w+", target, re.I):
                        issues.append({"line": i + 1, "issue": "MAKE DATA requires 'FROM <subject>'", "severity": "error"})
                continue
            # --- Phase 7: structured data & knowledge instructions ---
            if re.match(r"^OBSERVE\s+\w+\s*(LOOP\s*)?:", text, re.I):
                continue
            if re.match(r"^STORE\s+(TEMP|PERMANENT|GENE)\b", text, re.I):
                continue
            if re.match(r"^(USE|CHECK|UPDATE|FORGET|COMPARE|VALIDATE)\s+DATA\b", text, re.I):
                continue
            if upper.startswith("TAKE "):
                if not text[5:].strip():
                    issues.append({"line": i + 1, "issue": "TAKE requires a target", "severity": "error"})
                continue
            if upper.startswith("SET "):
                if not re.match(r"SET\s+([A-Za-z_]\w*)\s*=\s*(.+)$", text, re.I):
                    issues.append({"line": i + 1, "issue": f"Invalid SET syntax: {text}", "severity": "error"})
                continue
            if upper in self._ops or upper in {"WARRIOR:", "SEED:", "PERSONALITY:", "PRIORITY:"}:
                continue
            issues.append({"line": i + 1, "issue": f"Unknown instruction: {text}", "severity": "error"})
        while if_stack:
            issues.append({"line": len(lines), "issue": "Missing END for IF block", "severity": "error"})
            if_stack.pop()
        for label, idx in labels.items():
            if label not in self.SECTIONS:
                issues.append({"line": idx + 1, "issue": f"Non-standard section label: {label}:", "severity": "warning"})
        return {"valid": not any(i["severity"] == "error" for i in issues),
                "issues": issues, "labels": sorted(labels)}
