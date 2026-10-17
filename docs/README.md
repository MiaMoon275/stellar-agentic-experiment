# SpaceGamePrototype - Development Documentation

## Purpose and scope
This documentation is the authoritative technical foundation for a playable 3D arcade space-flight prototype built with Panda3D. It defines intended behavior and records which systems are implemented; proposed behavior is not evidence that code exists.

As of 2026-10-16, the repository contains a Panda3D runtime entry point, a loaded empty starting map (`sol`) with a JSON-configured skybox, versioned JSON assets for `Interceptor-Mk1` and its three module types, weapon/engine effects, a central asset loader, a five-module assembly, arcade flight controls and a follow camera, plus target selection, a screen-space weapon reticle, per-muzzle convergent aiming, projectiles and prototype shield/hull damage. Project models, sounds and textures live under `content/`. The deterministic test-world builder remains available for isolated checks but is not part of startup. Weapon muzzle, confirmed impact and destruction visuals use a shared bounded sprite VFX pool; the Booster combines profiled particle layers with an optional throttle-scaled plume mesh. Module audio uses OpenAL exclusively. Kinetic, beam, rocket and explosive-weapon gameplay remain unsupported. Panda3D 1.10.16 is pinned in `requirements.txt`. The broader HUD, object-list and window-management systems are not implemented.

## Authority and precedence
1. [Quality and Acceptance](quality-and-acceptance.md) defines measurable completion criteria.
2. Each domain document defines required behavior and system boundaries.
3. [Architecture](architecture.md) assigns responsibilities, interfaces and data flow.
4. [Decisions and Open Questions](decisions-and-open-questions.md) separates verified facts from decisions and unresolved assumptions.
5. [Implementation Plan](implementation-plan.md) sequences work by dependency and may not silently weaken domain requirements.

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
- [NPC and World Simulation](npc-and-world-simulation.md)
- [Economy and Quests](economy-and-quests.md)
- [Multiplayer Architecture](multiplayer-architecture.md)
- [HUD and GUI](hud-and-gui.md)
- [Window Management](window-management.md)
- [Test World and Rendering](test-world-and-rendering.md)
- [Debugging and Settings](debugging-and-settings.md)
- [Implementation Plan](implementation-plan.md)
- [Quality and Acceptance](quality-and-acceptance.md)
- [Decisions and Open Questions](decisions-and-open-questions.md)

## Topic dependencies
Resource integration and coordinate conventions underpin ship assembly, static world assets and the test world. Map definitions, including empty-content maps and optional skybox resources, are loaded as assets. Fields, factions and map-content behavior beyond empty maps remain future work. The test-world builder enables repeatable flight and camera checks independently from startup. The interaction system and object registry provide one target state to both the HUD and object list. Window management extends the GUI without owning flight or game logic. Debug tools read system state and must not modify it implicitly.
Future combat rules, navigation, autopilot, NPC simulation, economy and multiplayer boundaries are defined by the linked domain documents; they are design requirements, not evidence those systems exist.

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
- **Present:** an interactive Wavefront OBJ viewer; a startable Panda3D runtime; a resource-aware OBJ/MTL/PNG loader; the loaded, empty `sol` map at galaxy position `(0, 0)` with a rendered `purple-glow.png` skybox; the fully mounted and target-registered `Interceptor-Mk1`; unbounded startup flight with no map-content collisions; independent camera-ray targeting, a reticle-driven aim point, per-muzzle convergent projectiles and shield/hull damage; a separate deterministic test-world builder; arcade flight controls; a normal/travel/idle follow camera; and a compact DirectGUI prototype for player and selected-target status.
- **Not present:** the complete six-region HUD, object list, window management and game settings. The status prototype is not full P7; a minimal weapon reticle is also present, while the separate joystick cross remains flight-control feedback.
- **Planned, not present:** screen-wide Freelancer-inspired mouse aiming and predictive lead display, multi-system navigation and autopilot, NPC AI and persistent/background world simulation, economy and quests, Django/backend integration, and multiplayer server/networking. The current single-player runtime does not implement these systems.
- **Not yet decided:** weapon/shield balance values and later gameplay systems.

The viewer uses Panda3D together with Tkinter, but Tkinter is only part of that tool. The game HUD uses Panda3D DirectGUI.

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
