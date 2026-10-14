# Ship and Module System

## Existing assets
The repository contains one ship and three module types. Read measurements and orientations from the JSON files; do not duplicate slot data in another configuration.

| Asset | Format and verified metadata |
|---|---|
| `models/ships/Interceptor-Mk1/Interceptor-Mk1.obj` | OBJ hull with matching MTL and PNG files |
| `models/ships/Interceptor-Mk1/Interceptor-Mk1.anchors.json` | `modelweaver.anchors.v1`, meters, forward `+Y`, five anchors |
| `assets/ships/Interceptor-Mk1.ship.json` | Project-relative hull, explicit texture and anchor references plus per-ship flight tuning (`spacegame.ship.v1`) |
| `models/ships/modules/Blaster-Mk1/Blaster-Mk1.obj` and `.module.json` | `weapon_forward`, class S, `modelweaver.module.v1` |
| `models/ships/modules/Sentinel-Mk1/Sentinel-Mk1.obj` and `.module.json` | `weapon_turret`, class S |
| `models/ships/modules/Booster-Mk1/Booster-Mk1.obj` and `.module.json` | `engine`, class M |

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

Each ship has a `.ship.json` profile in `assets/ships/`, separate from its model files. Keep model, texture and anchor paths project-relative; the profile selects the hull texture explicitly. Define normal/travel speed, acceleration/deceleration, emergency-stop time and RCS response there. Acceleration and braking values express the craft's handling/inertia; do not put per-ship flight tuning in global runtime constants.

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
