# Combat and Balancing

## Scope and authority
This document owns the shared rules for weapon attributes, damage, ship capacities, modifiers and combat balance. [Ship and Module System](ship-and-module-system.md) documents the current asset schemas and references these rules. [Targeting and Interaction](targeting-and-interaction.md) documents aim, projectile and target responsibilities. Values in existing assets remain provisional prototype tuning, not approved balance values.

The combat model has two damage components: shield damage and hull damage. Projectile family or visual effect names, including `energy_projectile`, are not additional damage categories.

## Weapon attributes
Weapon gameplay values are authored in the weapon module asset's `configs`; visual-only projectile, muzzle and impact data remain in its referenced weapon-effect asset. The current assets are loaded as immutable definitions. Runtime calculations must not write effective values back to those definitions.

| Attribute | Meaning and unit | Combat effect | Data source and status |
|---|---|---|---|
| Level | Positive ordinal integer; progression range and scaling are undecided | No automatic scaling is currently applied | Current schema-v2 weapon module `configs.level` |
| Projectile speed | Configured muzzle-relative launch speed in meters per second (m/s); under the approved inherited-velocity model, world velocity is shooter velocity plus this speed along the launch direction | Affects time-to-intercept and opportunity to hit moving targets | Current weapon module `configs.projectile_speed`; P17's pure intercept calculation uses this interpretation |
| Fire rate | Shots per second | Sets the interval between shots; current cooldown is `1 / fire_rate` seconds per mount | Current weapon module `configs.fire_rate` |
| Shield damage | Abstract shield points per hit | Applied only if shield is positive when the hit starts | Current schema-v2 weapon module `configs.shield_damage` |
| Hull damage | Abstract hull points per hit | Applied only if shield is zero when the hit starts | Current schema-v2 weapon module `configs.hull_damage` |
| Energy demand | Energy units per fired shot | Charged only for a projectile actually spawned; insufficient reserve prevents that mount's shot | Current schema-v2 weapon module `configs.energy_per_shot` |

Current configs also carry range, projectile lifetime, firing-cone angle, effect ID and muzzle offset. These remain relevant to whether a mount can fire or produce a valid aim solution. Energy reserve, current energy and energy regeneration are distinct values and must not be conflated with weapon energy demand.

## Damage application
`DamageSystem.apply` is the shared renderer-independent hit rule. At the beginning of each confirmed hit, inspect the target's shield state:

- If shield points are greater than zero, apply only the weapon's shield damage, capped by remaining shield points. Apply no hull damage from that hit, even if the shield reaches zero.
- If shield points are already zero, apply the weapon's full hull damage, capped by remaining hull points.
- There is no simultaneous shield/hull split and no shield-overflow transfer. A hit that removes the last shield point cannot also damage hull.
- A damageable object is destroyed when its hull reaches zero unless its asset has `persistent: true`. `persistent` is an optional boolean on a damageable asset; missing or `false` means the object may be destroyed. A persistent object remains present at zero hull and regenerates according to its instance recovery state. `persistent: true` requires a finite, strictly positive `configs.recovery.hull_regeneration_rate`. Damage and recovery remain instance-local runtime state, not shared asset state.

These are two damage components selected by shield state, not two additional projectile families or resistances. Schema-v2 weapon assets replace the legacy generic `damage` and `damage_type` fields with `shield_damage` and `hull_damage`; legacy fields are rejected rather than guessed or silently migrated. `energy_projectile` identifies the supported projectile/effect family, not a damage category. Impact VFX select shield or hull visuals from the component actually applied by `DamageSystem`.

### Reusable world-object health (P33 implemented)
Generic `object` assets use `configs.damage.maximum_shield` and optional `maximum_hull`; these maxima initialize per-instance current state. An absent damage block means the object is not damageable. An omitted shield maximum means zero shield. A positive hull maximum makes the object destroyable: after shield is already zero, confirmed hull damage reduces hull, and reaching zero removes the active instance and schedules respawn. An omitted hull maximum means the object cannot be destroyed. For a shield-only object, hits reduce shield to zero; after depletion, further damage has no effect and the object remains present. This object-specific rule does not change the existing Highway Gate `persistent`/hull-recovery behavior.

Respawn delay defaults to a value selected between 3600 and 7200 seconds, with asset-configured finite `min_seconds`/`max_seconds` bounds. The selected delay is resolved once at destruction. The authoritative world-state owner stores an absolute UTC `respawn_at` keyed by map ID and stable object instance ID. It restores the same placement and instance ID when `now >= respawn_at`, initializing health from the asset maxima. Saves and future server persistence store this world-level state once; clients do not independently decide respawn or keep separate per-player copies. No decrementing simulation timer is required. Durable storage is not implemented and its technology remains unselected.

`game/world_object_state.py` implements these changes through explicit graphics-free operations that use `DamageSystem`, not scene-node callbacks or duplicated hit rules. Mutable health, activity/destruction status and the resolved timestamp belong to world state keyed by `(map_id, instance_id)`, separate from immutable assets and static placements. UTC time and delay selection are explicit inputs; repeated hits/processing do not schedule duplicate respawns. Runtime presentation consumes the results; a future authoritative server can call the same rules without rendering imports. Validated serialization and the keyed persistence contract have a testable in-memory implementation. This is not durable save/load and does not survive process restart. Generic object editor workflows belong to P34.

## Ship attributes and capacities

| Attribute | Meaning and unit | Data source and status |
|---|---|---|
| Shield capacity | Maximum shield points | Current `configs.damage.maximum_shield` |
| Hull capacity | Maximum hull points | Current `configs.damage.maximum_hull` |
| Energy capacity | Maximum energy reserve; separate from current energy and regeneration | Current schema-v2 `configs.capacities.maximum_energy_units`; initialized per damageable instance |
| Cargo capacity | Maximum supported cargo; current capacity unit is abstract | Current schema-v2 `configs.capacities.maximum_cargo_units`; no cargo system exists |

Ship assets provide base values. Runtime current values and effective values are instance state. Capacity modifiers may come from installed modules, skills and future systems, but must not mutate the shared ship asset.

## Energy and recovery
`DamageSystem` owns current values per runtime instance. A ship starts at its configured maximum energy; an optional destructible-asset `maximum_energy_units` does the same. If a destructible asset omits that maximum, both current and maximum energy are unavailable (`None`), not zero. Ship `configs.recovery` may independently define `energy_regeneration_rate` and `shield_regeneration_rate`, each in units per second; omitted rates mean no regeneration. Rates must be finite and nonnegative. Recovery uses elapsed simulation `dt`, is capped at each value's own maximum, and skips destroyed instances.

Each weapon mount's `energy_per_shot` is checked after active, cooldown, firing-cone and path-block checks. A shot is rejected if the current reserve cannot cover the complete cost. Runtime subtracts costs only for projectiles returned as actually spawned; rejected attempts consume no energy. An unavailable reserve does not authorize a cost-bearing shot. The bundled Interceptor's configured rates and all capacities remain provisional test/configuration values.

Any confirmed positive shield or hull damage resets that instance's shield-recovery delay to 3 seconds. Further damage restarts the full delay. Energy recovery is not delayed. The delay and recovery rates are prototype rules, not balance claims; the existing hit-start shield-vs-hull rule is unchanged.

Any persistent object's hull regenerates per instance up to its asset maximum, including from zero. Its asset-authored `configs.recovery.hull_regeneration_rate` is in hit points per second and uses simulation `dt`; hull recovery has no implicit delay. Shield recovery remains independently configured and follows the existing shield-recovery delay only where that rule applies. Persistent objects are not destroyed or removed at zero hull.

## Base values and modifiers
Keep authored base values immutable and store each modifier separately with a unique ID, source, applicable attribute and additive delta. `game.combat_attributes.calculate_effective_attributes` calculates each result from the supplied base mapping, groups modifiers by attribute, sorts deltas and uses `math.fsum`; duplicate IDs, unknown attributes, non-finite values and negative effective values are rejected. Recalculation never feeds a prior effective value back as a base, and the returned mapping is immutable. This pure utility is implemented, but no runtime modifier providers are currently connected to it.

P16 selects additive deltas as the current deterministic prototype rule; multiplicative stages, rounding policy beyond stable summation, clamping, stacking limits and conflict resolution remain open. An authoritative multiplayer simulation must validate effective values on the server.

## Balancing direction

- Slower ships should generally be more resistant; faster ships should generally have fewer shield/hull points and gain a tactical advantage through movement and positioning.
- Slower projectiles should generally carry greater damage potential. Faster weapons should retain a useful opportunity against agile targets, balanced against fire rate, energy demand, level and separate shield/hull damage values.
- Higher weapon level can enable more damage, but must not be the sole source of weapon strength or make projectile speed, rate, energy or damage composition irrelevant.
- Ship role, class and deliberate exceptions may qualify these broad directions. Do not simplify or remove the existing time-based arcade flight behavior to force a balance outcome.
- No numerical curves, ranges, multipliers, shield regeneration rules or class-specific exceptions are specified here. They require later balancing decisions and measured gameplay evidence.

## Open decisions
- Weapon-level scale, valid range and how level gates equipment or progression.
- Balance tuning for energy reserve size, regeneration rates, firing demand and the configured three-second shield-recovery delay.
- A concrete cargo unit and the cargo representation needed by trade/mining; current capacity is an abstract unit count.
- Multiplicative modifier stages, clamping, stacking limits and conflict resolution.
- Numerical tuning curves for ship resilience, projectile speed and damage, fire rate, energy and class roles.

Current bundled prototype values: Blaster-Mk1 and Sentinel-Mk1 are level 1, each has 12 shield damage and 12 hull damage, fires at 3 shots/s, has projectile speed 220 m/s, range 900 m and lifetime 4.5 s. Blaster-Mk1 costs 5 energy units/shot; Sentinel-Mk1 costs 0. Interceptor-Mk1 has shield capacity 50, hull capacity 100, energy capacity 100 units and cargo capacity 50 abstract units. These values are provisional test tuning, not balance claims. Engine-module and weapon-effect definitions retain their own v1 schemas.

## Implementation boundary
P16 implements the versioned weapon/ship attributes, pure additive modifier calculation and shield-at-hit-start damage rule in renderer-independent systems. P26 adds per-instance energy and optional recovery, and connects spawned-shot costs to the player runtime. Cargo simulation, modifier providers and multiplayer authority remain unimplemented. Current implementation status and follow-up sequencing are tracked in [Implementation Plan](implementation-plan.md).
