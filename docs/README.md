# SpaceGamePrototype - Development Documentation

## Purpose and scope
VFX1 shooting presentation now has an in-place replacement implementation using
independent declarative emitters and sampled world-history trails. See
[Asset Systems](asset-system.md#shared-emitter-effects) for authoring/demo controls and
[VFX1](implementation-plan.md#vfx1---configurable-weapon-shooting-effects-and-asset-pipeline) for actual
validation evidence and remaining desktop/performance gates. This is not a claim of
completed visible acceptance.

VFX3 makes emitter effects reusable by weapons and thrusters, with per-thruster
emission and thrust-scaled size/lifetime settings. Headless implementation checks
do not substitute for visible Windows acceptance. See
[VFX3](implementation-plan.md#vfx3---shared-emitter-effects-for-weapons-and-thrusters).

This documentation is the authoritative technical foundation for a playable 3D arcade space-flight prototype built with Panda3D. It defines intended behavior and records which systems are implemented; proposed behavior is not evidence that code exists.

As of 2026-10-23, the repository contains a Panda3D runtime entry point and a schema-v3 `sol` starting map with a JSON-configured skybox, Highway data and a map-local field placement. The minimum-PC target is Ryzen 5 5600, 16 GB RAM and RTX 2060 6 GB, with a project performance target of 1920x1068 at 60 FPS. P35's FPS outcome was accepted by the user on 2026-10-23 after a report of 450–550 FPS while looking at the nebula and rotating; hardware, resolution, run duration and field population were not recorded, so representative minimum-PC profiling remains unverified. An earlier 35–36 FPS short run is historical and does not describe the accepted run. Generic object definitions, map transforms, graphics-free damage/destruction/UTC-respawn rules and a validated in-memory state store are implemented; this store does not survive process restart. P35 adds reusable field templates, and P37 adds deterministic target-driven object generation with practical saturation; P38 implements Map Editor field-asset and map-placement authoring, with visible desktop acceptance pending. Fields retain Highway clearance and a bounded raymarched nebula on an ellipsoid proxy with 16 samples per visible fragment. Durable persistence, particles, NPC spawns and networking remain later work. The repository also contains a standalone Tkinter/Panda3D Map Editor under `map-editor/`, shared map schema/repository/presentation APIs, versioned JSON assets for `Interceptor-Mk1` and its three module types, shared emitter effects for weapons and thrusters, a five-module assembly, arcade flight controls and a follow camera, plus targeting, projectiles and P16/P26 instance-local combat state. P33's visible acceptance for rendering, selection, scaling, destruction and respawn has been accepted by the user. Physical player-ship/world-object collision is deferred until a collision system is defined; this does not block P33. The P30/P32 editor baseline and P34's generic-object authoring, transforms, duplication and viewport interactions have been accepted by the user after successful visible desktop inspection. Visible acceptance for P30/P32 and P34 is closed. The player can enter/follow/exit the one-way `sol` highway; general route selection, multi-system path planning, NPC use and shared autopilot/interaction execution remain unimplemented. All current combat values are provisional, cargo simulation remains absent, and kinetic/beam/rocket/explosive gameplay is unsupported. Project models, sounds and textures live under `content/`; Panda3D 1.10.16 is pinned in `requirements.txt`. The broader HUD, object-list and window-management systems remain incomplete.

## Authority and precedence
1. [Quality and Acceptance](quality-and-acceptance.md) defines measurable completion criteria.
2. [Scale Guide](scales.md) is the source of truth for model dimensions, size classes, envelopes, openings and clearances; domain and asset guides refer to these values rather than redefining them.
3. Each domain document defines required behavior and system boundaries.
4. [Architecture](architecture.md) assigns responsibilities, interfaces and data flow.
5. [Decisions and Open Questions](decisions-and-open-questions.md) separates verified facts from decisions and unresolved assumptions.
6. [Implementation Plan](implementation-plan.md) sequences work by dependency and may not silently weaken domain requirements.
7. [Planned Features](planned-features.md) records unnumbered feature plans that are not yet assigned implementation packages.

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
- [Planned Features](planned-features.md)
- [Quality and Acceptance](quality-and-acceptance.md)
- [Decisions and Open Questions](decisions-and-open-questions.md)

## Topic dependencies
Resource integration and coordinate conventions underpin ship assembly, generic map objects, fields and the test world. Current runtime map definitions use schema v3 with validated object and Highway instances, map-local field placements, explicit stable gate IDs, integer XYZ galaxy coordinates and XY-only occupancy. The standalone Map Editor shares the map APIs, renders maps without starting gameplay and supports generic-object authoring under P34 and field authoring under P38. Highway traversal is implemented only for the player on the starting map; route planning, NPC use, factions, Stargates, stations and general interaction execution remain future work. Stargates are a separate planned inter-map system with editor-authored alignment and a distinct transit lifecycle; they do not reuse Highway traversal. The Map Editor's supported content follows implemented game data, as specified in [Map Editor](map-editor.md). The test-world builder enables repeatable flight and camera checks independently from startup. The interaction system and object registry provide one target state to both the HUD and object list. Window management extends the GUI without owning flight or game logic. Debug tools read system state and must not modify it implicitly.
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
- **Present:** an interactive Wavefront OBJ viewer; a startable Panda3D runtime; a resource-aware OBJ/MTL/PNG loader; the schema-v3 `sol` map at galaxy position `(0, 0, 0)` with the `purple-glow.png` skybox and authored Highway data; immutable `object` assets with typed category/targetability and validated resource/configuration references; P35 reusable field templates and map placements, deterministic generated objects, Highway clearance and a bounded raymarched nebula volume; object position/rotation transforms; graphics-free object damage, one-time destruction, absolute UTC respawn and a state-serialization/in-memory-store contract; runtime object rendering, selection, projectile collision, scaling and respawn driven from that state; integer XYZ galaxy-position loading without legacy XY compatibility; a standalone Map Editor in `map-editor/` with accepted P30/P32 Galaxy/editor workflows and P34 generic-object authoring, transforms, duplication and viewport interactions; the pure Stargate orientation calculation (not yet connected to editor/runtime); the fully mounted and target-registered `Interceptor-Mk1`; unbounded startup flight with no test-world bounds or collision constraints; independent camera-ray targeting, sprite reticle, projection-sized selected-target corners, clamped off-screen indicator and stationary-asteroid lead, per-muzzle convergent projectiles, instance-local shield/hull/energy state, spawned-shot energy costs and optional time-based recovery; instance-local highway-gate damage/recovery with persistent zero-hull visibility and non-persistent destruction; player Highway traversal and damaged-gate interruption on the `sol` route; a pure additive effective-attribute calculator; a separate deterministic test-world builder; arcade flight controls; a normal/travel/idle follow camera; and a compact DirectGUI prototype with player/target status and per-mount weapon enable controls. P30/P32 baseline, P33's visible object lifecycle and P34's visible Map Editor acceptance are accepted by the user; player-ship/world-object physical collision is deferred.
- **Not present:** the complete six-region HUD, object list, window management and game settings. Field editor authoring and visible/performance acceptance for the P35 nebula are also pending. The status prototype is not full P7; a minimal weapon reticle is also present, while the separate joystick cross remains flight-control feedback.
- **Planned, not present:** moving-target velocity providers and lead consumers, multi-system path planning and autopilot, general interaction authorization, NPC AI and persistent/background world simulation, economy and quests, Django/backend integration, and multiplayer server/networking. NPCs can later use the shared highway traversal controller, but no NPC runtime exists. Generic world-object durable storage, restart recovery and server integration are not implemented or implied by P33's in-memory store. The current runtime lead is limited to explicitly stationary asteroid targets.
- **Not yet decided:** balanced combat tunings, weapon-level scaling, cargo units beyond the current abstract capacity measure, and later gameplay systems. Energy/recovery rates and the three-second shield delay are prototype rules/configuration, not approved balance tuning.

The viewer uses Tkinter for its interface and embeds a Panda3D render window. The standalone Map Editor lives under `map-editor/` and starts from `map-editor/editor.py`; it uses the same UI/rendering split, imports reusable game-owned data/domain APIs, and does not start the game runtime. The game HUD and in-game windows use Panda3D DirectGUI. Shared renderer-independent rules and data contracts may be narrowly refactored for runtime, editor and future server consumers; multiplayer technology remains undecided. P30/P32 core workflows and visible acceptance are accepted; P33's visible rendering, selection, scaling, destruction and respawn checks are accepted; P34 has been accepted by the user after successful visible desktop inspection.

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
