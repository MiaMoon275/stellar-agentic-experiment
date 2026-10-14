# Window Management

## Scope
At minimum, Settings and Debug Tools are movable, closable and dockable to screen edges. The lower-left HUD placeholder is not an additional specified interactive window.

Use Panda3D DirectGUI and its window/aspect mechanisms. The repository has no game window manager; Tkinter is only used by the preview tool. Do not add an external GUI framework.

## Shared window state
Each window has a stable ID, title, visibility, position, size, minimum size, focus/Z-order and optional dock state (`free`, `left`, `right`, `top`, `bottom`). Window contents are specific to each window. Shared management owns lifecycle and interaction; no window owns game logic.

Build content from DirectGUI components such as `DirectFrame`, buttons, labels and scroll containers. A title bar is the drag handle. Do not assume built-in complex docking; implement only the small edge-snapping behavior required here.

## Interaction rules
- Open via HUD button. Reopening an existing window brings it to the front.
- Close via title-bar button; Escape closes only the focused window. Closing Settings or Debug does not pause simulation.
- Drag only from the title bar. Free positions stay within the viewport; at least 32 px of the title bar remains reachable.
- Dock when within 24 px of a suitable edge. Clamp position/size to the safe content area. Dragging again undocks.
- Windows may overlap. If the available area is too small, preserve minimum size and reachable title bar and make content scrollable.
- Clicking a window brings it forward and gives it focus. Higher Z-order windows cover lower ones. HUD anchors are either intentionally covered or remain above windows; never allow accidental overlap.
- Store positions in viewport/aspect-relative coordinates and reproject after resize. Persistence across application restarts is optional for this prototype.

## Input priority
When a window is focused or the pointer is over an interactive GUI element, colliding input must not reach flight control, target raycasting or weapons. Dragging a title bar moves the window and does not rotate the ship. On close/focus loss, clear held game actions.

## Acceptance criteria
- Settings and Debug Tools open, close and can each be focused/fronted.
- Both windows move by the title bar, dock to all four suitable edges and undock.
- After resize, every title bar remains reachable; no window can become permanently lost outside the viewport.
- Window dragging triggers no flight rotation, firing or world-target selection.
- Window state does not change authoritative flight, weapon or target values.
