# ΔCaptN Command Reference — BLACK LOOTERS Expansion


Generated directly from the interpreter's command registry (`ΔCaptNInterpreter._ops`). Total registered operations: **132**.


Every `RUN` instruction resolves through this registry; a command that is not listed here cannot be executed.


## core (3)

| Command | Syntax | Description |
|---|---|---|
| `CHECK` | `CHECK condition` | Evaluate a condition and store CHECK_RESULT. |
| `RUN` | `RUN INSTRUCTION` | Execute a registered ΔCaptN operation. |
| `SET` | `SET variable = value` | Assign a variable or a safe arithmetic expression. |

## control_flow (5)

| Command | Syntax | Description |
|---|---|---|
| `ELSE` | `ELSE` | Alternative branch of an IF block. |
| `END` | `END` | Close an IF block. |
| `IF` | `IF condition THEN ... ELSE ... END` | Conditional execution; indented legacy IF blocks are also supported. |
| `JUMP` | `JUMP SECTION_NAME` | Resume at a section on the next simulation tick. |
| `REPEAT` | `REPEAT count` | Repeat the following indented block up to 50 times. |

## structure (1)

| Command | Syntax | Description |
|---|---|---|
| `START` | `START:` | Program entry label. |

## perception (3)

| Command | Syntax | Description |
|---|---|---|
| `DETECT_THREATS` | `RUN DETECT_THREATS` | Execute the detect threats operation. |
| `OBSERVE` | `RUN OBSERVE` | Capture the Warrior's current observations. |
| `SCAN_ENVIRONMENT` | `RUN SCAN_ENVIRONMENT` | Execute the scan environment operation. |

## analysis (7)

| Command | Syntax | Description |
|---|---|---|
| `ANALYZE` | `RUN ANALYZE` | Derive threat and opponent indicators from observations. |
| `ANALYZE_ATTACK_PATTERNS` | `RUN ANALYZE_ATTACK_PATTERNS` | Execute the analyze attack patterns operation. |
| `ANALYZE_BEHAVIOR` | `RUN ANALYZE_BEHAVIOR` | Execute the analyze behavior operation. |
| `ANALYZE_MOVEMENT` | `RUN ANALYZE_MOVEMENT` | Execute the analyze movement operation. |
| `ANALYZE_OPPONENT` | `RUN ANALYZE_OPPONENT` | Execute the analyze opponent operation. |
| `ANALYZE_WEAKNESSES` | `RUN ANALYZE_WEAKNESSES` | Execute the analyze weaknesses operation. |
| `PREDICT_NEXT_ACTION` | `RUN PREDICT_NEXT_ACTION` | Execute the predict next action operation. |

## brain (1)

| Command | Syntax | Description |
|---|---|---|
| `NEURAL_DECIDE` | `RUN NEURAL_DECIDE` | Use this Warrior's inherited neural network to select an action for the current tick. |

## combat (9)

| Command | Syntax | Description |
|---|---|---|
| `ATTACK` | `RUN ATTACK` | Choose an attack action for the current simulation tick. |
| `BLOCK` | `RUN BLOCK` | Execute the block operation. |
| `DEFEND` | `RUN DEFEND` | Execute the defend operation. |
| `DODGE` | `RUN DODGE` | Execute the dodge operation. |
| `EXECUTE_ATTACK` | `RUN EXECUTE_ATTACK` | Execute the execute attack operation. |
| `EXECUTE_DEFENSE` | `RUN EXECUTE_DEFENSE` | Execute the execute defense operation. |
| `MAGIC` | `RUN MAGIC` | Execute the magic operation. |
| `RETREAT` | `RUN RETREAT` | Move away from the nearest opponent. |
| `SURVIVE` | `RUN SURVIVE` | Execute the survive operation. |

## raid_combat (14)

| Command | Syntax | Description |
|---|---|---|
| `CHECK_ALLY_HEALTH` | `RUN CHECK_ALLY_HEALTH` | Read the health of allies; sets ALLY_HEALTH and ALLIES_IN_DANGER. |
| `CHECK_TARGET_HEALTH` | `RUN CHECK_TARGET_HEALTH` | Read the selected target's health; sets TARGET_HEALTH and TARGET_HEALTH_PERCENT. |
| `CONFIRM_KILL` | `RUN CONFIRM_KILL` | Confirm that the engaged opponent is defeated before declaring it dead. |
| `EVALUATE_THREAT_LEVEL` | `RUN EVALUATE_THREAT_LEVEL` | Compute the threat level of the nearest opponent; sets THREAT_LEVEL. |
| `EXECUTE_COMBO` | `RUN EXECUTE_COMBO` | Execute a multi-hit attack sequence on the selected target. |
| `FINISH_OPPONENT` | `RUN FINISH_OPPONENT` | Attack the weakest/most threatening opponent to end the engagement; sets TARGET_* and ACTION=attack. |
| `FLANK_OPPONENT` | `RUN FLANK_OPPONENT` | Move to a flanking position against the target opponent. |
| `HOLD_POSITION` | `RUN HOLD_POSITION` | Hold the current position instead of advancing; sets HOLDING_POSITION and ACTION=hold. |
| `INTERCEPT_ATTACK` | `RUN INTERCEPT_ATTACK` | Step in to block an incoming attack against an ally; sets INTERCEPTING and ACTION=block. |
| `MAINTAIN_DISTANCE` | `RUN MAINTAIN_DISTANCE` | Keep a safe range from the nearest opponent; sets MAINTAINING_DISTANCE. |
| `PRIORITIZE_TARGET` | `RUN PRIORITIZE_TARGET` | Analyze and rank targets by threat; sets TARGET_PRIORITY and TARGET_COUNT. |
| `PROTECT_ALLY` | `RUN PROTECT_ALLY` | Shield an ally in danger; sets PROTECTING_ALLY_ID/NAME and ACTION=block. |
| `SELECT_TARGET` | `RUN SELECT_TARGET` | Pick the highest-priority target from the combat view; sets TARGET_PRIORITY and TARGET_COUNT. |
| `VERIFY_OPPONENT_DEFEATED` | `RUN VERIFY_OPPONENT_DEFEATED` | Verify the opponent's real state before marking it defeated; never trusts a issued attack. |

## team (16)

| Command | Syntax | Description |
|---|---|---|
| `ASSIST_ALLY` | `RUN ASSIST_ALLY` | Move to assist an ally under attack; sets ASSISTING_ALLY. |
| `CHECK_TEAM_INTEGRITY` | `RUN CHECK_TEAM_INTEGRITY` | Verify all members are present and alive; sets TEAM_INTEGRITY, TEAM_MEMBER_COUNT, TEAM_COMPLETE. |
| `DETECT_ALLIES` | `RUN DETECT_ALLIES` | Execute the detect allies operation. |
| `ELECT_TEAM_LEADER` | `RUN ELECT_TEAM_LEADER` | Elect a squad leader; sets TEAM_LEADER and LEADER_ELECTED. |
| `EVALUATE_COORDINATION` | `RUN EVALUATE_COORDINATION` | Execute the evaluate coordination operation. |
| `EVALUATE_TEAM_STATUS` | `RUN EVALUATE_TEAM_STATUS` | Execute the evaluate team status operation. |
| `FORMATION_MOVE` | `RUN FORMATION_MOVE` | Adopt a named formation (line/wedge/column/circle/regroup/scatter). |
| `IDENTIFY_ALLIES` | `RUN IDENTIFY_ALLIES` | Execute the identify allies operation. |
| `PRIORITIZE_TEAM_SURVIVAL` | `RUN PRIORITIZE_TEAM_SURVIVAL` | Execute the prioritize team survival operation. |
| `PROTECT_REAR` | `RUN PROTECT_REAR` | Cover the squad's rear; sets PROTECTING_REAR and ACTION=block. |
| `REGROUP_TEAM` | `RUN REGROUP_TEAM` | Reform the squad formation; sets REGROUPED and ACTION=hold. |
| `REQUEST_SUPPORT` | `RUN REQUEST_SUPPORT` | Ask the squad for support; sets SUPPORT_REQUESTED and SUPPORT_REASON. |
| `SHARE_DISCOVERY` | `RUN SHARE_DISCOVERY` | Publish a discovery to the shared team memory without touching personal memory. |
| `SHARE_TARGET` | `RUN SHARE_TARGET` | Publish the selected target to the team so allies focus the same enemy. |
| `SHARE_THREAT` | `RUN SHARE_THREAT` | Publish an observed threat to the team's shared enemy intelligence. |
| `UPDATE_TEAM_KNOWLEDGE` | `RUN UPDATE_TEAM_KNOWLEDGE` | Store a key/value in the shared team memory; sets KNOWLEDGE_KEY and KNOWLEDGE_VALUE. |

## raid (12)

| Command | Syntax | Description |
|---|---|---|
| `CHECK_EXTRACTION_ROUTE` | `RUN CHECK_EXTRACTION_ROUTE` | Verify the extraction route is clear; sets EXTRACTION_ROUTE_CLEAR. |
| `COLLECT_LOOT` | `RUN COLLECT_LOOT` | Collect loot only when the area is secure; suspended while combat is active. |
| `DETECT_HIDDEN_LOOT` | `RUN DETECT_HIDDEN_LOOT` | Detect hidden loot and its rarity; sets LOOT_DETECTED and LOOT_RARITY. |
| `DETECT_TRAPS` | `RUN DETECT_TRAPS` | Detect traps in the raid area; sets TRAPS_DETECTED. |
| `EVALUATE_LOOT_VALUE` | `RUN EVALUATE_LOOT_VALUE` | Evaluate loot value from rarity, weight, capacity and team needs. |
| `EXTRACT_TEAM` | `RUN EXTRACT_TEAM` | Extract the whole squad; sets EXTRACTION_INITIATED and ACTION=retreat, or blocks if unsafe. |
| `IDENTIFY_RAID_OBJECTIVES` | `RUN IDENTIFY_RAID_OBJECTIVES` | Derive raid objectives (eliminate_threats/collect_loot/verify_extraction). |
| `RECORD_RAID_RESULT` | `RUN RECORD_RAID_RESULT` | Record the raid outcome in squad raid history. |
| `SCAN_RAID_AREA` | `RUN SCAN_RAID_AREA` | Scan the raid area for threats, traps and loot; shares results to the squad. |
| `SECURE_AREA` | `RUN SECURE_AREA` | Declare the area secure only after opponents are verified defeated. |
| `START_RAID` | `RUN START_RAID` | Begin a raid; sets RAID_ACTIVE and RAID_PHASE=started. |
| `UPDATE_RAID_KNOWLEDGE` | `RUN UPDATE_RAID_KNOWLEDGE` | Store raid knowledge in the shared team memory. |

## movement (7)

| Command | Syntax | Description |
|---|---|---|
| `APPROACH` | `RUN APPROACH` | Move toward the nearest opponent. |
| `CONTINUE_EXPLORATION` | `RUN CONTINUE_EXPLORATION` | Execute the continue exploration operation. |
| `EXPLORE` | `RUN EXPLORE` | Execute the explore operation. |
| `MOVE_DOWN` | `RUN MOVE_DOWN` | Execute the move down operation. |
| `MOVE_LEFT` | `RUN MOVE_LEFT` | Execute the move left operation. |
| `MOVE_RIGHT` | `RUN MOVE_RIGHT` | Execute the move right operation. |
| `MOVE_UP` | `RUN MOVE_UP` | Execute the move up operation. |

## survival (8)

| Command | Syntax | Description |
|---|---|---|
| `CHECK_HEALTH` | `RUN CHECK_HEALTH` | Execute the check health operation. |
| `CHECK_STAMINA` | `RUN CHECK_STAMINA` | Execute the check stamina operation. |
| `EMERGENCY_SURVIVAL` | `RUN EMERGENCY_SURVIVAL` | Execute the emergency survival operation. |
| `EVALUATE_HEALTH` | `RUN EVALUATE_HEALTH` | Execute the evaluate health operation. |
| `EVALUATE_POSITION` | `RUN EVALUATE_POSITION` | Execute the evaluate position operation. |
| `EVALUATE_STAMINA` | `RUN EVALUATE_STAMINA` | Execute the evaluate stamina operation. |
| `SEEK_SAFETY` | `RUN SEEK_SAFETY` | Execute the seek safety operation. |
| `SEEK_SAFE_POSITION` | `RUN SEEK_SAFE_POSITION` | Execute the seek safe position operation. |

## inventory (2)

| Command | Syntax | Description |
|---|---|---|
| `CHECK_EQUIPMENT` | `RUN CHECK_EQUIPMENT` | Execute the check equipment operation. |
| `CHECK_INVENTORY` | `RUN CHECK_INVENTORY` | Execute the check inventory operation. |

## memory (7)

| Command | Syntax | Description |
|---|---|---|
| `CONSOLIDATE_MEMORY` | `RUN CONSOLIDATE_MEMORY` | Execute the consolidate memory operation. |
| `IDENTIFY_IMPROVEMENTS` | `RUN IDENTIFY_IMPROVEMENTS` | Execute the identify improvements operation. |
| `IDENTIFY_PATTERNS` | `RUN IDENTIFY_PATTERNS` | Execute the identify patterns operation. |
| `REVIEW_MEMORY` | `RUN REVIEW_MEMORY` | Execute the review memory operation. |
| `SAVE_EXPERIENCE` | `RUN SAVE_EXPERIENCE` | Execute the save experience operation. |
| `STORE_MEMORY` | `RUN STORE_MEMORY` | Execute the store memory operation. |
| `STORE_PATTERN` | `RUN STORE_PATTERN` | Execute the store pattern operation. |

## learning (1)

| Command | Syntax | Description |
|---|---|---|
| `LEARN` | `RUN LEARN` | Record an experience in the Warrior's persistent memory. |

## genetics (6)

| Command | Syntax | Description |
|---|---|---|
| `ANALYZE_GENETIC_TRAITS` | `RUN ANALYZE_GENETIC_TRAITS` | Execute the analyze genetic traits operation. |
| `EVALUATE_EVOLUTION` | `RUN EVALUATE_EVOLUTION` | Execute the evaluate evolution operation. |
| `EVALUATE_MUTATIONS` | `RUN EVALUATE_MUTATIONS` | Execute the evaluate mutations operation. |
| `INSPECT_GENOME` | `RUN INSPECT_GENOME` | Execute the inspect genome operation. |
| `PRESERVE_LINEAGE` | `RUN PRESERVE_LINEAGE` | Execute the preserve lineage operation. |
| `VALIDATE_MUTATION` | `RUN VALIDATE_MUTATION` | Execute the validate mutation operation. |

## evolution (3)

| Command | Syntax | Description |
|---|---|---|
| `RECORD_EVOLUTION` | `RUN RECORD_EVOLUTION` | Execute the record evolution operation. |
| `SELF_ANALYZE` | `RUN SELF_ANALYZE` | Execute the self analyze operation. |
| `UPDATE_CORE` | `RUN UPDATE_CORE` | Record a proposed CORE update; it does not rewrite immutable source code. |

## system (27)

| Command | Syntax | Description |
|---|---|---|
| `CHECK_OPPONENT_LOOP` | `RUN CHECK_OPPONENT_LOOP` | Execute the check opponent loop operation. |
| `COUNTER` | `RUN COUNTER` | Execute the counter operation. |
| `DETECT_DANGERS` | `RUN DETECT_DANGERS` | Execute the detect dangers operation. |
| `DETECT_RESOURCES` | `RUN DETECT_RESOURCES` | Execute the detect resources operation. |
| `EVALUATE_DISTANCE` | `RUN EVALUATE_DISTANCE` | Execute the evaluate distance operation. |
| `EVALUATE_EQUIPMENT_REPLACEMENT` | `RUN EVALUATE_EQUIPMENT_REPLACEMENT` | Execute the evaluate equipment replacement operation. |
| `EVALUATE_EXPERIENCE` | `RUN EVALUATE_EXPERIENCE` | Execute the evaluate experience operation. |
| `EVALUATE_LOOT` | `RUN EVALUATE_LOOT` | Execute the evaluate loot operation. |
| `EVALUATE_RETREAT` | `RUN EVALUATE_RETREAT` | Execute the evaluate retreat operation. |
| `EVALUATE_RISK` | `RUN EVALUATE_RISK` | Execute the evaluate risk operation. |
| `EVALUATE_STRATEGY` | `RUN EVALUATE_STRATEGY` | Execute the evaluate strategy operation. |
| `EXECUTE` | `RUN EXECUTE` | Execute the execute operation. |
| `HALT_EXECUTION` | `RUN HALT_EXECUTION` | Stop the current program execution safely. |
| `IDENTIFY_RESOURCES` | `RUN IDENTIFY_RESOURCES` | Execute the identify resources operation. |
| `LOAD` | `RUN LOAD` | Execute the load operation. |
| `MAP_ENVIRONMENT` | `RUN MAP_ENVIRONMENT` | Execute the map environment operation. |
| `RECORD_COMBAT_RESULT` | `RUN RECORD_COMBAT_RESULT` | Execute the record combat result operation. |
| `RECORD_DISCOVERY` | `RUN RECORD_DISCOVERY` | Execute the record discovery operation. |
| `SAVE_GENOME` | `RUN SAVE_GENOME` | Execute the save genome operation. |
| `SAVE_HISTORY` | `RUN SAVE_HISTORY` | Execute the save history operation. |
| `SAVE_STRATEGY` | `RUN SAVE_STRATEGY` | Execute the save strategy operation. |
| `SCAN_TERRITORY` | `RUN SCAN_TERRITORY` | Execute the scan territory operation. |
| `SELECT_ALTERNATIVE_STRATEGY` | `RUN SELECT_ALTERNATIVE_STRATEGY` | Execute the select alternative strategy operation. |
| `UPDATE_KNOWLEDGE` | `RUN UPDATE_KNOWLEDGE` | Execute the update knowledge operation. |
| `VERIFY_GENOME` | `RUN VERIFY_GENOME` | Execute the verify genome operation. |
| `VERIFY_IDENTITY` | `RUN VERIFY_IDENTITY` | Execute the verify identity operation. |
| `VERIFY_LINEAGE` | `RUN VERIFY_LINEAGE` | Execute the verify lineage operation. |

## Condition System


### Boolean condition aliases (usable directly in `IF` / `CHECK`)

| Alias | Meaning |
|---|---|
| `ALLY_IN_DANGER` | At least one ally is in danger. |
| `AREA_SAFE` | The raid area is verified safe (no active threats). |
| `EMPTY` | No enemies are present. |
| `ENEMY_NEAR` | An enemy is near (observation-driven). |
| `EXTRACTION_ROUTE_CLEAR` | The extraction route is clear. |
| `HEALTH_CRITICAL` | Health percent is 25 or lower. |
| `HEALTH_DANGER` | Health percent is 40 or lower. |
| `HEALTH_LOW` | Health percent is below 30. |
| `LOOT_DETECTED` | Loot has been detected in the area. |
| `OPPONENT_DEFEATED` | The nearest opponent is verified defeated. |
| `OPPONENT_PRESENT` | An opponent is present (health>0 or count>0). |
| `OPPONENT_VULNERABLE` | The nearest opponent's health is below 30%. |
| `OUTNUMBERED` | More enemies than allies+1. |
| `POSITION_UNSAFE` | The current position is not safe. |
| `RAID_ACTIVE` | A raid is currently active. |
| `STAMINA_LOW` | Stamina is 20 or lower. |
| `TEAM_OUTNUMBERED` | More enemies than allies. |
| `THREAT_ACTIVE` | A threat is active (enemy near or under attack). |
| `TRAPS_DETECTED` | Traps have been detected in the area. |
| `UNDER_ATTACK` | The Warrior is under attack. |
| `WEAPON_AVAILABLE` | A weapon is available. |

### Comparison / logical operators

`<=` `>=` `<` `>` `==` `!=` `AND` `OR` `NOT` `( )`


Conditions support `AND`, `OR`, `NOT`, parentheses, nested `IF/ELSE/END`, numeric, boolean and string comparisons. Unknown variables raise a clear error instead of silently evaluating to false.


## Namespaced Variables


Resolve live state through the namespace snapshot (`WARRIOR.*`, `TEAM.*`, `OPPONENT.*`, `ENVIRONMENT.*`, `LOOT.*`).


### `WARRIOR`

`id`, `name`, `health`, `max_health`, `health_percent`, `stamina`, `max_stamina`, `stamina_percent`, `mana`, `max_mana`, `is_alive`, `position`, `inventory_count`, `equipment_count`, `genome`, `memory_count`


### `OPPONENT`

`id`, `name`, `health`, `health_percent`, `distance`, `count`, `is_defeated`, `vulnerable`, `threat_level`


### `TEAM`

`member_count`, `alive_count`, `ally_in_danger`, `leader_id`, `formation`, `extraction_status`, `shared_knowledge_count`, `threat_count`, `raid_active`


### `ENVIRONMENT`

`area_safe`, `traps_detected`, `loot_detected`, `extraction_route_clear`, `threat_active`, `enemy_count`


### `LOOT`

`detected`, `count`, `value`, `best_rarity`, `capacity_ok`, `worth_collecting`


### Genome traits (`WARRIOR.genome.<trait>`)

`adaptability`, `affinity`, `agility`, `charisma`, `control`, `cooperation`, `dominance`, `empathy`, `endurance`, `focus`, `instinct`, `intelligence`, `intuition`, `luck`, `memory`, `reserve`, `resilience`, `speed`, `strength`, `versatility`


Examples: `WARRIOR.health`, `WARRIOR.stamina`, `WARRIOR.genome.agility`, `TEAM.member_count`, `TEAM.ally_in_danger`, `OPPONENT.health`, `OPPONENT.distance`, `OPPONENT.vulnerable`, `ENVIRONMENT.area_safe`, `LOOT.detected`


## Execution Safety


- Maximum instructions per cycle: `500`
- Maximum log entries retained: `200`
- Execution timeout: opt-in via `EXECUTION_TIMEOUT_SECONDS` (deterministic by default).
- Invalid commands, jumps, sections, missing `END`, unknown variables and runaway loops are detected and reported, never allowed to freeze the game.

## Example Programs


### adaptive

```dcaptn
START:
CORE:
    SET identity = "ADAPTIVE_01"
    SET survival_priority = 100
PERCEPTION:
    RUN OBSERVE
    RUN ANALYZE
STRATEGY:
    IF health_percent < 25 THEN
        RUN RETREAT
    ELSE
        IF enemy_distance <= 1 THEN
            RUN ATTACK
        ELSE
            RUN APPROACH
        END
    END
LEARN:
    RUN LEARN
JUMP PERCEPTION
```


### guardian

```dcaptn
START:
PERCEPTION:
    RUN OBSERVE
    RUN DETECT_THREATS
STRATEGY:
    IF under_attack THEN
        RUN BLOCK
    ELSE
        IF enemy_distance <= 1 THEN
            RUN ATTACK
        ELSE
            RUN APPROACH
        END
    END
    RUN LEARN
JUMP PERCEPTION
```


### scout

```dcaptn
START:
PERCEPTION:
    RUN OBSERVE
    RUN DETECT_RESOURCES
STRATEGY:
    IF enemy_distance <= 1 THEN
        RUN DODGE
    ELSE
        RUN EXPLORE
    END
LEARN:
    RUN LEARN
JUMP PERCEPTION
```


### raider

```dcaptn
START:
PERCEPTION:
    RUN OBSERVE
    RUN SCAN_RAID_AREA
    RUN DETECT_THREATS
STRATEGY:
    IF ALLY_IN_DANGER THEN
        RUN PROTECT_ALLY
    ELSE
        IF OPPONENT_VULNERABLE THEN
            RUN FINISH_OPPONENT
        ELSE
            IF AREA_SAFE AND LOOT_DETECTED THEN
                RUN COLLECT_LOOT
            ELSE
                RUN APPROACH
            END
        END
    END
LEARN:
    RUN LEARN
JUMP PERCEPTION
```
