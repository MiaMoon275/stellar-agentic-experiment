# Test World and Rendering

## Purpose
The test world is a small, reproducible scene for checking asset integration, flight, camera, selection and GUI. It is not a complete game world. The game runtime does not yet exist in the repository.

## Scene contents
- A dark, spatially readable space background; use a restrained skybox or equivalent environment.
- Visible XYZ axes and a grid on a clearly identified reference plane. Initial grid spacing is 10 m with major lines every 50 m; both can be toggled in debug mode.
- Cubes of different sizes (for example 2, 10 and 25 m edges) at documented positions. They provide scale and non-interactive collision tests.
- A fully assembled `Interceptor-Mk1` player ship as specified in [Ship and Module System](ship-and-module-system.md).
- At least one interactive `enemy` and one `stationary` object; the stationary category includes a station and a gate. Neutral test objects support selection/hit testing. Simple, visibly marked geometry is acceptable when no real object model exists; label it as a placeholder.
- Stable IDs, appropriate collision shapes and explicit categories for every test object.

## Scale and space
Anchor files declare meters, forward `+Y` and use the same coordinates as the ship OBJ. The game uses Z-up. Initial test positions must leave room for acceleration and travel drive; a 1 km cubical test area is sufficient. Add close-range collision tests around the ship. Do not treat the viewer camera zoom as world scale.

## Rendering reference
`model-viewer.py` demonstrates concrete techniques:
- Parse OBJ `v`, `vt` and `f` records and triangulate polygons.
- Generate vertex normals, blending below a 50-degree crease angle; project missing UVs.
- Load `map_Kd` textures with wrapping, mipmap filtering and anisotropic filtering.
- Render geometry two-sided, set a background color and illuminate with ambient plus directional light.
- Scale preview camera distance to the model radius.

This implementation is a reference, not a guaranteed renderer contract: its custom parser does not support general OBJ/MTL behavior. Before choosing a runtime pipeline, inspect every included OBJ and its MTL textures. Prefer Panda3D's native model loader if it loads these assets correctly; otherwise deliberately extract/adapt the viewer parser rather than duplicating it without verification. Do not silently lose textures or material assignment.

## Lighting and readability
Use at least soft ambient light and one directional key light with readable shading. Reveal hull details without clipping surfaces. Neutral test lighting is more important than decorative effects. Grid and target marker use restrained high-contrast colors. Speed effects must not obscure target objects.

## Collision and boundaries
Panda3D collision solids and a simple ray are sufficient for initial tests. Define ship/object hitboxes relative to model size and expose them in debug mode. On leaving the test bounds, stop the ship or return it to a marked safe start point; behavior must be repeatable. Full physics simulation is not required.

## Startup and repeatability
The first runtime milestone must define a documented launch command and stable asset-root resolution. Use fixed IDs, positions and categories, not random placement. Restarting restores the same ship, test objects and initial camera.

## Acceptance criteria
- A clean launch loads the hull, all five modules and textures, reports no missing required asset and shows no duplicate module instance.
- Grid spacing and scale cubes are visible and can be toggled in debug mode.
- Station, gate and enemy are correctly categorized in the object list and selectable by raycast.
- At least one collision and the test-area boundary can be triggered repeatably.
- Two launches with unchanged configuration produce the same positions, IDs and initial loadout.
