# Vision and Scope

## Goal
The prototype is a directly controllable 3D flight and interaction environment. The player pilots a modular ship through a spatially readable test area, selects objects in the world or a list, reads ship and target status, and fires simple test weapons.

The goal is a repeatable, playable technical prototype, not a complete campaign. The existing model viewer is a verified reference for rendering the available assets. Its Tkinter interface is not the game's GUI template.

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
**Required:** Panda3D application and reproducible startup; existing ship and compatible modules; test world with cubes and interactive test objects; arcade movement and three camera states; basic firing loop; a single authoritative target state; HUD, filtered object list, movable windows and debug readouts.

**Explicitly excluded:** multiplayer, quests, a full economy, persistent saves, extensive enemy AI, a procedural galaxy, realistic orbital/Newtonian simulation, complex damage simulation and content beyond the test world. These are possible later extensions, not prerequisites.

## Success criteria
The prototype is playable when it starts reproducibly, shows each intended module exactly once, decelerates smoothly to rest at zero user speed input without preventing rotation, switches between normal and travel speeds, fires continuously while requested, synchronizes target selection through both paths, and supports HUD/window workflows without input conflicts. Measurable criteria are in [Quality and Acceptance](quality-and-acceptance.md).

## Status
This document describes the target state. The current repository contains neither the core game loop nor these game systems. Verified facts and unresolved questions are listed in [Decisions and Open Questions](decisions-and-open-questions.md).
