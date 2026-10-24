# Architecture

## Current state and principles
Panda3D is the runtime and 3D engine. `main.py` starts the game runtime; `model-viewer.py` remains a standalone preview tool using Panda3D `ShowBase`, Tkinter windows and a Panda task loop stepped by Tkinter `after`. The game runtime has basic flight simulation and a follow camera, target management authoritative within the current local runtime, and a compact DirectGUI status-HUD prototype. This local authority is not a server-authoritative multiplayer implementation. The full six-region HUD, object list, in-game settings and movable windows remain unimplemented.

`requirements.txt` pins Panda3D 1.10.16 for the current runtime.

The planned prototype scope includes NPCs, a populated multi-system world, basic economy/orders and persistent/background NPC simulation. None is implemented. Multiplayer is a later pure-multiplayer direction; there is no Django project, Gameserver, network transport, persistent game database or distributed simulation in the current repository. See [NPC and World Simulation](npc-and-world-simulation.md), [Economy and Quests](economy-and-quests.md), and [Multiplayer Architecture](multiplayer-architecture.md).

Principles:
- One game state owns authoritative data; UI and camera only present or consume it.
- Simulation is time-based and independent of render frequency.
- Systems communicate through small state snapshots or explicit actions, not mutual widget/NodePath manipulation.
- World objects are registered and expose a shared target representation.
- Panda3D `NodePath` objects belong to the scene/presentation layer; game rules and resource metadata do not depend on widgets.

## Long-term goals and feature-planning guidance

The long-term direction is a persistent, server-authoritative space MMORPG with NPCs, navigation, combat, economy, trade routes and a dynamic world. Current development remains focused on a playable prototype, including world design, navigation and autopilot. NPC roles, trade rules and economic behavior are not yet fully specified. Architectural preparation must enable that direction without turning each prototype feature into infrastructure work.

For each new feature plan:

1. Inspect the current implementation, relevant domain documentation, tests and planned dependencies. Treat documented future behavior as a requirement, not proof that a system or API already exists.
2. Identify existing systems and interfaces the feature can reuse. Check whether a small shared API, state model or other foundation is needed before the feature is fully designed, especially when multiple current or foreseeable consumers could benefit.
3. Separate necessary prerequisites from useful but optional preparation and decisions that can safely wait. Explain the requirement, alternatives, cost and drawbacks of a proposed foundation, including the option of introducing it later.
4. Recommend a preparatory task only when concrete gameplay or integration needs justify it. Keep it bounded and attached to the relevant feature roadmap; do not create a framework or a separate architecture project by default.
5. Preserve the established feature sequence unless a real dependency requires a change. Add headless capability and shared boundaries incrementally within the work that needs them, rather than requiring a wholesale runtime split first.

Plans should remain specific to the gameplay being designed. Do not settle undecided NPC roles, trade formulas, economy rules, persistence schemas or server technology merely to make an abstraction appear complete.

## Incremental simulation and shared rules

Existing gameplay systems are the starting point. Reuse `game/flight.py`, `game/weapons.py`, `game/damage.py` and other relevant rules for player and NPC behavior. NPC logic chooses intent and invokes shared movement, weapon, damage, navigation and interaction mechanisms; it must not independently reimplement those rules.

Make rules executable and testable without `ShowBase` or graphical scene objects when a concrete feature or test needs that boundary. Extract only the necessary logic while preserving current behavior and proving it with focused tests. Panda3D Core math types may remain in these rules for now; complete removal of Panda3D dependencies is not a goal in itself.

Active real-time and time-based background simulation are long-term requirements. A simulation-mode transition must not depend on visibility alone: visibility can inform relevance, alongside player interaction, occupied systems and relevant events. Define exact activation criteria, transition data and catch-up behavior with the gameplay that needs them; do not predefine a general simulation framework or speculative NPC schema.

Before implementing background progression that must survive absence or restart, determine which world and actor state must be restored and which events have consequential effects. Require reliable recovery and protection against applying the same resolved event twice before enabling that progression. Do not implement a database, persistence adapter or complete NPC data model in advance of those requirements.

The future goal is a headless, server-authoritative simulation that reuses game rules. Client-server-relevant gameplay actions should enter through the incremental local command boundary described in [Multiplayer Architecture](multiplayer-architecture.md); this boundary is not yet implemented. It does not justify building a separate server process, network protocol, replication, client prediction, database integration or distributed infrastructure during current prototype work. Select those boundaries only when a concrete deployment or measured requirement calls for them.

## Shared systems and multiple consumers

### P33 object lifecycle boundaries

P33 delivers six separate responsibilities: immutable object asset/resource definitions; static map-local identity/reference/transform data; mutable world state keyed by `(map_id, instance_id)`; explicit graphics-free domain operations; a narrow persistence contract with an in-memory implementation; and graphical presentation.

Damage, one-time destruction and due respawn run through small explicit domain operations using the existing damage rules. Time and respawn-delay selection are supplied explicitly for deterministic checks. Runtime orchestration calls these operations and applies their results to scene nodes, collision and target registration; a later authoritative caller can invoke the same rules without importing UI or rendering. Rebuilding a graphical scene must not reset authoritative health or scheduled respawns.

`game/world_object_state.py` defines validated state serialization and the keyed read/write operations required by this lifecycle. A defined persistence contract, an in-memory implementation and durable storage are separate deliverables: only the first two exist. The in-memory state does not survive process restart. No generic API framework, network protocol, database or Gameserver is included. Static map repository writes remain separate from mutable world-state persistence.

P33 owns the schema-v2 object/map migration and runtime presentation; P34 adds Map Editor interactions on that established schema without another competing migration. Until P34, the existing editor is not safe for generic-object authoring.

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

Each flight task update translates device state to a neutral input snapshot, updates orientation and movement using `dt`, then updates ship and camera presentation. The current implementation clamps long frame gaps to 0.1 s; a fixed-step accumulator remains a future option if repeatability requirements expand. `main.py --validate` uses a headless Panda3D runtime for resource and scene checks; it is not yet a renderer-independent simulation or a standalone server.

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
At startup, `game/asset_loader.py` loads the versioned `sol` map and ship/module definitions by ID and validates project-relative resources. The runtime renders the map's optional equirectangular skybox and assembles the ship without adding test-world content, flight bounds or test-object collisions. `game/ship_assembly.py` resolves the selected ship's declared modules against its anchor metadata. The runtime owns and removes its scene root during reconstruction and teardown; rebuilding must not leave duplicate objects or modules. Asset definitions are immutable; per-instance flight values live in `FlightState`. Flight input and movement are implemented in `game/runtime.py` and `game/flight.py`; current headless validation still constructs the Panda3D runtime and deterministic map scene.

Static map assets and shared emitter-effect assets are specified in [Asset Systems](asset-system.md). The loader supports the current map schema v1, optional skyboxes, asteroid instances and highway instances with explicit stable gate IDs. The runtime instantiates asteroid and placed highway-gate targets with independent instance state; gates use shared damage/recovery rules, while route geometry and sampled centerlines remain independent of gate visibility. `game/highway_traversal.py` owns shared renderer-independent route movement and gate interruption; the player runtime applies it to the starting-map Highway without adding route choice or general interaction authorization. NPC use is possible through the same controller boundary but no NPC runtime exists. Stargates are a distinct future inter-map system; `game/stargate_geometry.py` currently provides only its pure map-to-map orientation calculation and is not connected to the editor or runtime. Stargate transit must own a separate map-transition state and must not use `game/highway_traversal.py`. Factions, fields, stations, pathfinding and multi-system autopilot also remain future systems. Effect definitions are resolved from module `effect_id` references and supply immutable projectile or exhaust visuals; unsupported weapon families remain outside gameplay until authoritative simulation events exist. Thrusters adapt each module's shared emitter-effect asset to continuous exhaust emission through the shooting VFX renderer, with module-owned scaling and scene-bounded cleanup.

Runtime target-velocity providers for moving targets, pathfinding, autopilot, NPC intent/combat, economy/orders and persistent simulation must communicate through data/state interfaces rather than scene nodes. P17's `game/targeting.py` is a pure calculation boundary; the player runtime currently supplies stationary asteroid snapshots and consumes the shared lead. Active weapon mounts contribute only when firing geometry, own-ship path and calculated range/lifetime permit an intercept; cooldown and energy are excluded from lead eligibility. The HUD weapon panel sends active-state commands to runtime, while actual shot spawning still enforces cooldown and energy. Other proposed module boundaries are described in their domain documents; those modules and their APIs do not exist yet.

`game/shooting_vfx.py` owns the replacement `vfx-wpn-shooting` contract validation,
independent emitter schedules/random streams, sampled visual motion, world-history
trails, bounded shared geometry/node pools and GLSL appearance. The invisible shot
header samples actual projectile positions; the runtime starts it only from successful
spawn results and explicitly stops it on hits/expiry/removal, including shots that end
within their first simulation frame. Renderer state stays outside `WeaponSystem`.
`game/vfx.py` retains the separate pooled muzzle/confirmed impact/destruction sprites
and shared procedural textures. Runtime applies confirmed damage before requesting
impact presentation; header disappearance never implies damage. Neither presentation
path participates in aiming, collision, energy, cooldown or projectile physics.
Both gameplay and `--vfx-demo` use the same validated immutable emitter descriptions
and shooting renderer; the demo owns only synthetic trajectory/time/seed controls.
All nodes/resources are scene-owned and force-cleaned on rebuild/shutdown, while
ordinary projectile ends allow authored element/trail drains. Thruster modules adapt
the shared emitters to their configured continuous rate and thrust scaling; each
emitter's `bind_to_source` setting controls whether its particles follow the current
source transform, independent of whether the source is a weapon or thruster. They do
not use the old Panda particle-manager or mesh placeholder. See
[Asset Systems](asset-system.md) for the module fields, safety ceilings and explicit
desktop-acceptance limitations.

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
Pathfinding plans a route; autopilot follows it; interaction logic validates and executes docking/gate/highway actions; NPC AI chooses goals and interrupts or resumes shared systems. These systems are planned or incomplete as recorded in their domain documents. Background NPC/economy state must transition consistently into detailed simulation without duplicate event resolution; visibility alone must not determine whether an actor advances. Establish the required state and event guarantees before enabling persistent background progression.

The existing implementation plan sequences navigation, autopilot, NPC/persistence, economy and later server work in P19–P24. Use that plan as the feature roadmap: do not reorder working gameplay solely to create an architecture package, and do not treat its future packages as implemented systems. A future Python Gameserver is the recommended owner for authoritative real-time state. Django and durable storage remain candidate boundaries for later design and measurement, not current dependencies or implementation requirements. See [Navigation and Autopilot](navigation-and-autopilot.md), [NPC and World Simulation](npc-and-world-simulation.md), [Economy and Quests](economy-and-quests.md) and [Multiplayer Architecture](multiplayer-architecture.md).
