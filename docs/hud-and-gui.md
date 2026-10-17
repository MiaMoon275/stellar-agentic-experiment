# HUD and GUI

## Principle
Build the HUD with Panda3D DirectGUI. Tkinter is used by the model viewer only and must not become a game runtime dependency. Widgets present game state and send actions; flight, weapons, targeting and object logic stay in their owning systems.

## Screen layout

### P14/P15 compact status group
The current player status group is anchored at bottom center and occupies approximately one-sixth of the viewport width. It contains three compact rows in energy/shield/hull order, with no player name or numeric status text. Shield and hull use blue/red `bar_square_small_square.png` tiles; each tile is 12 by 8 physical pixels, with 2-pixel tile gaps and 2-pixel panel insets. Tile count follows available viewport pixels and the proportional status-panel width. A rounded integer prefix is visible: 0 has no colored tiles, 100% has all tiles, damage hides tiles from the right, and regeneration restores the prefix from the right. Energy uses the same proportional display with yellow tiles, based on the player's current energy and maximum energy; if either value is unavailable, the full muted-yellow row remains visible and does not imply charge. A known zero with a valid maximum displays an empty, undimmed row. Runtime energy is instance-local and is consumed by spawned weapon shots, then regenerated only when its optional recovery rate is configured. Unknown shield/hull rows are hidden; known zero keeps its empty track visible. A plain integer speed readout sits in its own same-height panel 2 pixels to the right, sized for at least three digits with interior padding, and displays actual flight velocity magnitude without a unit or label. Both panels grow to the larger content height and pad their contents; pixel-space margins and tile positions are recomputed from the current viewport on each resize. The existing `ui_scale` configuration does not change the status width proportion; speed and status remain presentation-only.

The selected-target panel is compact and anchored at the upper right. It contains the target name and the existing shield/hull display. Hide the entire panel when there is no selected active target; do not replace it with a “No target” placeholder. The player status colors remain blue for shield and red for hull. General HUD text uses twice the prior baseline size, independent of `text_scale`; text may still be narrowed only to fit under the existing viewport constraints. Keep `text_scale` in configuration for future independently adjustable UI. For the text-free player bars, an unavailable status hides its track while a known zero value leaves the empty track visible.

| Region | Content and behavior |
|---|---|
| Upper right | Current P14 target display: compact target name and shield/hull status, shown only while an active target is selected. |
| Bottom center | Current P14/P15 player display: unavailable energy indicator above shield and hull, no labels or values; an integer actual-speed readout is visually connected in an adjacent panel on the right. |
| Other regions | The portrait, settings/debug access, object list and other full-HUD regions are not part of the P14 prototype. Add them only as separately scoped work without moving or obscuring the current status group. |

### Targeting sprites
The selected target uses four independently tintable corner sprites from the 2x2 `content/textures/ui/target_marker.png` atlas. Their bounds follow the camera projection of the target collision radius and honor a configurable pixel minimum. When the projected center is outside the viewport, hide the frame and clamp a separate direction sprite inside the viewport. The player reticle uses `content/textures/ui/crosshairs/crosshair-162.png` and follows the existing mouse screen coordinate. A separate `crosshair-179.png` lead sprite is hidden unless a real world-space intercept is supplied; no such provider currently exists, and the current camera-ray fire aim must never be substituted.

## Layout and scaling
Anchor coordinates relative to Panda3D `aspect2d`; keep text and usable control sizes legible at 16:9, 16:10, 4:3 and narrow window sizes. Use 24 px reference margins. HUD regions have bounded maximum widths and minimum gaps. The upper-center target area remains centered; long names are truncated with a tooltip or wrapped rather than overlapping neighbors.

The status panels fit the aspect2d viewport and reflow on resize. The P14 player block maintains approximately one-sixth of the viewport width; the target panel is anchored upper right. `ui_scale` changes panel/control size independently from `text_scale`, except for the P14 player block width, which maintains its approximate one-sixth viewport proportion. Target status bars retain their segmented treatment. Status panels use the screwless `panel_square.png` texture; `panel_opacity` controls every panel background from 0.0 to 1.0.

## Visual hierarchy
Use restrained dark translucent surfaces, clear light text, fine rules and a small number of status accents. Do not rely on color alone; pair it with text/icons where labels exist. The P14 target panel is at the upper right; the bottom-center player bars and connected speed numeral are secondary. UI should not permanently obscure the ship or target.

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
