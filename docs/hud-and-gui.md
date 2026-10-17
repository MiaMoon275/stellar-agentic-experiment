# HUD and GUI

## Principle
Build the HUD with Panda3D DirectGUI. Tkinter is used by the model viewer only and must not become a game runtime dependency. Widgets present game state and send actions; flight, weapons, targeting and object logic stay in their owning systems.

## Screen layout

### P14/P15 compact status group
The current player status group is anchored at bottom center and occupies approximately one-sixth of the viewport width. It contains three compact rows in energy/shield/hull order, with no player name or numeric status text. Shield and hull use blue/red `bar_square_small_square.png` tiles; each tile is 12 by 8 physical pixels, with 2-pixel tile gaps and 2-pixel panel insets. Tile count follows available viewport pixels and the proportional status-panel width. A rounded integer prefix is visible: 0 has no colored tiles, 100% has all tiles, damage hides tiles from the right, and regeneration restores the prefix from the right. Energy uses the same proportional display with yellow tiles, based on the player's current energy and maximum energy; if either value is unavailable, the full muted-yellow row remains visible and does not imply charge. A known zero with a valid maximum displays an empty, undimmed row. Runtime energy is instance-local and is consumed by spawned weapon shots, then regenerated only when its optional recovery rate is configured. Unknown shield/hull rows are hidden; known zero keeps its empty track visible. A plain integer speed readout sits in its own same-height panel 2 pixels to the right, sized for at least three digits with interior padding, and displays actual flight velocity magnitude without a unit or label. Panel height is calculated from the status rows and speed glyph bounds; the speed glyph is optically centered when layout runs. Speed changes replace only its text and do not reposition, resize or rescale it. The pixel-space margins, tile positions and panel dimensions are recomputed from their stable layout inputs after window resize events, so repeated resizes do not accumulate transforms. The existing `ui_scale` configuration does not change the status width proportion; speed and status remain presentation-only.

The selected-target panel is anchored at the upper right and contains the target name and shield/hull bars with readable values. Hide the entire panel when there is no selected active target; do not replace it with a “No target” placeholder. The player status colors remain blue for shield and red for hull. General HUD text uses twice the prior baseline size, independent of `text_scale`, with a shared effective text-scale floor of `0.032` for supported aspect ratios from 0.55 upward; labels are fitted within their reserved space. More extreme aspect ratios keep the fit-to-width fallback. Keep `text_scale` in configuration for future independently adjustable UI. For the text-free player bars, an unavailable status hides its track while a known zero value leaves the empty track visible.

| Region | Content and behavior |
|---|---|
| Upper right | Current P14 target display: compact target name and shield/hull status, shown only while an active target is selected. |
| Bottom center | Current P14/P15 player display: energy, shield and hull rows without labels or values; an integer actual-speed readout is visually connected in an adjacent panel on the right. |
| Bottom right | Compact installed-weapons panel with one active toggle per weapon mount. A toggle changes mount active state, which gates both projectile requests and lead candidates. |
| Other regions | The portrait, settings/debug access, object list and remaining full-HUD regions are not part of the current prototype. Add them only as separately scoped work without moving or obscuring existing groups. |

### Targeting sprites
The selected target uses four independently tintable corner sprites from the 2x2 `content/textures/ui/target_marker.png` atlas. Their bounds follow the camera projection of the target collision radius and honor a configurable pixel minimum. The marker remains at its projected size and may extend beyond the viewport; the separate, viewport-clamped direction sprite appears only when the marker's complete projected bounds no longer intersect the visible area. The two displays are mutually exclusive. Positions use Panda3D `aspect2d`: horizontal coordinates span `-aspect` to `+aspect`, vertical coordinates span `-1` to `+1`, with positive Z upward. In this atlas/API naming convention, `target_top_left` and `target_top_right` are intentionally placed below the projected center; `target_bottom_left` and `target_bottom_right` are placed above it. Do not infer screen-side placement from the `top`/`bottom` names or swap this ordering. Pixel sizes convert using `2 / viewport_height`; target projection is calculated in camera coordinates, independent of ship coordinates. For a target behind Panda3D's +Y-forward camera, the direction projection uses `(camera_x, -camera_y, camera_z)`: depth is made positive without flipping horizontal or vertical direction. Exactly behind the camera, where horizontal and vertical direction are both zero, the stable tie-break points right. The player reticle uses `content/textures/ui/crosshairs/crosshair-162.png`, follows the current mouse screen coordinate and is independent of weapon cooldown/readiness. A separate `crosshair-179.png` lead sprite remains hidden unless a real world-space intercept is supplied; the current camera-ray fire aim must never be substituted.

Lead candidates include active mounts with valid firing geometry, a clear own-ship path and an intercept within configured range and projectile lifetime. Cooldown and energy availability do not affect lead visibility; they continue to gate actual projectile spawning.

## Layout and scaling
Anchor coordinates relative to Panda3D `aspect2d`; keep text and usable control sizes legible at 16:9, 16:10, 4:3 and narrow window sizes. HUD layout uses the current viewport dimensions and stable panel/text reference values on each window event; it does not scale or offset from prior layout results. Use 24 px reference margins. HUD regions have bounded maximum widths and minimum gaps. The selected-target panel is upper-right anchored; long target names are truncated to the existing character limit rather than overlapping status values.

The status panels fit the aspect2d viewport and reflow after window resize events. The P14 player block maintains approximately one-sixth of the viewport width; the target panel is anchored upper right; the weapons panel is anchored lower right and moves above the player status group if their bounds would overlap. `ui_scale` changes panel/control size independently from `text_scale`, except for the P14 player block width, which maintains its approximate one-sixth viewport proportion. Target status bars retain their segmented treatment. Status panels use the screwless `panel_square.png` texture; `panel_opacity` controls every panel background from 0.0 to 1.0. Manual HUD tuning values for text, colors, panel dimensions, bar geometry and row spacing are grouped as `HUD_*` constants at the top of `game/hud.py`.

## Visual hierarchy
Use restrained dark translucent surfaces, clear light text, fine rules and a small number of status accents. Do not rely on color alone; pair it with text/icons where labels exist. The P14 target panel is at the upper right; the bottom-center player bars and connected speed numeral are secondary. The weapon panel presents installed weapon names and checked/unchecked active state. UI should not permanently obscure the ship or target.

## Data and updates
HUD consumes a read-only snapshot or bounded values from game state. Normalize bars against valid maxima and update when values change. Distinguish unknown, missing and zero values. Target status and player status update from simulation events or the UI update loop; the weapon list receives mount IDs, labels and active flags, and emits a toggle action to runtime. Widgets must not query arbitrary game objects independently every frame.

Filters are defined as:
- `All`: every registered interactive object shown in the list.
- `Enemies`: objects categorized as `enemy`.
- `Stationary`: objects categorized as `stationary`, including stations and gates.

Maintain classification in object data, not inferred from display names. Rows contain at least name and category; add distance/status columns only when those values are reliable. Use scrolling for many entries; virtualization is unnecessary until performance demonstrates a need.

## Input priority and focus
GUI hit-testing takes priority over flight input. While a GUI window owns focus, consume colliding mouse/keyboard actions. The weapon panel captures left-click selection and right-click firing input while the pointer is inside its bounds. Text-entry fields block WASD, propulsion wheel and mouse firing. Closing a window releases focus cleanly. Mouse drag outside the GUI is governed by [Flight Controls and Camera](flight-controls-and-camera.md).

## Acceptance criteria
- The status, target and weapon panels remain within the viewport and do not overlap at 16:9, 4:3 and a narrow window.
- Each installed weapon has a toggle whose active state is reflected by both firing and lead-candidate selection.
- World/list target changes update name, status and marker together.
- `All`, `Enemies` and `Stationary` show exactly their matching categories.
- Missing portrait and unknown status values use defined placeholders.
- A UI click/drag causes no ship rotation, background target selection or weapon action.
