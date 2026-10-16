# SpaceGamePrototype - Development Documentation

## Purpose and scope
This documentation is the authoritative technical foundation for a playable 3D arcade space-flight prototype built with Panda3D. It defines intended behavior and records which systems are implemented; proposed behavior is not evidence that code exists.

As of 2026-10-15, the repository contains a Panda3D runtime entry point, versioned JSON assets for `Interceptor-Mk1`, its three module types, two layered weapon shot profiles and a Booster exhaust profile, a central asset-ID loader, a five-module assembly, a deterministic test world, arcade flight controls and a follow camera, plus P6 target selection, a screen-space weapon reticle, per-muzzle convergent aiming, projectiles and prototype shield/hull damage. Weapon muzzle, confirmed impact and destruction visuals use a shared bounded sprite VFX pool; the Booster combines profiled particle layers with an optional throttle-scaled plume mesh. All supported visuals are data-driven and module audio uses OpenAL exclusively. Kinetic, beam, rocket and explosive-weapon gameplay remain unsupported. Panda3D 1.10.16 is pinned in `requirements.txt`. The broader HUD, object-list and window-management systems are not implemented.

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
- [Flight Controls and Camera](flight-controls-and-camera.md)
- [Ship and Module System](ship-and-module-system.md)
- [Targeting and Interaction](targeting-and-interaction.md)
- [HUD and GUI](hud-and-gui.md)
- [Window Management](window-management.md)
- [Test World and Rendering](test-world-and-rendering.md)
- [Debugging and Settings](debugging-and-settings.md)
- [Implementation Plan](implementation-plan.md)
- [Quality and Acceptance](quality-and-acceptance.md)
- [Decisions and Open Questions](decisions-and-open-questions.md)

## Topic dependencies
Resource integration and coordinate conventions underpin ship assembly, static world assets and the test world. The static world/faction asset system is documented as a future requirement; only ship and module definitions are currently loaded as assets. The test world enables repeatable flight and camera checks. The interaction system and object registry provide one target state to both the HUD and object list. Window management extends the GUI without owning flight or game logic. Debug tools read system state and must not modify it implicitly.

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
- **Present:** an interactive Wavefront OBJ viewer; a startable Panda3D runtime; a resource-aware OBJ/MTL/PNG loader; the fully mounted and target-registered `Interceptor-Mk1`; fixed test objects with swept-sphere ship collisions and world bounds; independent camera-ray targeting, a reticle-driven aim point, per-muzzle convergent projectiles and shield/hull damage; a background, reference grid, XYZ axes and noninteractive scale cubes; arcade flight controls; and a normal/travel/idle follow camera.
- **Not present:** the broader HUD/status panels, object list, window management and game settings. A minimal weapon reticle is present; the separate joystick cross remains flight-control feedback.
- **Not yet decided:** weapon/shield balance values and later gameplay systems.

The viewer uses Panda3D together with Tkinter, but Tkinter is only part of that tool. The game HUD will be newly implemented with Panda3D DirectGUI.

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
