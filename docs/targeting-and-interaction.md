# Targeting and Interaction

## Source of truth
The world registry owns registered interactive objects. Each target has a stable ID, category, display name, spatial representation and only status values that are actually available. The current target ID belongs to world/game state, not the GUI. HUD, object list, debug display and world marker all read the same selection.

At minimum, a target record contains ID, position/NodePath, category (`enemy`, `stationary`, etc.), display name, interactivity and optional shield/hull values. Values without a simulation are labeled as test data or unavailable. These are requirements, not existing interfaces.

## 3D world selection
Panda3D collision facilities are sufficient for the prototype: a `CollisionRay` from the active camera, `CollisionTraverser` and a hit queue. Interactive objects receive simple collision solids and a mapping to their registered world object. GUI elements remain outside the world-raycast path.

Evaluate the left mouse gesture on release. Below the click threshold specified in [Flight Controls and Camera](flight-controls-and-camera.md), cast a ray; beyond it, treat the gesture only as flight rotation. Sort hits by distance and skip non-interactive hits. If interactive objects overlap, select the nearest valid target.

Clicking a non-interactive object or empty space clears the selection. A UI click never reaches the raycaster.

## Object-list selection
Each row contains a target ID, not an independent target state. Selecting a row issues the same `SelectTarget(id)` action as a 3D hit. Remove stale rows before display/selection if their world object no longer exists. No double-click is required.

Filters only change which rows are displayed; they do not implicitly change the current selection. If the selected target is hidden by the active filter, it remains selected and the upper target HUD stays synchronized. See [HUD and GUI](hud-and-gui.md).

## Feedback
Render a clearly visible, scale-aware marker on the selected object, for example brackets or a ring with a line to its position. Derive it from the current target ID rather than storing a persistent object flag. The HUD shows its name and available shield/hull data; with no selection it shows neutral placeholders instead of stale values.

If a selected object is removed, clear selection exactly once and update marker, HUD and list in the same state update.

## Extensibility and safety
Enemies, stations, gates and other objects use the same targeting protocol. Class-specific behavior does not belong in UI widgets. Targets are not automatically attackable; firing and selection are separate actions.

## Acceptance criteria
- Clicking an interactive test object selects its stable ID; displayed target name and marker agree.
- Selecting a list row displays and marks the same ID in the same update.
- A non-interactive hit cannot become a target; empty space clears an existing selection.
- Overlapping hits select the nearest interactive object.
- Changing filters does not change target ID.
- Removing a target clears its marker and data without accessing a stale world node.
