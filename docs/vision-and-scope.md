# Vision and Scope

## Goal
The prototype is a directly controllable 3D flight and interaction environment. The player pilots a modular ship through a spatially readable test area, selects objects in the world or a list, reads ship and target status, and fires simple test weapons.

The goal is a repeatable, playable technical prototype, not a complete campaign. The existing model viewer is a verified reference for rendering the available assets. Its Tkinter interface is not the game's GUI template.

The project-wide minimum PC target is AMD Ryzen 5 5600, 16 GB RAM and NVIDIA GeForce RTX 2060 with 6 GB VRAM. The project targets 1920x1068 at 60 FPS. The user accepted P35 on 2026-10-23 based on a reported 450–550 FPS while looking at the nebula and rotating; hardware, resolution, duration and field population were not recorded, so broader minimum-PC benchmark validation remains open. See [Quality and Acceptance](quality-and-acceptance.md).

## Core loop
1. Start the application and see the fully assembled ship in the test world.
2. Aim and move with the mouse, WASD, Q/E and the propulsion control.
3. Select test objects in the 3D view or object list.
4. Read target and ship status in the HUD and fire test weapons by holding the right mouse button.
5. Exercise travel drive, idle, collisions, GUI windows and debug displays in the same world.

## Feel and control philosophy
Input response is immediate and tied to simulation time, not render frame rate. Holding the left mouse button steers ship orientation; WASD maneuvers along local ship axes; Q/E rolls. The camera follows without destabilizing orientation. Propulsion is a visible, bounded setpoint. At zero, translation stops while rotation remains available. Exact mappings and state transitions are specified in [Flight Controls and Camera](flight-controls-and-camera.md).

## Spatial presentation
Use a Z-up coordinate system and the `+Y` forward axis declared by the model metadata. A restrained space background, visible grid and scale references make direction and distance legible. The ship remains the visual anchor; effects must not obscure target markers or readability.

## Required interactions
- Flight, propulsion and travel drive.
- Continuous firing with equipped weapon modules or neutral test effects.
- Selection of a registered world object by raycast or object list.
- Display of selected target and own-ship shield/hull status.
- Opening, moving, docking and closing settings and debug windows.

## Prototype scope
**Required prototype direction:** Panda3D application and reproducible startup; existing ship and compatible modules; arcade movement; combat with distinct shield/hull rules; shared targeting; a populated multi-system world; NPCs with reusable navigation and combat behavior; basic economy and orders/quests; and persistent, time-based background world/NPC state. The initial runtime slice, `sol` map with a test Highway geometry, player flight/weapons, target state, status HUD, object list, windows and debug systems have distinct implemented/planned status in [README](README.md) and [Implementation Plan](implementation-plan.md). The NPC world and economy remain design targets and are not present in code.

**Not part of the initial single-player prototype scope:** multiplayer networking and a pure-multiplayer release. Multiplayer is a later direction with an architectural goal of at least 1,000 simultaneous players, not a performance guarantee. A complete economy simulation, unrestricted procedural galaxy, realistic orbital/Newtonian simulation and unbounded damage complexity are also not required. The prototype does require foundational economy/orders and role-based NPC behavior, but their concrete formulas and full content remain staged work. PvP policy is deferred until server/PvP planning.

## Success criteria
The initial runtime slice is playable when it starts reproducibly, shows each intended module exactly once, decelerates smoothly to rest at zero user speed input without preventing rotation, switches between normal and travel speeds, fires continuously while requested, synchronizes target selection through both paths, and supports HUD/window workflows without input conflicts. The broader prototype is complete only when its staged NPC, navigation, economy, order and persistent-world criteria are also met. Measurable current and future criteria are in [Quality and Acceptance](quality-and-acceptance.md).

## Status
This document describes both the staged target scope and its implementation status. The repository has a Panda3D runtime, flight, camera, player weapons, target selection, prototype damage and compact status HUD. It does not yet contain NPC AI, navigation/autopilot, populated multi-system content, economy/orders, persistent world simulation or multiplayer infrastructure. Verified facts and unresolved decisions are listed in [Decisions and Open Questions](decisions-and-open-questions.md).
