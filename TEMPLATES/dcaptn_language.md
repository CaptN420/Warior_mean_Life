# ΔCaptN.cn — Language Reference (current runtime)

ΔCaptN is the native behavior language used by Warriors. The interpreter accepts a controlled set of instructions; it does not evaluate Python, shell, arbitrary imports or filesystem commands.

## Program structure

Section labels organize a program and are not executable instructions:

```plaintext
START:
CORE:
MEMORY:
PERCEPTION:
ANALYSIS:
STRATEGY:
COMBAT:
LEARN:
EVOLUTION:
SAVE:
```

Additional labels can be created and targeted by `JUMP`.

## Core syntax

| Syntax | Meaning |
|---|---|
| `START:` | Conventional program entry label |
| `SET name = value` | Assign a number, string, boolean, variable or safe arithmetic expression |
| `RUN OPERATION` | Execute a registered runtime operation |
| `CHECK condition` | Evaluate a condition and store `CHECK_RESULT` |
| `IF condition THEN` | Begin a conditional block |
| `ELSE` | Alternative branch |
| `END` | Close an IF block |
| `REPEAT n` | Repeat the following indented block (maximum 50 repetitions) |
| `JUMP LABEL` | Yield and resume at a label on the next simulation tick |

Legacy indented conditionals are also accepted:

```plaintext
IF ENEMY_NEAR
    RUN ATTACK
```

For new programs, prefer explicit `THEN`, `ELSE` and `END` blocks.

## Conditions

Conditions support:

- Variables and boolean flags
- `==`, `!=`, `<`, `<=`, `>`, `>=`
- `AND`, `OR`, `NOT`
- Numeric expressions with `+`, `-`, `*`, `/`

Built-in observation flags include `ENEMY_NEAR`, `UNDER_ATTACK`, `HEALTH_LOW`, `WEAPON_AVAILABLE` and `EMPTY`.

Common observations include `enemy_distance`, `enemy_health`, `own_health`, `health_percent`, `stamina`, `mana`, `ally_count`, `enemy_count`, `position_x` and `position_y`.

## Registered RUN operations

### Perception and analysis

`OBSERVE`, `SCAN_ENVIRONMENT`, `NEURAL_DECIDE`, `DETECT_THREATS`, `DETECT_ALLIES`, `DETECT_RESOURCES`, `ANALYZE`, `ANALYZE_OPPONENT`, `ANALYZE_MOVEMENT`, `ANALYZE_ATTACK_PATTERNS`, `ANALYZE_WEAKNESSES`, `ANALYZE_BEHAVIOR`, `PREDICT_NEXT_ACTION`.

### Memory and learning

`LEARN`, `REVIEW_MEMORY`, `CONSOLIDATE_MEMORY`, `IDENTIFY_IMPROVEMENTS`, `IDENTIFY_PATTERNS`, `STORE_PATTERN`, `SAVE_EXPERIENCE`, `STORE_MEMORY`, `UPDATE_KNOWLEDGE`, `LOAD`.

### Combat and movement

`ATTACK`, `EXECUTE_ATTACK`, `BLOCK`, `DEFEND`, `EXECUTE_DEFENSE`, `DODGE`, `MAGIC`, `RETREAT`, `SURVIVE`, `SEEK_SAFETY`, `SEEK_SAFE_POSITION`, `EMERGENCY_SURVIVAL`, `APPROACH`, `EXPLORE`, `REST`, `RECOVER`, `MOVE_UP`, `MOVE_DOWN`, `MOVE_LEFT`, `MOVE_RIGHT`, `CONTINUE_EXPLORATION`.

### Team and expeditions

`CHECK_OPPONENT_LOOP`, `IDENTIFY_ALLIES`, `EVALUATE_TEAM_STATUS`, `PRIORITIZE_TEAM_SURVIVAL`, `EVALUATE_COORDINATION`, `SCAN_TERRITORY`, `MAP_ENVIRONMENT`, `IDENTIFY_RESOURCES`, `DETECT_DANGERS`, `EVALUATE_LOOT`, `EVALUATE_RISK`, `EVALUATE_RETREAT`, `RECORD_DISCOVERY`.

### Genetics, identity and evolution

`INSPECT_GENOME`, `ANALYZE_GENETIC_TRAITS`, `EVALUATE_MUTATIONS`, `EVALUATE_EVOLUTION`, `VALIDATE_MUTATION`, `PRESERVE_LINEAGE`, `SELF_ANALYZE`, `RECORD_EVOLUTION`, `UPDATE_CORE`, `VERIFY_IDENTITY`, `VERIFY_GENOME`, `VERIFY_LINEAGE`, `HALT_EXECUTION`.

### Status and persistence

`EVALUATE_DISTANCE`, `EVALUATE_POSITION`, `EVALUATE_STAMINA`, `EVALUATE_HEALTH`, `CHECK_HEALTH`, `CHECK_STAMINA`, `CHECK_INVENTORY`, `CHECK_EQUIPMENT`, `EVALUATE_EQUIPMENT_REPLACEMENT`, `SAVE_STRATEGY`, `SAVE_GENOME`, `SAVE_HISTORY`, `EVALUATE_STRATEGY`, `EVALUATE_EXPERIENCE`, `RECORD_COMBAT_RESULT`, `SELECT_ALTERNATIVE_STRATEGY`, `EXECUTE`.

An operation can be registered in the interpreter's instruction table. Unknown operations fail safely with an error; they are never silently accepted as successful actions.

## Action behavior

Combat and movement operations set the current tick's action. The simulation executes the action against the current environment. For example, `RUN ATTACK` selects an attack action; the combat engine still checks range, target state and damage.

`RUN LEARN` records a learning memory. `RUN NEURAL_DECIDE` invokes the Warrior's inherited neural network to choose an action. `RUN OBSERVE` refreshes the Warrior's observation context. `RUN UPDATE_CORE` records a proposed core update; it does not silently rewrite the original source program.

## Example: adaptive Warrior

```plaintext
START:
CORE:
    SET identity = "CAPTN"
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

## Execution safety

- Every execution has an instruction budget.
- `REPEAT` is capped at 50 iterations.
- `JUMP` yields to the next simulation tick rather than spinning forever in one call.
- Only registered operations are callable.
- Expressions are parsed through a restricted AST evaluator.
- Imported programs are validated before installation and run inside the same interpreter.
