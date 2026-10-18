# Architecture

## Current state and principles
Panda3D is the runtime and 3D engine. `main.py` starts the game runtime; `model-viewer.py` remains a standalone preview tool using Panda3D `ShowBase`, Tkinter windows and a Panda task loop stepped by Tkinter `after`. The game runtime has basic flight simulation and a follow camera, authoritative target management, and a compact DirectGUI status-HUD prototype. The full six-region HUD, object list, in-game settings and movable windows remain unimplemented.

The active Python environment reports Panda3D 1.10.16. Without a project manifest this is not a reproducible project requirement. Pin and document the chosen dependency version before the first runtime milestone.

The planned prototype scope includes NPCs, a populated multi-system world, basic economy/orders and persistent/background NPC simulation. None is implemented. Multiplayer is a later pure-multiplayer direction; there is no Django project, Gameserver, network transport, persistent game database or distributed simulation in the current repository. See [NPC and World Simulation](npc-and-world-simulation.md), [Economy and Quests](economy-and-quests.md), and [Multiplayer Architecture](multiplayer-architecture.md).

Principles:
- One game state owns authoritative data; UI and camera only present or consume it.
- Simulation is time-based and independent of render frequency.
- Systems communicate through small state snapshots or explicit actions, not mutual widget/NodePath manipulation.
- World objects are registered and expose a shared target representation.
- Panda3D `NodePath` objects belong to the scene/presentation layer; game rules and resource metadata do not depend on widgets.

## Shared systems and multiple consumers

The runtime, the standalone Map Editor under `map-editor/`, and a future authoritative server may consume the same game-owned data contracts and deterministic domain functions where their responsibilities overlap. Keep shared map schemas, validation, asset metadata and renderer-independent calculations free of Tkinter, `ShowBase`, `NodePath`, UI state and process-global runtime state. Keep filesystem/resource access explicit and presentation-specific rendering in adapters owned by the runtime or editor. A server must not need to import either UI or rendering code.

Refactor an existing system only when a concrete second consumer needs a cleaner boundary. Prefer a narrow extraction that preserves the current runtime behavior and public data contract, with focused tests proving both the shared function and its runtime integration. Reuse existing pure functionality such as `game/highway_geometry.py`; do not create duplicate editor rules or speculative framework layers. This reuse policy does not commit to a multiplayer protocol, server topology or technology.

## Runtime and data flow
The runtime entry point is `main.py`; `game/runtime.py` loads the starting map and owns the `ShowBase` window, one replaceable scene root, input adaptation and the flight/camera task. `game/flight.py` owns authoritative ship state and movement integration; `game/follow_camera.py` reads that state for presentation. `game/obj_pipeline.py` owns model NodePaths and asset loading, while `game/test_world.py` remains a separately callable deterministic test-scene builder.

```mermaid
flowchart LR
  I[Input adapter] --> C[Flight and action state]
  C --> S[Simulation: movement, weapons, status]
  S --> W[World objects and target state]
  S --> P[Presentation: ship and effects]
  W --> P
  S --> V[Camera controller]
  W --> U[HUD and object list]
  S --> U
  U --> G[DirectGUI window manager]
  G --> I
```

Each flight task update translates device state to a neutral input snapshot, updates orientation and movement using `dt`, then updates ship and camera presentation. The current implementation clamps long frame gaps to 0.1 s; a fixed-step accumulator remains a future option if repeatability requirements expand.

## Responsibilities and boundaries

| System | Owns or decides | Must not own |
|---|---|---|
| Application/task orchestration | Startup, runtime/window lifecycle, task order | Flight rules or HUD content |
| World/object registry | Registered objects, IDs, categories, lifecycle and selected target | Widget state or flight input |
| Input adapter | Key/mouse state, UI focus priority, actions | Persistent widget or ship-NodePath mutations |
| Flight controller | User speed input and rotation/maneuver inputs | Camera or UI layout |
| Movement simulation | Actual velocity, position, ship-profile acceleration/braking, time step; optional scene-specific constraints | Rendering and widget queries |
| Highway traversal | Shared route projection, route-frame motion, convergence, speed limits and gate-block ejection for an authorized actor | Route choice, pathfinding, general interaction authorization or presentation nodes |
| Stargate transit (planned) | Gate entry/commit/cancel state, destination preload and map/ship-frame transition | Highway route state/controller, route choice or editor auto-alignment settings |
| Ship/module adapter | JSON asset definitions, model resources, slot validation, assembly and visual nodes | Target selection or weapon cooldown rules |
| Combat attributes and damage logic | Immutable base attributes, deterministic effective-value calculation, instance-local shield/hull/energy state, recovery and hit-start component selection | Asset mutation, presentation or input polling |
| Weapon logic | Fire request, cooldown, energy-gated projectile spawning and projectile events | Device polling or authoritative reserve ownership |
| Targeting calculation | Pure intercept candidates for eligible mounts and the shared main-weapon lead point in `game/targeting.py` | HUD drawing, target selection policy, runtime candidate providers or NPC intent |
| Pathfinding (planned) | Route graph, distance cost, viable legs, intermediate stops and obstacle-aware route result | Ship steering or interaction execution |
| Autopilot (planned) | Route following, course correction and arrival state | Route choice, NPC intent or interaction authorization |
| NPC AI (planned) | Role, objective, combat/escape choice and use/resumption of shared systems | Separate movement, hit, navigation or damage rules |
| Economy/orders (planned) | Trade/mining/order rules and persistent progress contracts | Scene presentation or ship steering |
| Multiplayer authority (future) | Authoritative consequential state and explicit persistence/backend boundary | Client-authored hits or unvalidated durable state |
| Camera controller | Normal/travel/idle pose and smoothing | Ship movement or propulsion values |
| HUD/object list | Presentation of read-only state and UI actions | Authoritative target or ship values |
| Window manager | Visibility, focus, Z-order, position and docking state | Game logic or ship input interpretation |
| Debug/settings | Readouts and validated test parameters | Unrequested changes to normal gameplay |

## State and interfaces
At minimum, keep simple data models for `ShipState`, `WorldObject`/`Targetable` and `WindowState`. These are responsibility names, not existing classes or APIs. UI actions such as target changes and travel-drive toggles are commands to the owning logic. Displays read snapshots or read-only values.

A target needs a stable ID, category, display name, world reference and only the status values available for its type. An unmeasured shield value is `unavailable`, not an invented reading. HUD and object list consume the same target state.

## Scene and object lifecycle
At startup, `game/asset_loader.py` loads the versioned `sol` map and ship/module definitions by ID and validates project-relative resources. The runtime renders the map's optional equirectangular skybox and assembles the ship without adding test-world content, flight bounds or test-object collisions. `game/ship_assembly.py` resolves the selected ship's declared modules against its anchor metadata. The runtime owns and removes its scene root during reconstruction and teardown; rebuilding must not leave duplicate objects or modules. Asset definitions are immutable; per-instance flight values live in `FlightState`. Flight input and movement are implemented in `game/runtime.py` and `game/flight.py`; headless validation constructs the same deterministic map scene without a visible camera task.

Static map assets and weapon/engine effect assets are specified in [Asset Systems](asset-system.md). The loader supports the current map schema v1, optional skyboxes, asteroid instances and highway instances with explicit stable gate IDs. The runtime instantiates asteroid and placed highway-gate targets with independent instance state; gates use shared damage/recovery rules, while route geometry and sampled centerlines remain independent of gate visibility. `game/highway_traversal.py` owns shared renderer-independent route movement and gate interruption; the player runtime applies it to the starting-map Highway without adding route choice or general interaction authorization. NPC use is possible through the same controller boundary but no NPC runtime exists. Stargates are a distinct future inter-map system; `game/stargate_geometry.py` currently provides only its pure map-to-map orientation calculation and is not connected to the editor or runtime. Stargate transit must own a separate map-transition state and must not use `game/highway_traversal.py`. Factions, fields, stations, pathfinding and multi-system autopilot also remain future systems. Effect definitions are resolved from module `effect_id` references and supply immutable projectile or exhaust visuals; unsupported weapon families remain outside gameplay until authoritative simulation events exist. Engine particles use two configured systems per module, with the global Panda particle manager owning frame updates and cleanup bounded by the scene lifecycle.

Runtime target-velocity providers for moving targets, pathfinding, autopilot, NPC intent/combat, economy/orders and persistent simulation must communicate through data/state interfaces rather than scene nodes. P17's `game/targeting.py` is a pure calculation boundary; the player runtime currently supplies stationary asteroid snapshots and consumes the shared lead. Active weapon mounts contribute only when firing geometry, own-ship path and calculated range/lifetime permit an intercept; cooldown and energy are excluded from lead eligibility. The HUD weapon panel sends active-state commands to runtime, while actual shot spawning still enforces cooldown and energy. Other proposed module boundaries are described in their domain documents; those modules and their APIs do not exist yet.

`game/vfx.py` owns shared transient sprite rendering, radial/ring textures, fade timing and pooling. Weapon logic emits projectile/hit data; the runtime applies confirmed damage before requesting impact presentation. VFX nodes never participate in aiming, collision or damage. Effect assets configure the currently supported energy-projectile and engine-particle layers; unsupported weapon families remain outside gameplay until authoritative simulation events exist. Engine particles use two configured systems per module, with the global Panda particle manager owning frame updates and cleanup bounded by the scene lifecycle.

Each interactive object maps collision hits to a registered world object. Presentation nodes may be hierarchical; selection and filters operate on registered object data, not arbitrary geometry nodes.

## Input and flight
Translate device state once per simulation step into a neutral control state. The flight controller consumes it and current flight values; simulation updates movement. See [Flight Controls and Camera](flight-controls-and-camera.md) for bindings and limits. UI focus suppresses flight and firing actions.

## Camera
The camera reads ship pose, velocity and propulsion mode, smooths one shortest-path follow orientation and a bounded speed-based setback, then applies its position offset to the current ship position. This preserves rotational follow without accumulating translation lag. It does not set ship rotation or velocity.

## Targeting and interaction
The world registry is authoritative for target ID. Raycast hits and list selections issue the same selection action. An invalid world click clears selection; clicks in GUI regions never reach the world raycaster. See [Targeting and Interaction](targeting-and-interaction.md).

The input adapter maps the absolute full-viewport pointer to the player reticle, flight steering while dragging, and camera-ray firing. The OS cursor is hidden without capture, confinement or recentering. Target selection is a separate short-click action; target state and lead presentation do not steer the ship or redirect shots. See [Flight Controls and Camera](flight-controls-and-camera.md) and [Targeting and Interaction](targeting-and-interaction.md).

`game/targeting_ui.py` owns only 2D presentation: selected-target atlas corners, a clamped direction indicator shown only when the complete projected marker bounds leave the viewport, the player reticle sprite and an optional lead sprite. Runtime supplies the current target snapshot, camera/lens and cursor coordinate. Target direction uses camera-relative lens projection, including explicit handling for targets behind the camera. The player reticle is independent of weapon readiness. Lead calculation is active for selected stationary asteroid targets and active mounts with valid intercepts; cone and own-ship obstruction are checked, configured range and projectile lifetime bound the solution, and cooldown/energy are deliberately excluded. The lead remains hidden without valid candidates. Fire aim is not an intercept substitute.

## HUD and resources
Use Panda3D DirectGUI for the game HUD and in-game windows. The standalone Map Editor lives under `map-editor/`; its own entry point and Tkinter controls host a Panda3D render window, following the integration pattern in `model-viewer.py`. It imports shared game-owned data/domain functions directly and does not start the game runtime. Tkinter does not become a game runtime UI dependency. The viewer also provides verified references for OBJ triangle construction, textures, lighting, camera orbit and anchor orientation. See [Map Editor](map-editor.md) and [Test World and Rendering](test-world-and-rendering.md).

Resolve asset definitions by stable ID and their resources relative to the project root derived from the runtime source path, not the current working directory. Project models, sounds and textures are stored beneath `content/`. `game/asset_loader.py` validates JSON structure, schema version, required fields and referenced files; a load error identifies the resource and cause. A visual placeholder must not masquerade as the original asset. `requirements.txt` pins Panda3D 1.10.16, matching the verified active environment for the initial runtime.

## Configuration and debugging
Keep validated gameplay defaults centralized. Debug readouts use actual runtime values. Test changes are bounded, visible and resettable, and use a distinct debug path. See [Debugging and Settings](debugging-and-settings.md).

## Dependencies
Panda3D `ShowBase`, scene graph, windowing and DirectGUI provide the game runtime. Do not introduce another GUI framework into the game runtime. The standalone Map Editor is the documented Tkinter tooling exception; its Panda3D viewport reuses the game's rendering path. For simple raycasts/collision tests, evaluate Panda3D collision mechanisms before considering another physics dependency. A full physics simulation is outside prototype scope.

## Future world and server boundaries
Pathfinding plans a route; autopilot follows it; interaction logic validates and executes docking/gate/highway actions; NPC AI chooses goals and interrupts/resumes shared systems. Background NPC/economy state must transition consistently into detailed simulation without duplicate event resolution. A future Python Gameserver is the recommended owner for authoritative real-time state, with Django and durable storage behind explicit non-tick-critical service boundaries until detailed design and measurement. These systems are planned, not present; see [Navigation and Autopilot](navigation-and-autopilot.md), [NPC and World Simulation](npc-and-world-simulation.md), [Economy and Quests](economy-and-quests.md) and [Multiplayer Architecture](multiplayer-architecture.md).
