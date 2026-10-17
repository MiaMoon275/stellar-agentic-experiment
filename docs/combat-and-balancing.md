# Combat and Balancing

## Scope and authority
This document owns the shared rules for weapon attributes, damage, ship capacities, modifiers and combat balance. [Ship and Module System](ship-and-module-system.md) documents the current asset schemas and references these rules. [Targeting and Interaction](targeting-and-interaction.md) documents aim, projectile and target responsibilities. Values in existing assets remain provisional prototype tuning, not approved balance values.

The combat model has two damage components: shield damage and hull damage. Projectile family or visual effect names, including `energy_projectile`, are not additional damage categories.

## Weapon attributes
Weapon gameplay values are authored in the weapon module asset's `configs`; visual-only projectile, muzzle and impact data remain in its referenced weapon-effect asset. The current assets are loaded as immutable definitions. Runtime calculations must not write effective values back to those definitions.

| Attribute | Meaning and unit | Combat effect | Data source and status |
|---|---|---|---|
| Level | Ordinal weapon-strength level; scale and range are undecided | Higher levels should generally permit greater damage, without making other attributes irrelevant | Planned weapon module `configs`; no current field |
| Projectile speed | Projectile world speed in meters per second (m/s) | Affects time-to-intercept and opportunity to hit moving targets | Current weapon module `configs.projectile_speed` |
| Fire rate | Shots per second | Sets the interval between shots; current cooldown is `1 / fire_rate` seconds per mount | Current weapon module `configs.fire_rate` |
| Shield damage | Abstract shield damage points per hit | Applied only while the target has shield at the start of that hit | Planned separate weapon config value; current assets have only `damage` |
| Hull damage | Abstract hull damage points per hit | Applied only if the target has no shield at the start of that hit | Planned separate weapon config value; current assets have only `damage` |
| Energy demand | Energy units required to fire or operate over time; exact basis is undecided | May gate readiness/firing when an energy-reserve model exists | Current optional `configs.energy_cost` is loaded but is not consumed by an energy-reserve simulation |

Current configs also carry range, projectile lifetime, firing-cone angle, effect ID and muzzle offset. These remain relevant to whether a mount can fire or produce a valid aim solution. Energy reserve, current energy and energy regeneration are distinct values and must not be conflated with weapon energy demand.

## Damage application
At the beginning of each confirmed hit, inspect the target's shield state:

- If shield points are greater than zero, apply only the weapon's shield damage, capped by remaining shield points. Apply no hull damage from that hit, even if the shield reaches zero.
- If shield points are already zero, apply the weapon's full hull damage, capped by remaining hull points.
- There is no simultaneous shield/hull split and no shield-overflow transfer. A hit that removes the last shield point cannot also damage hull.
- A target is destroyed when its hull reaches zero. Damage remains instance-local runtime state, not shared asset state.

These are two damage components selected by shield state, not two additional projectile families or resistances. The existing generic `damage` and text `damage_type` fields do not express this rule and require a deliberate asset-schema migration before implementation. Existing `damage_type: "energy"` is not a third damage category; `energy_projectile` identifies the supported projectile/effect family, not damage type.

## Ship attributes and capacities

| Attribute | Meaning and unit | Data source and status |
|---|---|---|
| Shield capacity | Maximum shield points | Current `configs.damage.maximum_shield` |
| Hull capacity | Maximum hull points | Current `configs.damage.maximum_hull` |
| Energy capacity | Maximum energy reserve; separate from current energy, regeneration and weapon demand | Planned ship config; no field or energy simulation exists |
| Cargo capacity | Maximum supported cargo; capacity measure/unit is undecided | Planned ship config; no field or cargo system exists |

Ship assets provide base values. Runtime current values and effective values are instance state. Capacity modifiers may come from installed modules, skills and future systems, but must not mutate the shared ship asset.

## Base values and modifiers
Keep authored base values immutable and store each modifier separately with its source and applicable attribute. The effective value is derived in the relevant calculation process from the base value and the applicable modifiers. The same modifier must not be applied twice, and recalculation must not use a previous effective value as a new base.

The exact modifier stacking order, additive versus multiplicative stages, rounding, clamping, stacking limits and conflict resolution are not decided by current architecture and remain open. A later rule must define them before implementation needs a deterministic result. Client presentation may calculate an estimate, but an authoritative multiplayer simulation must validate the effective value on the server.

## Balancing direction

- Slower ships should generally be more resistant; faster ships should generally have fewer shield/hull points and gain a tactical advantage through movement and positioning.
- Slower projectiles should generally carry greater damage potential. Faster weapons should retain a useful opportunity against agile targets, balanced against fire rate, energy demand, level and separate shield/hull damage values.
- Higher weapon level can enable more damage, but must not be the sole source of weapon strength or make projectile speed, rate, energy or damage composition irrelevant.
- Ship role, class and deliberate exceptions may qualify these broad directions. Do not simplify or remove the existing time-based arcade flight behavior to force a balance outcome.
- No numerical curves, ranges, multipliers, shield regeneration rules or class-specific exceptions are specified here. They require later balancing decisions and measured gameplay evidence.

## Open decisions
- Weapon-level scale, valid range and how level gates equipment or progression.
- Units and consumption basis for energy demand; reserve size, regeneration and failure behavior.
- Cargo-capacity unit and the cargo representation needed by trade/mining.
- Modifier stacking order and effective-value rounding/clamping.
- Numerical tuning curves for ship resilience, projectile speed and damage, fire rate, energy and class roles.
- Schema versioning/migration from the current single `damage` and `damage_type` fields to separate shield and hull damage.

## Implementation boundary
These are documented design rules, not a claim that the current code implements them. Present implementation status and follow-up sequencing are tracked in [Implementation Plan](implementation-plan.md). The rules are intended to be shared by player and NPC combat and, later, by authoritative server simulation without depending on renderer objects.
