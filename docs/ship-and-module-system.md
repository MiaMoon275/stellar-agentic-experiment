# Ship and Module System

## Game asset definitions
Versioned game asset definitions are stored separately from models and technical model metadata:

| Asset ID | Definition | Existing resources |
|---|---|---|
| `interceptor_mk1` | `assets/ships/interceptor_mk1/ship.json` | Hull OBJ/PNG and `content/models/ships/Interceptor-Mk1/Interceptor-Mk1.anchors.json` |
| `blaster_mk1` | `assets/ships/modules/blaster_mk1/module.json` | OBJ/PNG and `Blaster-Mk1.module.json` |
| `sentinel_mk1` | `assets/ships/modules/sentinel_mk1/module.json` | OBJ/PNG and `Sentinel-Mk1.module.json` |
| `booster_mk1` | `assets/ships/modules/booster_mk1/module.json` | OBJ/PNG and `Booster-Mk1.module.json` |

Asset definitions are versioned and require `id`, `name`, `asset_type`, integer `schema_version`, `model`, nonempty `textures` and `materials` objects, and `configs`. Ships add `anchors` and `modules` (assignments of `anchor_id` to `module_id`); modules add `module_type` and `mount_metadata`. Model, texture, material, anchor and metadata paths are project-relative. `materials.mtl` explicitly references the existing MTL file; OBJ, MTL, PNG, `.anchors.json` and `.module.json` files remain in their existing locations. Technical `.module.json` files retain their existing `modelweaver.module.v1` format and remain usable by the viewer. P16 migrated the ship and weapon-module game definitions to schema v2; the Booster engine-module and visual effect definitions remain schema v1. The loader validates only the supported version for each asset kind and does not silently translate legacy weapon damage fields.

`game/asset_loader.py` loads definitions by stable ID and validates JSON, required/unknown fields, type, schema version and referenced files. Absolute paths, traversal outside the project and missing resources are rejected with actionable errors. Loaded definitions and configs are immutable. `game/ship_assembly.py` then validates flight values, anchors, module compatibility and mount geometry. `game/runtime.py` consumes resolved model, texture and shared emitter-effect data; mutable state remains in runtime instances.

The active definitions are [Interceptor ship](../assets/ships/interceptor_mk1/ship.json), [Blaster](../assets/ships/modules/blaster_mk1/module.json), [Sentinel](../assets/ships/modules/sentinel_mk1/module.json) and [Booster](../assets/ships/modules/booster_mk1/module.json). **Schema v2** weapon-module `configs` require `effect_id`, positive integer `level`, positive `fire_rate` (shots/s), positive `shield_damage` and `hull_damage` (abstract points/hit), positive `projectile_speed` (m/s), `range` (m), `projectile_lifetime` (s), `firing_cone_angle` (0 to 180 degrees), nonnegative `energy_per_shot` (energy units/shot), and optional finite 3D-vector `muzzle_offset`. The old `damage`, `damage_type` and `energy_cost` fields are not accepted by v2. `effect_id` references a standalone `emitter_effect` definition; effect definitions contain data only, no executable code. `fire_rate` and `firing_cone_angle` are independent values. Existing muzzle offsets use each module's local model coordinates and align with the measured model exits. These v2 values are prototype data, not approved balance tuning.

Blaster and Sentinel gameplay values are explicit provisional prototype tunings, not verified balance. `firing_cone_angle` is the maximum half-angle between weapon axis and shot direction. `muzzle_offset` is expressed in local model coordinates; existing offsets are 4 cm ahead of the measured `+Y` model tips, not additional global slot coordinates. The current weapon projectile family is energy; weapon and thruster visuals both use generic `emitter_effect` assets. Engine module configs require `effect_id`, positive `projectile_speed` and `emission_rate`, and finite nonnegative `force_min`, `force_max`, and `force_travel`; force values may exceed 1.0, and `force_max` must not be below `force_min`. They scale each emitter's authored size and lifetime according to commanded target thrust and travel blend, not actual velocity. A thruster emitter's `bind_to_source` checkbox in the shared effect asset controls whether particles follow the nozzle frame. The current Booster config uses `thrust_test`, `projectile_speed: 4.0`, `emission_rate: 10.0`, `force_min: 0.2`, `force_max: 1.5`, and `force_travel: 2.0`.

## Existing assets
The repository contains one ship and three module types. Read measurements and orientations from the JSON files; do not duplicate slot data in another configuration.

| Asset | Format and verified metadata |
|---|---|
| `content/models/ships/Interceptor-Mk1/Interceptor-Mk1.obj` | OBJ hull with matching MTL and PNG files |
| `content/models/ships/Interceptor-Mk1/Interceptor-Mk1.anchors.json` | `modelweaver.anchors.v1`, ship-level `type: "ship"` and `class: "S"`, meters, forward `+Y`, five anchors |
| `assets/ships/interceptor_mk1/ship.json` | Project-relative hull, texture and anchor references, loadout and flight tuning (asset schema v1) |
| `assets/emitter_effects/blaster_pulse/effect.json` | `emitter_effect` referenced by `blaster_mk1` |
| `assets/emitter_effects/sentinel_burst/effect.json` | `emitter_effect` referenced by `sentinel_mk1` |
| `assets/emitter_effects/thrust_test/effect.json` | Shared `emitter_effect` referenced by `booster_mk1` |
| `content/models/ships/modules/Blaster-Mk1/Blaster-Mk1.obj` and `.module.json` | `weapon_forward`, class S, `modelweaver.module.v1` |
| `content/models/ships/modules/Sentinel-Mk1/Sentinel-Mk1.obj` and `.module.json` | `weapon_turret`, class S |
| `content/models/ships/modules/Booster-Mk1/Booster-Mk1.obj` and `.module.json` | `engine`, class M |

Each model group also has an MTL reference to its PNG texture. JSON metadata includes pivot, forward, up, mount face and envelope; the Sentinel additionally specifies `swept_radius`.

## Required starting loadout
The player ship starts with all five anchors occupied:

| Anchor | Module |
|---|---|
| `weapon_forward_01_S` | `Blaster-Mk1` |
| `weapon_forward_02_S` | `Blaster-Mk1` |
| `weapon_turret_01_S` | `Sentinel-Mk1` |
| `engine_01_M` | `Booster-Mk1` |
| `engine_02_M` | `Booster-Mk1` |

This mapping follows the existing type/class pairs and requires no new slot data. Give each module instance a unique anchor ID even when multiple instances share one model file.

Each ship has a `ship.json` in `assets/ships/<id>/`, separate from model files. Keep model, texture and anchor paths project-relative; the definition selects the hull texture explicitly. Normal/travel speed, acceleration/deceleration, emergency-stop time and RCS response are stored in `configs.flight`, not global runtime constants. Schema-v2 ships define `configs.damage.maximum_shield` and `maximum_hull`, plus `configs.capacities.maximum_energy_units` and `maximum_cargo_units`. These are immutable base capacities; current shield/hull/energy/cargo amounts are instance state. Optional `configs.recovery` fields `energy_regeneration_rate` and `shield_regeneration_rate` are finite, nonnegative units per second; an absent block or rate means no regeneration. The resolved `ShipAssembly` exposes damage, capacity and recovery profiles without mutating the asset. Energy recovery uses simulation `dt`; shield recovery waits three seconds after every confirmed positive shield/hull damage event. These recovery settings and capacities are provisional, and cargo units are abstract until a cargo system is specified.

Weapon and ship base values remain immutable asset data. `game.combat_attributes.calculate_effective_attributes` applies unique, attribute-targeted additive modifiers to a copied base mapping and returns an immutable result; it rejects duplicate modifier IDs, invalid values, unknown attributes and negative effective results. It is a pure calculation boundary; no buff, skill or equipment-modifier sources currently feed it. Do not persist modified values into shared JSON definitions.

## Assembly and coordinates
1. Load and validate anchor/module JSON schemas, types, numeric values and vector dimensions.
2. Load each OBJ and referenced texture; report errors with the full resource context.
3. Parent the hull under a shared ship root. Apply geometry centering and anchor-coordinate offsets exactly once.
4. Create a separate child node for each module. Position it at the anchor relative to the model origin; orient module forward/up to anchor forward/up.
5. Keep scale at 1 unless metadata defines another value. All current pivots are `[0,0,0]`; do not add an unverified pivot offset.
6. Register each instance by anchor ID. An anchor may have at most one module.

The viewer already uses Panda3D `lookAt` for forward/up orientation. Runtime assembly must account for the shared parent's coordinate space and verify local versus world orientation with a visible axis reference.

## Renderer reference and limits
The viewer parses `v`, `vt` and `f`, triangulates polygons, generates smoothed normals with a 50-degree crease rule and projects missing UVs. It looks up `map_Kd` in MTL, but does not implement full MTL semantics. See [Test World and Rendering](test-world-and-rendering.md) for loading-pipeline constraints.

## Validation
- Anchor and module schemas must be recognized; required fields and vectors must be finite and correctly dimensioned.
- Module type/class must match the anchor. Validate mount face, orientation, clearance and envelope using the viewer's rule or an equivalent regression test.
- Missing OBJ/MTL/texture files and invalid anchors must produce actionable errors. A placeholder must not be reported as a successfully loaded original.
- Verify all five slot positions and orientations with debug axes. Module positions must be within 0.01 m and orientations within 1 degree of expected transforms.
- After repeated scene construction, exactly five module child nodes and five distinct occupied anchor IDs remain; there is one instance per anchor.
- Visible modules must map to the correct asset paths; duplicate geometry or duplicate registration is an error.

Runtime equipment swapping is not required. If requested later, extend compatibility validation as a deliberate assembly action.
