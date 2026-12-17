"""Single source of truth for the public ΔCaptN instruction reference.

Everything here is derived from the real interpreter: COMMANDS is built from the
live operation registry (``_runtime._ops``), and CONDITIONS / VARIABLES describe
the condition aliases and namespace fields the interpreter actually evaluates.
Nothing is a stub or a guess — adding a command to the registry makes it appear
in COMMANDS automatically.
"""
from INTERPRETER.dcaptn import ΔCaptNInterpreter

_CATEGORIES = {
    "OBSERVE": "perception", "SCAN_ENVIRONMENT": "perception", "NEURAL_DECIDE": "brain", "DETECT_THREATS": "perception",
    "DETECT_ALLIES": "team", "IDENTIFY_ALLIES": "team", "EVALUATE_TEAM_STATUS": "team",
    "PRIORITIZE_TEAM_SURVIVAL": "team", "EVALUATE_COORDINATION": "team",
    "ANALYZE": "analysis", "ANALYZE_OPPONENT": "analysis", "ANALYZE_BEHAVIOR": "analysis",
    "ANALYZE_MOVEMENT": "analysis", "ANALYZE_ATTACK_PATTERNS": "analysis", "ANALYZE_WEAKNESSES": "analysis",
    "PREDICT_NEXT_ACTION": "analysis", "LEARN": "learning", "REVIEW_MEMORY": "memory",
    "CONSOLIDATE_MEMORY": "memory", "IDENTIFY_IMPROVEMENTS": "memory", "IDENTIFY_PATTERNS": "memory",
    "STORE_PATTERN": "memory", "SAVE_EXPERIENCE": "memory", "STORE_MEMORY": "memory",
    "EXECUTE_ATTACK": "combat", "ATTACK": "combat", "EXECUTE_DEFENSE": "combat", "BLOCK": "combat",
    "DEFEND": "combat", "DODGE": "combat", "MAGIC": "combat", "RETREAT": "combat", "SURVIVE": "combat",
    "APPROACH": "movement", "EXPLORE": "movement", "REST": "survival", "RECOVER": "survival", "MOVE_UP": "movement", "MOVE_DOWN": "movement",
    "MOVE_LEFT": "movement", "MOVE_RIGHT": "movement", "CONTINUE_EXPLORATION": "movement",
    "INSPECT_GENOME": "genetics", "ANALYZE_GENETIC_TRAITS": "genetics", "EVALUATE_MUTATIONS": "genetics",
    "EVALUATE_EVOLUTION": "genetics", "VALIDATE_MUTATION": "genetics", "PRESERVE_LINEAGE": "genetics",
    "RECORD_EVOLUTION": "evolution", "SELF_ANALYZE": "evolution", "UPDATE_CORE": "evolution",
    "CHECK_HEALTH": "survival", "EVALUATE_HEALTH": "survival", "EVALUATE_POSITION": "survival", "CHECK_STAMINA": "survival",
    "EVALUATE_STAMINA": "survival", "SEEK_SAFETY": "survival", "SEEK_SAFE_POSITION": "survival",
    "EMERGENCY_SURVIVAL": "survival", "CHECK_INVENTORY": "inventory", "CHECK_EQUIPMENT": "inventory",
    # --- Raid combat doctrine (2D) ---
    "FINISH_OPPONENT": "raid_combat", "SELECT_TARGET": "raid_combat", "PRIORITIZE_TARGET": "raid_combat",
    "PROTECT_ALLY": "raid_combat", "INTERCEPT_ATTACK": "raid_combat", "HOLD_POSITION": "raid_combat",
    "MAINTAIN_DISTANCE": "raid_combat", "FLANK_OPPONENT": "raid_combat", "EXECUTE_COMBO": "raid_combat",
    "CHECK_TARGET_HEALTH": "raid_combat", "CHECK_ALLY_HEALTH": "raid_combat", "EVALUATE_THREAT_LEVEL": "raid_combat",
    "CONFIRM_KILL": "raid_combat", "VERIFY_OPPONENT_DEFEATED": "raid_combat",
    # --- Team coordination (2E) ---
    "SHARE_DISCOVERY": "team", "SHARE_TARGET": "team", "SHARE_THREAT": "team", "REQUEST_SUPPORT": "team",
    "ASSIST_ALLY": "team", "REGROUP_TEAM": "team", "FORMATION_MOVE": "team", "PROTECT_REAR": "team",
    "CHECK_TEAM_INTEGRITY": "team", "ELECT_TEAM_LEADER": "team", "UPDATE_TEAM_KNOWLEDGE": "team",
    # --- Raid / exploration (2F) ---
    "START_RAID": "raid", "SCAN_RAID_AREA": "raid", "IDENTIFY_RAID_OBJECTIVES": "raid", "DETECT_TRAPS": "raid",
    "DETECT_HIDDEN_LOOT": "raid", "EVALUATE_LOOT_VALUE": "raid", "COLLECT_LOOT": "raid", "SECURE_AREA": "raid",
    "CHECK_EXTRACTION_ROUTE": "raid", "EXTRACT_TEAM": "raid", "RECORD_RAID_RESULT": "raid", "UPDATE_RAID_KNOWLEDGE": "raid",
}
_DESCRIPTIONS = {
    "OBSERVE": "Capture the Warrior's current observations.",
    "NEURAL_DECIDE": "Use this Warrior's inherited neural network to select an action for the current tick.",
    "ANALYZE": "Derive threat and opponent indicators from observations.",
    "LEARN": "Record an experience in the Warrior's persistent memory.",
    "ATTACK": "Choose an attack action for the current simulation tick.",
    "APPROACH": "Move toward the nearest opponent.",
    "RETREAT": "Move away from the nearest opponent.",
    "UPDATE_CORE": "Record a proposed CORE update; it does not rewrite immutable source code.",
    "HALT_EXECUTION": "Stop the current program execution safely.",
    "JUMP": "Resume at a named section on the next execution tick.",
    # --- Raid combat doctrine (2D) ---
    "FINISH_OPPONENT": "Attack the weakest/most threatening opponent to end the engagement; sets TARGET_* and ACTION=attack.",
    "SELECT_TARGET": "Pick the highest-priority target from the combat view; sets TARGET_PRIORITY and TARGET_COUNT.",
    "PRIORITIZE_TARGET": "Analyze and rank targets by threat; sets TARGET_PRIORITY and TARGET_COUNT.",
    "PROTECT_ALLY": "Shield an ally in danger; sets PROTECTING_ALLY_ID/NAME and ACTION=block.",
    "INTERCEPT_ATTACK": "Step in to block an incoming attack against an ally; sets INTERCEPTING and ACTION=block.",
    "HOLD_POSITION": "Hold the current position instead of advancing; sets HOLDING_POSITION and ACTION=hold.",
    "MAINTAIN_DISTANCE": "Keep a safe range from the nearest opponent; sets MAINTAINING_DISTANCE.",
    "FLANK_OPPONENT": "Move to a flanking position against the target opponent.",
    "EXECUTE_COMBO": "Execute a multi-hit attack sequence on the selected target.",
    "CHECK_TARGET_HEALTH": "Read the selected target's health; sets TARGET_HEALTH and TARGET_HEALTH_PERCENT.",
    "CHECK_ALLY_HEALTH": "Read the health of allies; sets ALLY_HEALTH and ALLIES_IN_DANGER.",
    "EVALUATE_THREAT_LEVEL": "Compute the threat level of the nearest opponent; sets THREAT_LEVEL.",
    "CONFIRM_KILL": "Confirm that the engaged opponent is defeated before declaring it dead.",
    "VERIFY_OPPONENT_DEFEATED": "Verify the opponent's real state before marking it defeated; never trusts a issued attack.",
    # --- Team coordination (2E) ---
    "SHARE_DISCOVERY": "Publish a discovery to the shared team memory without touching personal memory.",
    "SHARE_TARGET": "Publish the selected target to the team so allies focus the same enemy.",
    "SHARE_THREAT": "Publish an observed threat to the team's shared enemy intelligence.",
    "REQUEST_SUPPORT": "Ask the squad for support; sets SUPPORT_REQUESTED and SUPPORT_REASON.",
    "ASSIST_ALLY": "Move to assist an ally under attack; sets ASSISTING_ALLY.",
    "REGROUP_TEAM": "Reform the squad formation; sets REGROUPED and ACTION=hold.",
    "FORMATION_MOVE": "Adopt a named formation (line/wedge/column/circle/regroup/scatter).",
    "PROTECT_REAR": "Cover the squad's rear; sets PROTECTING_REAR and ACTION=block.",
    "CHECK_TEAM_INTEGRITY": "Verify all members are present and alive; sets TEAM_INTEGRITY, TEAM_MEMBER_COUNT, TEAM_COMPLETE.",
    "ELECT_TEAM_LEADER": "Elect a squad leader; sets TEAM_LEADER and LEADER_ELECTED.",
    "UPDATE_TEAM_KNOWLEDGE": "Store a key/value in the shared team memory; sets KNOWLEDGE_KEY and KNOWLEDGE_VALUE.",
    # --- Raid / exploration (2F) ---
    "START_RAID": "Begin a raid; sets RAID_ACTIVE and RAID_PHASE=started.",
    "SCAN_RAID_AREA": "Scan the raid area for threats, traps and loot; shares results to the squad.",
    "IDENTIFY_RAID_OBJECTIVES": "Derive raid objectives (eliminate_threats/collect_loot/verify_extraction).",
    "DETECT_TRAPS": "Detect traps in the raid area; sets TRAPS_DETECTED.",
    "DETECT_HIDDEN_LOOT": "Detect hidden loot and its rarity; sets LOOT_DETECTED and LOOT_RARITY.",
    "EVALUATE_LOOT_VALUE": "Evaluate loot value from rarity, weight, capacity and team needs.",
    "COLLECT_LOOT": "Collect loot only when the area is secure; suspended while combat is active.",
    "SECURE_AREA": "Declare the area secure only after opponents are verified defeated.",
    "CHECK_EXTRACTION_ROUTE": "Verify the extraction route is clear; sets EXTRACTION_ROUTE_CLEAR.",
    "EXTRACT_TEAM": "Extract the whole squad; sets EXTRACTION_INITIATED and ACTION=retreat, or blocks if unsafe.",
    "RECORD_RAID_RESULT": "Record the raid outcome in squad raid history.",
    "UPDATE_RAID_KNOWLEDGE": "Store raid knowledge in the shared team memory.",
}

_runtime = ΔCaptNInterpreter()
COMMANDS = {
    name: {"syntax": f"RUN {name}", "description": _DESCRIPTIONS.get(name, f"Execute the {name.lower().replace('_', ' ')} operation."),
           "category": _CATEGORIES.get(name, "system")}
    for name in sorted(_runtime._ops)
}
COMMANDS.update({
    "START": {"syntax": "START:", "description": "Program entry label.", "category": "structure"},
    "SET": {"syntax": "SET variable = value", "description": "Assign a variable or a safe arithmetic expression.", "category": "core"},
    "RUN": {"syntax": "RUN INSTRUCTION", "description": "Execute a registered ΔCaptN operation.", "category": "core"},
    "CHECK": {"syntax": "CHECK condition", "description": "Evaluate a condition and store CHECK_RESULT.", "category": "core"},
    "IF": {"syntax": "IF condition THEN ... ELSE ... END", "description": "Conditional execution; indented legacy IF blocks are also supported.", "category": "control_flow"},
    "ELSE": {"syntax": "ELSE", "description": "Alternative branch of an IF block.", "category": "control_flow"},
    "END": {"syntax": "END", "description": "Close an IF block.", "category": "control_flow"},
    "REPEAT": {"syntax": "REPEAT count", "description": "Repeat the following indented block up to 50 times.", "category": "control_flow"},
    "JUMP": {"syntax": "JUMP SECTION_NAME", "description": "Resume at a section on the next simulation tick.", "category": "control_flow"},
})

# --- Behavioral Language 2.0: function & behavioral instructions --------------
# These are first-class ΔCaptN instructions handled by the interpreter dispatch,
# but they are NOT RUN-able operations, so they are deliberately kept OUT of
# COMMANDS (which mirrors the live operation registry + structural keywords).
# They are documented here as the public behavioral-language specification.
BEHAVIORAL_SYNTAX = {
    "FUNCTION DECLARATION": {
        "syntax": "SET function_name:  (indented body)",
        "description": "Declare a named, reusable function. The body may contain actions, conditions and calls to other functions.",
        "category": "functions",
    },
    "RUN FUNCTION": {
        "syntax": "RUN function_name",
        "description": "Call a declared function and return to the caller when it completes. A bounded call stack prevents uncontrolled recursion.",
        "category": "functions",
    },
    "GO TO": {
        "syntax": "GO TO function_name",
        "description": "Transfer execution to a function; does NOT automatically return to the previous function.",
        "category": "control_flow",
    },
    "JUMP TO": {
        "syntax": "JUMP TO function_name",
        "description": "Unconditional control-flow transfer to a function; resets the call stack to avoid stack corruption.",
        "category": "control_flow",
    },
    "DO": {
        "syntax": "DO action",
        "description": "Perform an available game action (e.g. DO ATTACK, DO BLOCK). Unknown actions raise an error.",
        "category": "behavior",
    },
    "MAKE": {
        "syntax": "MAKE target",
        "description": "Create a named behavioral construct (strategy). MAKE DATA FROM <subject> belongs to the knowledge system and builds a structured record instead.",
        "category": "behavior",
    },
    "TAKE": {
        "syntax": "TAKE value",
        "description": "Acquire or retrieve an available resource or value; distinguishes resource acquisition from reading variables.",
        "category": "behavior",
    },
    "ELSE IF": {
        "syntax": "ELSE IF condition",
        "description": "Additional conditional branch of an IF block; only the first true branch runs.",
        "category": "control_flow",
    },
    # --- Behavioral Language 2.0 (Phase 7): structured data & knowledge system ---
    # These are first-class interpreter instructions handled by the dispatch, but
    # they are NOT RUN-able operations, so they stay OUT of COMMANDS (which mirrors
    # the live operation registry). Documented here as the public specification.
    "OBSERVE BLOCK": {
        "syntax": "OBSERVE subject:  (indented CHECK lines)   |   OBSERVE subject LOOP:",
        "description": "Collect structured observations of a subject into a bundle. The LOOP variant repeats collection up to a bounded number of times so repeated findings can raise confidence. An observation is a learning event, never automatically stored knowledge.",
        "category": "knowledge",
    },
    "MAKE DATA": {
        "syntax": "MAKE DATA FROM subject",
        "description": "Build a DataRecord from the subject's observation bundle. Requires a prior OBSERVE block for that subject; confidence rises with repeated confirmation.",
        "category": "knowledge",
    },
    "STORE": {
        "syntax": "STORE TEMP|PERMANENT|GENE name",
        "description": "Commit the pending record to a knowledge layer. TEMP is transient and scoped; PERMANENT persists on the Warrior; GENE requires explicit validation plus a confidence threshold before it is written to the genome (checksum re-sealed).",
        "category": "knowledge",
    },
    "USE DATA": {
        "syntax": "USE DATA name",
        "description": "Load a stored record into variables so its fields can be read by later conditions.",
        "category": "knowledge",
    },
    "CHECK DATA": {
        "syntax": "CHECK DATA name[.field]",
        "description": "Test a record's existence or a field's truthiness; stores CHECK_RESULT and DATA_CHECK_VALUE.",
        "category": "knowledge",
    },
    "UPDATE DATA": {
        "syntax": "UPDATE DATA name [field=value ...]",
        "description": "Update a record's fields; each update re-confirms it and raises confidence (bounded at 1.0).",
        "category": "knowledge",
    },
    "FORGET DATA": {
        "syntax": "FORGET DATA name [layer]",
        "description": "Remove a record from memory, optionally scoped to a single layer.",
        "category": "knowledge",
    },
    "COMPARE DATA": {
        "syntax": "COMPARE DATA a b",
        "description": "Compare two records (or a record and a literal); stores DATA_COMPARE_RESULT and DATA_COMPARE_EQUAL.",
        "category": "knowledge",
    },
    "VALIDATE DATA": {
        "syntax": "VALIDATE DATA name",
        "description": "Mark a record validated — the prerequisite for a controlled knowledge-to-genome (GENE) conversion.",
        "category": "knowledge",
    },
}

# Condition aliases the interpreter actually evaluates (booleans). These are the
# names usable directly in IF conditions, plus the comparison operators.
CONDITION_ALIASES = {
    "ENEMY_NEAR": "An enemy is near (observation-driven).",
    "UNDER_ATTACK": "The Warrior is under attack.",
    "HEALTH_LOW": "Health percent is below 30.",
    "HEALTH_CRITICAL": "Health percent is 25 or lower.",
    "HEALTH_DANGER": "Health percent is 40 or lower.",
    "STAMINA_LOW": "Stamina is 20 or lower.",
    "OUTNUMBERED": "More enemies than allies+1.",
    "TEAM_OUTNUMBERED": "More enemies than allies.",
    "WEAPON_AVAILABLE": "A weapon is available.",
    "POSITION_UNSAFE": "The current position is not safe.",
    "EMPTY": "No enemies are present.",
    "AREA_SAFE": "The raid area is verified safe (no active threats).",
    "LOOT_DETECTED": "Loot has been detected in the area.",
    "ALLY_IN_DANGER": "At least one ally is in danger.",
    "OPPONENT_VULNERABLE": "The nearest opponent's health is below 30%.",
    "OPPONENT_DEFEATED": "The nearest opponent is verified defeated.",
    "OPPONENT_PRESENT": "An opponent is present (health>0 or count>0).",
    "TRAPS_DETECTED": "Traps have been detected in the area.",
    "EXTRACTION_ROUTE_CLEAR": "The extraction route is clear.",
    "THREAT_ACTIVE": "A threat is active (enemy near or under attack).",
    "RAID_ACTIVE": "A raid is currently active.",
}
CONDITION_OPERATORS = ["<=", ">=", "<", ">", "==", "!=", "AND", "OR", "NOT", "( )"]

# Namespaced variables the interpreter resolves (WARRIOR.x, TEAM.x, OPPONENT.x,
# ENVIRONMENT.x, LOOT.x). Field lists come from the live namespace builders.
VARIABLE_NAMESPACES = {
    "WARRIOR": ["id", "name", "health", "max_health", "health_percent", "stamina", "max_stamina",
                "stamina_percent", "mana", "max_mana", "is_alive", "position", "inventory_count",
                "equipment_count", "genome", "memory_count"],
    "OPPONENT": ["id", "name", "health", "health_percent", "distance", "count", "is_defeated",
                 "vulnerable", "threat_level"],
    "TEAM": ["member_count", "alive_count", "ally_in_danger", "leader_id", "formation",
             "extraction_status", "shared_knowledge_count", "threat_count", "raid_active"],
    "ENVIRONMENT": ["area_safe", "traps_detected", "loot_detected", "extraction_route_clear",
                    "threat_active", "enemy_count"],
    "LOOT": ["detected", "count", "value", "best_rarity", "capacity_ok", "worth_collecting"],
}
# WARRIOR.genome is a dict of trait names -> values; list the real trait names.
GENOME_TRAIT_NAMES = sorted(
    __import__("CORE.genome.genome", fromlist=["DEFAULT_TRAITS"]).DEFAULT_TRAITS
)

VARIABLES = {
    "namespaces": VARIABLE_NAMESPACES,
    "genome_traits": GENOME_TRAIT_NAMES,
    "examples": ["WARRIOR.health", "WARRIOR.stamina", "WARRIOR.genome.agility",
                 "TEAM.member_count", "TEAM.ally_in_danger", "OPPONENT.health",
                 "OPPONENT.distance", "OPPONENT.vulnerable", "ENVIRONMENT.area_safe", "LOOT.detected"],
}

EXAMPLES = {
    "adaptive": '''START:\nCORE:\n    SET identity = "ADAPTIVE_01"\n    SET survival_priority = 100\nPERCEPTION:\n    RUN OBSERVE\n    RUN ANALYZE\nSTRATEGY:\n    IF health_percent < 25 THEN\n        RUN RETREAT\n    ELSE\n        IF enemy_distance <= 1 THEN\n            RUN ATTACK\n        ELSE\n            RUN APPROACH\n        END\n    END\nLEARN:\n    RUN LEARN\nJUMP PERCEPTION''',
    "guardian": '''START:\nPERCEPTION:\n    RUN OBSERVE\n    RUN DETECT_THREATS\nSTRATEGY:\n    IF under_attack THEN\n        RUN BLOCK\n    ELSE\n        IF enemy_distance <= 1 THEN\n            RUN ATTACK\n        ELSE\n            RUN APPROACH\n        END\n    END\n    RUN LEARN\nJUMP PERCEPTION''',
    "scout": '''START:\nPERCEPTION:\n    RUN OBSERVE\n    RUN DETECT_RESOURCES\nSTRATEGY:\n    IF enemy_distance <= 1 THEN\n        RUN DODGE\n    ELSE\n        RUN EXPLORE\n    END\nLEARN:\n    RUN LEARN\nJUMP PERCEPTION''',
    "raider": '''START:\nPERCEPTION:\n    RUN OBSERVE\n    RUN SCAN_RAID_AREA\n    RUN DETECT_THREATS\nSTRATEGY:\n    IF ALLY_IN_DANGER THEN\n        RUN PROTECT_ALLY\n    ELSE\n        IF OPPONENT_VULNERABLE THEN\n            RUN FINISH_OPPONENT\n        ELSE\n            IF AREA_SAFE AND LOOT_DETECTED THEN\n                RUN COLLECT_LOOT\n            ELSE\n                RUN APPROACH\n            END\n        END\n    END\nLEARN:\n    RUN LEARN\nJUMP PERCEPTION''',
}

# --- Isolated research modes (discoverable via the command wiki) -------------
# Genome Discovery is an ISOLATED AI research mode. It is documented here so it is
# discoverable from the command reference, but it is deliberately NOT part of the
# ΔCaptN command registry: it never runs against live world state. The only crossing
# from AI research into the real game is the explicit, gated import-to-ludus action.
RESEARCH_MODES = {
    "genome_discovery": {
        "name": "Genome Discovery",
        "description": ("Isolated AI research mode that farms machine-produced genomes via an "
                        "LLM (OpenAI-compatible: LM Studio or OpenRouter). Fully isolated from the "
                        "live game; a discovered genome can be explicitly imported into the Ludus."),
        "isolation": "genome_discovery",
        "llm": {
            "protocol": "OpenAI-compatible /chat/completions",
            "presets": ["lmstudio", "openrouter"],
            "default_preset": "lmstudio",
            "env": ["GENOME_DISCOVERY_LLM_PROVIDER", "GENOME_DISCOVERY_LLM_BASE_URL",
                    "GENOME_DISCOVERY_LLM_MODEL", "GENOME_DISCOVERY_LLM_API_KEY"],
        },
        "deterministic_option": True,  # explicit opt-in, never a silent fallback
        "endpoints": {
            "status": "GET /api/genome-discovery/status",
            "farm": "POST /api/genome-discovery/farm",
            "results": "GET /api/genome-discovery/results",
            "import_to_ludus": "POST /api/genome-discovery/import-to-ludus",
        },
        "bridge": ("The only crossing from AI research into the live game is the explicit "
                   "import-to-ludus action; it is gated and records genome-discovery provenance."),
    },
}


def discover_research_modes() -> dict:
    """Discoverable entry point for isolated research modes (command wiki)."""
    return RESEARCH_MODES