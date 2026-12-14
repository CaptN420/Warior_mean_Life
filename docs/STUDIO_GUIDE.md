# Warrior Studio

Warrior Studio is the graphical authoring layer for the existing Warrior model and ΔCaptN interpreter. It does not create a second behavior runtime.

## Character creator

- Choose a name and a supported archetype.
- The sliders are loaded from `DEFAULT_TRAITS` through `/api/studio/schema`.
- Sliders begin at each trait's baseline. Only traits the player actually changes are sent to `/api/studio/create`; unchanged archetype bonuses are preserved.
- The server validates trait names and the 0..1 range, creates the Warrior through the existing generation factory, updates the genome checksum, and adds the Warrior to the Ludus and simulation.

## Behavior Builder

- Add ordered condition/action blocks.
- A condition is a ΔCaptN expression, such as `enemy_distance <= 1`, `under_attack`, or `HEALTH_CRITICAL`.
- An empty condition means the action is unconditional.
- Compile produces ordinary `START`, `PERCEPTION`, `STRATEGY`, `LEARN`, and `JUMP` syntax.
- Validation runs the generated source through `ΔCaptNInterpreter` on a deep copy. It does not execute Python, shell commands, or arbitrary generated code.
- Installation uses the existing `/api/warriors/<id>/program` path and its validation guard.

## Editing levels

- Beginner: core trait controls; conditions are guided/disabled.
- Advanced: all genome traits and condition inputs are exposed.
- Expert: advanced controls plus direct editing of generated ΔCaptN.

These are progressive visibility controls, not yet a full tutorial or accessibility audit.

## Derived conditions

`HEALTH_CRITICAL` is true at or below 25% health. `HEALTH_LOW` is true below 30%; `HEALTH_DANGER` is true at or below 40%. `STAMINA_LOW`, `OUTNUMBERED`, `TEAM_OUTNUMBERED`, `POSITION_UNSAFE`, `ENEMY_NEAR`, `UNDER_ATTACK`, `WEAPON_AVAILABLE`, and `EMPTY` are also recognized aliases. When both exist, a freshly derived uppercase `HEALTH_PERCENT` takes precedence over the raw lowercase observation snapshot.

## Current boundaries

The Studio currently provides a block-list behavior composer, not a freeform node-canvas with arbitrary graph wiring. Genome mutation experiments, visual family trees, command discovery/unlock progression, and safe player-defined command extension packages are not implemented yet. The multiplayer/account/shared-arena system and public Cloudflare Tunnel deployment are also not implemented. Keep the app bound to localhost until authentication, authorization, rate limits, and isolated execution workers are added.
