# Decisions and Open Questions

This document separates verified facts, normative project decisions and unresolved assumptions. A design decision is not evidence that the corresponding code exists.

## Verified facts
- Before this documentation was added, the visible repository contained `model-viewer.py` and a root `models/` directory; it had no `docs/` folder, project manifest, game entry point or game runtime.
- `model-viewer.py` uses Panda3D `ShowBase`, creates a render window with `windowType="none"` as a child of a Tkinter frame, and steps Panda tasks through Tkinter `after`. Its visible UI is Tkinter.
- The active Python environment has Panda3D 1.10.16. The repository does not pin that version.
- The viewer has a custom Wavefront OBJ parser for `v`, `vt` and `f`, including negative OBJ indices and fan triangulation. It builds geometry with vertex normals and UVs. It loads a diffuse texture from an MTL `map_Kd` reference or a matching image filename; it is not a general MTL importer.
- The viewer uses ambient and directional light, two-sided geometry, linear/mipmap texture filtering and anisotropic filtering. Its orbit camera is a preview camera, not a game camera.
- `Interceptor-Mk1.anchors.json` declares `modelweaver.anchors.v1`, units in meters and forward `+Y`. It defines five anchors: two S `weapon_forward`, one S `weapon_turret` and two M `engine` anchors.
- Available module definitions use `modelweaver.module.v1`: `Blaster-Mk1` (S, `weapon_forward`), `Sentinel-Mk1` (S, `weapon_turret`) and `Booster-Mk1` (M, `engine`). Each model folder contains OBJ, MTL and PNG assets.
- The viewer filters modules by type/class, mount face, clearance and envelope. On manual selection, it places a module at its anchor and orients it to the anchor forward/up vectors. It does not automatically assemble a complete player loadout.
- In the viewer, WASD-QE, the wheel and mouse buttons navigate the preview camera. These bindings are not evidence of game controls.
- The runtime pins Panda3D 1.10.16 in `requirements.txt`, matching the verified active environment used for this initial package.
- The runtime loader handles the inspected bundled OBJ subset (`v`, `vt`, `f`), one MTL per model and one `map_Kd` diffuse texture. It preserves polygon triangulation, projected missing UVs, 50-degree normal blending, two-sided rendering and texture filtering.
- Project-owned models, sounds and textures are stored under `content/`. The versioned `sol` map at `assets/sols/sol/map.json` loads at startup with empty content lists, galaxy position `(0, 0)`, and a rendered optional equirectangular skybox.
- The startup map has no test-world objects, collision obstacles or world bounds. The deterministic test-world builder and standalone flight-constraint behavior remain available for tests.
- `main.py --validate` performs headless resource, assembly-transform and repeatable-scene checks. The static runtime camera is only an initial presentation view, not the Phase 2 follow camera.
- The current runtime adapts the viewer's verified OBJ technique. A native Panda3D OBJ-loader comparison has not yet been executed; retain the custom path unless a native-loader probe proves equivalent asset and texture fidelity.

## Normative decisions
- Static map requirements and weapon shot-effect assets are documented in [Asset Systems](asset-system.md). Map v1 loading supports empty content lists and an optional validated skybox resource. Faction, field, stargate, station and highway behavior remains future work.
- Static definitions use stable IDs and typed references. Mutable player reputation, alignment, discovery and access permissions are runtime state. `faction_id: null` means neutral/unowned where faction assignment applies. New asset definitions follow the existing `asset_type` discriminator convention.
- Weapon modules reference standalone `weapon_effect` assets with `configs.effect_id`; visual configuration is immutable and separate from projectile gameplay tuning.
- Engine modules reference standalone `engine_effect` assets rendered as continuous Panda3D sprite particles. Emission rate, particle speed and intensity follow target throttle percentage; zero throttle stops births and lets existing particles expire.
- Optional engine `visual.plume` data adds a tapered core/shell mesh attached to the engine module; its size follows smoothed commanded throttle and does not use ship velocity.
- The minimal weapon reticle follows the exact screen coordinate used by the camera firing ray. Each projectile aims from its true muzzle toward the nearest registered target-sphere intersection or a 1000 m fallback; target selection remains independent.
- Engine effect profiles use separate JSON-configured plasma-core and outer-shell particle systems; zero target throttle stops births while existing particles expire. Weapon projectile, muzzle and confirmed impact visuals share one pooled billboard VFX manager.
- Current VFX support is energy projectiles and shield/hull damage only. Beam, kinetic, rocket, explosion and surface-normal gameplay events do not exist; do not represent them as implemented effects.
- Module audio uses project-relative `content/sounds/` paths and Panda3D's `p3openal_audio` backend exclusively; no other audio backend is allowed for loading or playback.
- Build the game runtime on Panda3D and implement its GUI with Panda3D DirectGUI. Keep Tkinter limited to the preview tool.
- Use Z-up and ship forward `+Y`, matching the existing anchor data. Anchor units are meters.
- Flight-control acceptance update (2026-10-14): throttle is persistent forward thrust; A/D strafe along local X and W/S strafe along local Z. All rotations use normalized quaternions and current ship-local axes. Rightward mouse movement turns the ship right; releasing left mouse smoothly restores ecliptic pitch/roll while preserving the ship's actual horizontal world heading. Q/E roll eases angular velocity on release, and camera up follows ship-local up to avoid a vertical-flight singularity.
- Flight speed update (2026-10-14): wheel input is the persistent desired speed percentage and is distinct from actual ship velocity. C immediately sets that desired speed to zero, but does not teleport the ship's velocity to zero; the ship decelerates using its own `.ship.json` profile. T and C bindings default to `t` and `c` in `userconfig.json`.
- Per-ship handling update (2026-10-14): ship definitions under `assets/ships/<id>/ship.json` reference hull/anchor metadata and define normal/travel speed, acceleration, deceleration, RCS handling and emergency-stop time. The Interceptor's emergency stop is tuned for approximately 1 second from top speed. Its module loadout is declared by stable module IDs in the same definition.
- The initial player ship is `Interceptor-Mk1`, fully and exactly equipped with two `Blaster-Mk1`, one `Sentinel-Mk1` and two `Booster-Mk1` modules, each on a compatible existing anchor. This fills all five slots without inventing slot data.
- Asset schema v1 explicitly references each existing MTL through `materials.mtl`; all game-asset resource paths remain project-relative. Weapon-module configs keep fire rate (shots/s) separate from firing cone (degrees), reject non-finite/out-of-range values and contain no executable effect data. Current weapon tuning values are provisional test values, not balance facts.
- The separate test scene uses fixed test-object IDs/positions and swept sphere collision against their configured radii. The ship collision sphere is derived from mounted model bounds; the fixed test-world volume is clamped with translation stopped. These constraints are not used by the active `sol` map.
- P6's `TargetManager` owns unique runtime instance IDs separately from reusable asset IDs, the selected target ID, NodePath references and interactivity/activity state. Decorative scale cubes are excluded. Damageable asset instances receive maximum shield/hull values from `configs.damage`; current health remains instance-local and is exposed through the target's damage-state reference.
- Store the selected target as one authoritative world-state ID. 3D hits and list selections update the same state.
- Separate flight, camera, world state and UI. DirectGUI displays data and sends actions but does not own game logic.
- Do not introduce another GUI or physics framework for this prototype. Evaluate Panda3D mechanisms first.
- Speeds and time values in [Flight Controls and Camera](flight-controls-and-camera.md) are initial proposed tuning values, not measurements of the existing project.

## Rejected approaches
- Reusing the viewer's Tkinter interface for the HUD would couple the game to a second GUI toolkit used only by the preview. DirectGUI is consistent with a Panda3D game.
- Reusing the viewer orbit controls as the game camera would not follow player ship orientation and would conflict with mouse piloting.
- Storing selected list rows as an independent target state could desynchronize 3D selection and list display; both must use the same world ID.
- A complex spaceflight/physics model is unnecessary for the requested arcade behavior and introduces extra untestable parameters.

## Open questions and assumptions
- **World/faction content schemas:** Map v1 required fields and optional skybox resource are implemented. Before adding content, define field size/density semantics, faction relationships/reputation rules, stargate transitions and highway route behavior. See [Static World and Faction Asset System](asset-system.md).
- **Map and route behavior:** Decide whether stargate links are directional or shared/bidirectional; specify highway spline type, endpoint handling and degenerate-route behavior; and define map discovery and transition behavior.
- **Runtime dependency:** Resolved for the initial runtime package: Panda3D 1.10.16 is pinned. Revisit only as an intentional dependency upgrade.
- **Startup window:** Desired window size, fullscreen behavior and supported resolution range are not established by existing code or project rules.
- **Weapon tuning:** JSON carries and P6 consumes provisional fire rate, damage, projectile speed/range/lifetime, effect type, cone and muzzle-offset values for the existing weapon modules. These values are not balanced. Energy-cost values are stored but no energy-reserve simulation exists; placeholder shield/hull values are test data.
- **Shield/hull model:** P6 implements prototype shield-before-hull damage and destruction. Test-world values are explicit test data, not balance values; damage types currently identify events but do not change resistance.
- **Hull interpretation:** The viewer uses a custom OBJ parser, ignores OBJ normals and general material parameters, and is not a complete material importer. Decide whether this is sufficient or whether Panda3D's native loader correctly handles all assets before selecting a runtime pipeline.
- **Turret behavior:** Metadata proves the turret type and `swept_radius`, but not whether/how it rotates in-game. Keep it static during initial assembly unless a separate tested requirement is added.
- **Collision shape:** The prototype uses a ship bounding sphere and fixed test-object sphere radii; compare them visually against model scale during manual acceptance.
- **Asset license/distribution:** This cannot be established from the visible files and must be checked before external release.

The runtime, deterministic test world, flight controls, follow camera, P3 collision behavior and P6 targeting/weapons/damage systems are present. HUD, object list and window management remain later implementation packages; they are not present in the runtime.

The unresolved items do not block a first test scene, except choosing a reproducible Panda3D dependency. Unverified values must be labeled as configurable prototype/test data.
