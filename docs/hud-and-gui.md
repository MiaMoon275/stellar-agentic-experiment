# HUD and GUI

## Principle
Build the HUD with Panda3D DirectGUI. Tkinter is used by the model viewer only and must not become a game runtime dependency. Widgets present game state and send actions; flight, weapons, targeting and object logic stay in their owning systems.

## Screen layout

| Region | Content and behavior |
|---|---|
| Upper left | Player portrait placeholder and player name. If no portrait exists, show a fixed neutral silhouette/initials; do not imply a failed asset is valid. |
| Upper center | Current target name, shield and hull status. With no target, show “No target” and empty bars. Mark unavailable values as `--`/“Unavailable”, never as a measured zero. |
| Upper right | Settings and debug-tool access. |
| Lower center | Separate own-ship shield and hull bars, including value/percentage. Both read authoritative ship status. |
| Lower right | Interactive object list in a table layout with `All`, `Enemies` and `Stationary` filters. Row selection uses the world target ID. |
| Lower left | Placeholder area for a future GUI window; its specific purpose remains open. Do not invent a game feature. |

## Layout and scaling
Anchor coordinates relative to Panda3D `aspect2d`; keep text and usable control sizes legible at 16:9, 16:10, 4:3 and narrow window sizes. Use 24 px reference margins. HUD regions have bounded maximum widths and minimum gaps. The upper-center target area remains centered; long names are truncated with a tooltip or wrapped rather than overlapping neighbors.

The lower-right list has a bounded viewport and internal scrolling. Status bars are at least 180 px wide at reference resolution and shrink to a documented minimum. Below a minimum window size, noncritical regions may collapse; they must not overlap. Recompute layout on resize. UI scaling follows available window size and pixel density, not simulation values.

## Visual hierarchy
Use restrained dark translucent surfaces, clear light text, fine rules and a small number of status accents. Do not rely on color alone; pair it with text/icons. Target state is the first signal at upper center, own shield/hull status is secondary at lower center, and the list is supporting information. UI should not permanently obscure the ship or target.

## Data and updates
HUD consumes a read-only snapshot or bounded values from game state. Normalize bars against valid maxima and update when values change. Distinguish unknown, missing and zero values. Target status and player status update from simulation events or the UI update loop; widgets must not query arbitrary game objects independently every frame.

Filters are defined as:
- `All`: every registered interactive object shown in the list.
- `Enemies`: objects categorized as `enemy`.
- `Stationary`: objects categorized as `stationary`, including stations and gates.

Maintain classification in object data, not inferred from display names. Rows contain at least name and category; add distance/status columns only when those values are reliable. Use scrolling for many entries; virtualization is unnecessary until performance demonstrates a need.

## Input priority and focus
GUI hit-testing takes priority over flight input. While a GUI window owns focus, consume colliding mouse/keyboard actions. Text-entry fields block WASD, propulsion wheel and mouse firing. Closing a window releases focus cleanly. Mouse drag outside the GUI is governed by [Flight Controls and Camera](flight-controls-and-camera.md).

## Acceptance criteria
- All six regions render without overlap at 16:9, 4:3 and a narrow window.
- World/list target changes update name, status and marker together.
- `All`, `Enemies` and `Stationary` show exactly their matching categories.
- Missing portrait and unknown status values use defined placeholders.
- A UI click/drag causes no ship rotation, background target selection or weapon action.
