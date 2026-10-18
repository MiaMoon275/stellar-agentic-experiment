# SpaceGamePrototype - Development Documentation

## Purpose and scope
This documentation is the authoritative technical foundation for a playable 3D arcade space-flight prototype built with Panda3D. It defines intended behavior and records which systems are implemented; proposed behavior is not evidence that code exists.

As of 2026-10-18, the repository contains a Panda3D runtime entry point, a schema-v3 `sol` starting map with a JSON-configured skybox, ten selectable asteroids and a four-gate test highway (one approach gate followed by a three-gate vertical loop), versioned JSON assets for `Interceptor-Mk1` and its three module types, weapon/engine effects, a central asset loader, a five-module assembly, arcade flight controls and a follow camera, plus target selection, independent 2D target/cursor/lead sprites, per-muzzle convergent aiming, projectiles and P16 combat attributes with instance-local shield/hull damage. P26 adds instance-local energy, spawned-shot energy costs and optional time-based energy/shield recovery; shield recovery waits three seconds after confirmed damage. The highway slice validates gate/map assets, draws a deterministic sampled centerline, registers selectable gate instances and applies instance-local weapon damage, recovery and persistence. The player can now enter/follow/exit the one-way `sol` highway through a shared renderer-independent traversal controller; damaged gates eject traversal and block bypass re-entry. General route selection, multi-system path planning, NPC use and shared autopilot/interaction execution remain unimplemented. The selected stationary-asteroid lead uses active mounts with valid firing geometry and intercept range/lifetime; cooldown and energy do not gate its display. A compact HUD panel toggles each mounted weapon's active state. All current combat values are provisional, and cargo simulation remains absent. Project models, sounds and textures live under `content/`. The deterministic test-world builder remains available for isolated checks but is not part of startup. Weapon muzzle, confirmed impact and destruction visuals use a shared bounded sprite VFX pool; the Booster combines profiled particle layers with an optional throttle-scaled plume mesh. Module audio uses OpenAL exclusively. Kinetic, beam, rocket and explosive-weapon gameplay remain unsupported. Panda3D 1.10.16 is pinned in `requirements.txt`. The broader HUD, object-list and window-management systems are not implemented.

## Authority and precedence
1. [Quality and Acceptance](quality-and-acceptance.md) defines measurable completion criteria.
2. [Scale Guide](scales.md) is the source of truth for model dimensions, size classes, envelopes, openings and clearances; domain and asset guides refer to these values rather than redefining them.
3. Each domain document defines required behavior and system boundaries.
4. [Architecture](architecture.md) assigns responsibilities, interfaces and data flow.
5. [Decisions and Open Questions](decisions-and-open-questions.md) separates verified facts from decisions and unresolved assumptions.
6. [Implementation Plan](implementation-plan.md) sequences work by dependency and may not silently weaken domain requirements.

If documents conflict, record and resolve the discrepancy in `decisions-and-open-questions.md` before implementation. A requirement is not evidence that a feature exists; verify existing behavior in code before extending it.

## Documents
- [Vision and Scope](vision-and-scope.md)
- [Architecture](architecture.md)
- [Asset Systems](asset-system.md)
- [Combat and Balancing](combat-and-balancing.md)
- [Flight Controls and Camera](flight-controls-and-camera.md)
- [Ship and Module System](ship-and-module-system.md)
- [Targeting and Interaction](targeting-and-interaction.md)
- [Navigation and Autopilot](navigation-and-autopilot.md)
- [Map Editor](map-editor.md)
- [NPC and World Simulation](npc-and-world-simulation.md)
- [Economy and Quests](economy-and-quests.md)
- [Multiplayer Architecture](multiplayer-architecture.md)
- [HUD and GUI](hud-and-gui.md)
- [Window Management](window-management.md)
- [Test World and Rendering](test-world-and-rendering.md)
- [Scale Guide](scales.md)
- [Debugging and Settings](debugging-and-settings.md)
- [Implementation Plan](implementation-plan.md)
- [Quality and Acceptance](quality-and-acceptance.md)
- [Decisions and Open Questions](decisions-and-open-questions.md)

## Topic dependencies
Resource integration and coordinate conventions underpin ship assembly, static world assets and the test world. Current runtime map definitions load validated asteroid and schema-v3 Highway instances, plus optional skybox resources. The planned Map Editor schema upgrades galaxy positions to XYZ while retaining XY-only occupancy. Highway traversal is implemented only for the player on the starting map; route planning, NPC use, fields, factions, Stargates, stations and general interaction execution remain future work. Stargates are a separate planned inter-map system with editor-authored alignment and a distinct transit lifecycle; they do not reuse Highway traversal. The Map Editor is a defined future authoring application; its supported content follows implemented game data, as specified in [Map Editor](map-editor.md). The test-world builder enables repeatable flight and camera checks independently from startup. The interaction system and object registry provide one target state to both the HUD and object list. Window management extends the GUI without owning flight or game logic. Debug tools read system state and must not modify it implicitly.
Future combat targeting, weapon controls, NPC simulation, navigation, autopilot, economy and multiplayer boundaries are defined by the linked domain documents; they are design requirements, not evidence those systems exist.

```mermaid
flowchart TD
  R[Existing assets and viewer reference] --> S[Ship and modules]
  R --> W[Test world and rendering]
  S --> F[Flight and camera]
  W --> F
  W --> T[Targeting and interaction]
  T --> H[HUD and object list]
  H --> M[Movable windows]
  F --> D[Debugging and settings]
  T --> D
```

## Current status
- **Present:** an interactive Wavefront OBJ viewer; a startable Panda3D runtime; a resource-aware OBJ/MTL/PNG loader; the schema-v3 `sol` map at galaxy position `(0, 0, 0)` with ten asteroids, one approach gate, a three-gate loop and the `purple-glow.png` skybox; integer XYZ galaxy-position loading with legacy XY compatibility; the pure Stargate orientation calculation (not yet connected to editor/runtime); the fully mounted and target-registered `Interceptor-Mk1`; unbounded startup flight with no test-world bounds or collision constraints; independent camera-ray targeting, sprite reticle, projection-sized selected-target corners, clamped off-screen indicator and stationary-asteroid lead, per-muzzle convergent projectiles, instance-local shield/hull/energy state, spawned-shot energy costs and optional time-based recovery; instance-local highway-gate damage/recovery with persistent zero-hull visibility and non-persistent destruction; player Highway traversal and damaged-gate interruption on the `sol` route; a pure additive effective-attribute calculator; a separate deterministic test-world builder; arcade flight controls; a normal/travel/idle follow camera; and a compact DirectGUI prototype with player/target status and per-mount weapon enable controls.
- **Not present:** the complete six-region HUD, object list, window management and game settings. The status prototype is not full P7; a minimal weapon reticle is also present, while the separate joystick cross remains flight-control feedback.
- **Planned, not present:** moving-target velocity providers and lead consumers, multi-system path planning and autopilot, general interaction authorization, NPC AI and persistent/background world simulation, economy and quests, Django/backend integration, and multiplayer server/networking. NPCs can later use the shared highway traversal controller, but no NPC runtime exists. The current runtime lead is limited to explicitly stationary asteroid targets.
- **Not yet decided:** balanced combat tunings, weapon-level scaling, cargo units beyond the current abstract capacity measure, and later gameplay systems. Energy/recovery rates and the three-second shield delay are prototype rules/configuration, not approved balance tuning.

The viewer uses Tkinter for its interface and embeds a Panda3D render window. The planned standalone Map Editor lives under `map-editor/` and starts from `map-editor/editor.py`; it uses the same UI/rendering split, imports reusable game-owned data/domain APIs, and does not start the game runtime. The game HUD and in-game windows use Panda3D DirectGUI. Shared renderer-independent rules and data contracts may be narrowly refactored for runtime, editor and future server consumers; multiplayer technology remains undecided.

## Recommended development order
1. Verify asset paths, OBJ/texture rendering, axes and anchor integration.
2. Add game startup, test world and fully equipped player ship.
3. Implement flight controls and normal/travel propulsion.
4. Add the three-state follow camera.
5. Implement shooting, object registration and 3D target selection.
6. Build the HUD with a shared target state and ship status.
7. Add the filtered object list and synchronize its selection.
8. Add movable, dockable settings and debug windows.
9. Integrate debug readouts and safe test settings.
10. Run the acceptance criteria in [Quality and Acceptance](quality-and-acceptance.md).

Detailed prerequisites and definitions of done are in the [Implementation Plan](implementation-plan.md).
