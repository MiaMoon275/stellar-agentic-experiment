# Map Editor

## Purpose and authority

The Map Editor is a standalone authoring application for the game's galaxy and map data. Its project directory is `map-editor/`, with `map-editor/editor.py` as its entry point when launched from the repository root. It must reflect the current implemented game systems, not create editor-only substitutes for missing gameplay systems.

This document defines the editor's product scope and authoring rules. The domain documents remain authoritative for gameplay data and behavior. A design in this document does not mean that its editor or game feature is implemented. When requirements conflict, resolve them in [Decisions and Open Questions](decisions-and-open-questions.md) before implementation.

At the end of an implementation package, update the editor only when that package adds or changes game data or presentation that is relevant to map authoring. Unrelated gameplay features do not require an editor update. Editor work must not be pulled forward to expose unimplemented game content.

## Architecture

- Launch the editor from the repository root using `python map-editor/editor.py`. Editor-specific UI, selection, history and viewport orchestration live under `map-editor/`; shared domain/data functionality remains in its owning project modules. Resolve the project root from the entry-point location, not from an assumed working directory.
- The editor must not import or instantiate the game runtime, player simulation, NPC runtime, combat loop or flight controls. It calls only the shared game functions it needs for map/asset discovery, validation, metadata and route geometry, and reads/writes the central project assets and map files in place.
- Reuse the game's Panda3D `ShowBase`, asset loading, model pipeline, lighting, skybox and relevant scene presentation. Keep authoritative map data separate from `NodePath` presentation and UI state.
- Build editor panels, menus, lists, dialogs and property controls with Tkinter. Panda3D owns only the 3D rendering viewport; do not use DirectGUI for editor controls.
- The main File/Edit/View/Tools/Objects/Help bar uses ordinary Tk controls and frame popups, not a native `tk.Menu` menubar. Open menus with Alt+F/E/V/T/O/H or F10; move between menus with Left/Right, move through items with Up/Down, and dismiss with Escape. Existing command shortcuts and check/radio controls remain available. Context menus are separate and retain their existing behavior.
- Follow the integration pattern in `model-viewer.py`: create a Tk root and viewport frame, create the Panda3D window as an undecorated child of that frame, resize it with the frame, and advance Panda tasks from the Tk event loop. Keep the Tk main loop authoritative for editor UI and close both toolkits cleanly.
- This is a tooling-specific exception. The game HUD and in-game windows continue to use Panda3D DirectGUI; Tkinter must not become a game runtime UI dependency.
- Reuse the existing validated asset definitions and map rendering wherever they cover the supported editor content. Do not create a second object or navigation rules implementation.
- Before building editor workflows, prepare the smallest shared APIs needed by more than one consumer. Keep map schemas, validation and deterministic game rules independent of Tkinter, `ShowBase`, `NodePath` and process-global runtime state; separate these from file/resource I/O and renderer-specific presentation. The runtime and editor use the same authoritative definitions and calculations. A future server may reuse the domain/data APIs without depending on editor UI or Panda3D presentation; this does not select multiplayer technology.
- Existing renderer-independent functionality such as `game/highway_geometry.py` should be reused as-is unless a concrete consumer need exposes a boundary that requires refactoring. Do not refactor unrelated systems or create speculative general-purpose frameworks.
- The editor may preview current map presentation without instantiating unrelated gameplay systems. Preview-only gizmos, grids and route lines must remain editor presentation and must not be saved as game objects.

## Feature boundary

The editor is a complete world editor over time, but its active feature set is limited to game features that have been implemented and whose data is relevant to map authoring. Extend it when those features are completed; do not claim planned systems as editor capabilities.

The current project has map-authored asteroid instances, per-map skyboxes, highway instances, highway-gate instances and deterministic highway route geometry. Player traversal on the `sol` highway is implemented, but general route planning, multi-map autopilot and generic interaction authorization are not. The editor may create, delete and edit maps and highways, including individual highway gates and highway configuration. Editing route data updates the route visualization; it does not itself implement or change traversal rules. Stargate authoring is a later extension and must use the independent Stargate data and transit system; Stargates are not Highway instances.

Stargates and Highways are distinct systems and must never be conflated:

- A **Stargate** is an inter-map connection. Add Stargate editing and link management only when the game's Stargate data and transition behavior are implemented.
- A **Highway** is an ordered, directed route inside one map, defined by its highway gates. It does not connect maps.

Factions, stations, navigation paths, navigation points and other content without implemented editor workflows are outside the currently implemented editor authoring scope. P38 adds map-local field placement authoring and a separate Field Asset Editor over the existing P35/P37 game data; fields are not editor-only instances. Other content is added only when its game-side data contract is defined and the editor can edit the real source of truth.

P33 implemented generic object definitions, map-instance schema/identity/transforms and functional runtime rendering. P34 adds generic object authoring and transform interaction for objects and Highway Gates on that stable format; it does not repeat P33's migration. P35 adds field templates and map placements; P38 exposes those authoritative formats for field authoring. A selected Highway is a composite route; rotating it applies a shared rotation to its ordered gates, using one explicitly documented route pivot, and does not add an independent Highway rotation field.

## Map data and Galaxy Editor

- Maps are stored under `assets/sols/<map_id>/map.json`. The stable map ID identifies the map; changing its display name does not change that ID.
- The Galaxy Editor presents a 2D fixed-cell grid while retaining 3D galaxy geometry. Every map has integer `(x, y, z)` grid coordinates using the same scale on all axes. At most one map may occupy an `(x, y)` cell, regardless of z; reject duplicate XY occupancy. Cell size and origin are presentation constants; panning and zooming never change authored coordinates. Show or otherwise expose z without projecting it away from the saved data.
- Preserve the field name `galaxy_position`; require integer `x`, `y` and `z`. They are grid coordinates, not map-local meters. Reject non-integer coordinates and duplicate occupied XY cells during validation and save.
- Provide map creation, editing and deletion. New maps receive a unique stable ID and an available grid cell. Map properties include ID, name, faction reference, `galaxy_position`, optional skybox reference, contents and validation status. Only properties backed by implemented game data are editable.
- Support click selection, opening a map in the 3D editor, moving a map between unoccupied XY cells, editing its z coordinate, zoom and pan. Preserve the previous Galaxy viewport, zoom and selection when returning from a map.
- Galaxy selection supports Ctrl-click toggling and Shift range selection from the last selection anchor. Dragging a selection box from empty canvas space selects every map within it; dragging selected maps moves the complete selection in X/Y while preserving each map's individual Z coordinate. Validate the final group positions together against XY-only occupancy.
- Shift-dragging a selected map duplicates the selected map group: each original moves with the pointer and each copy remains at its source map's original cell. A click or sub-threshold movement does not duplicate. Validate all resulting map positions together; the final catalog must still satisfy XY-only occupancy.
- Double-clicking a map opens it. `Open Map` is available only in Galaxy view and enabled only for one selected map. `Delete` in Galaxy view deletes the selected map or maps.
- Display unsaved changes and make save explicit. Conflicting occupied cells must be rejected visibly; never overwrite another map implicitly.

## Map Editor content

- Edit one map at a time in a Panda3D 3D viewport using the game's Z-up coordinates and existing model/render pipeline.
- The P33 schema migration replaced asteroid-specific map instances with generic `object` instances. P34 editor work supports creation, selection, editing, deletion, duplication and save/reload on that schema, sharing game-side validation. Replace the asteroid-specific creation action with `New Object`; the Inspector exposes an asset dropdown populated from all validated reusable `asset_type: "object"` definitions. Changing the dropdown edits the instance's `asset_id`; category and targetability remain read-only asset metadata, not per-instance overrides. Asset definitions themselves remain outside the editor's authoring UI. Mutable health/destruction/respawn state is not map-authoring data. P35 field placement and generation are supported by the game runtime, but field authoring is not yet exposed in the editor.
- Show the current map's supported objects in a selectable hierarchy. Selection through the hierarchy and viewport refers to the same stable map-local object identity. In the hierarchy, Ctrl-click toggles individual entries and Shift-click selects the range from the last selection anchor. The Inspector displays and edits only the last selected object; group actions still operate on the complete selection.
- Dragging a selection box from empty viewport space selects all enclosed supported objects. Dragging a selected object moves the whole selection by the same translation; each object's own Z is retained unless the drag explicitly moves along Z. A Delete key action removes all selected objects.
- Provide a top-down starting view, fixed orthographic-style views and a free camera. Camera motion is independent of object transformations.
- Expose supported object positions and rotations numerically and in the viewport. Save transforms in the coordinate space defined by the relevant game data. Offer scale only when the game definition supports it.
- For selected generic object and Highway Gate instances, show translation and Alt-selected axis-rotation gizmos in the viewport; edits update the shared edit state and are undoable. Gizmo handles take picking priority over the object model. Keep the gizmo's apparent size independent of camera position and zoom. For fixed orthographic views, provide a center translation handle that moves along the two visible axes; free camera retains the axis handles. A selected Highway is a composite transform whose rotation is applied to its gates around the arithmetic mean of the authored gate `position` origins.
- Shift-dragging a selected supported object, a selected gizmo handle, or empty map viewport space while a group is selected duplicates the selection at the original positions while moving the originals. Shift may be pressed before or during the drag; a click or pointer displacement below 5 pixels does not duplicate, while a drag at 5 pixels or more does. Copies receive fresh unique map-local IDs; duplicating a Highway also duplicates its gates with fresh IDs, while explicitly selected descendants of a selected Highway are not copied twice. A standalone copied Highway Gate is inserted immediately before its original in route order. The full copy-and-move result is one undoable action and is validated atomically.
- Pressing Alt toggles between Move and axis Rotation modes; do not hold it. Axis rotation is available for supported generic object and Highway Gate instances. A selected Highway rotates as a composite by applying the same delta rotation to its ordered gates around the arithmetic mean of their authored `position` origins. Rotation uses the existing Z-up heading/pitch/roll convention, with separate axis handles and no center/free-rotation handle. The arrow shafts and heads are three-dimensional so every axis arrow remains pickable in every fixed view. The center translation handle remains half its previous size while retaining a usable hit target.
- Rotation is saved in static map-instance data, not only in graphical nodes. P33 defines `position: {x,y,z}` and `rotation_degrees: {heading,pitch,roll}` for generic objects, initializes migrated asteroid rotation to zero, and preserves the already equivalent Highway Gate format. P34 uses that schema without another migration. Do not expose a rotation gizmo for any instance whose transform cannot be saved and reloaded.
- Clicking empty map space clears object selection and shows the open map's properties in the Inspector. Display the last selected object's name below the toolbar, followed by `+ [Anzahl der ausgewählten Objekte]` when selection is multiple.
- Inspector edits are applied when the edited control is committed with Enter, focus loss or a selection change. Validation errors remain visible and must not silently discard the user's input. Do not require an Apply button. Gate actions belong in the Inspector: move the selected gate up/down in its Highway order, and add a new gate immediately after the selected gate. Place its passage center midway between the selected and following gate; when appending, continue the previous gate-center spacing along the route. This avoids coincident adjacent gate centers. Object deletion is available there for an active object selection; map deletion is available only in Galaxy view.
- In a map view, `W`, `A`, `S` and `D` move the camera in the current view plane. In Free camera mode, `W`/`S` move along/opposite the camera's forward direction, `A`/`D` strafe horizontally, and Space/`C` move along/opposite the camera's local up direction. Holding Shift multiplies Free-camera movement speed by 5, including when Shift is pressed or released while a movement key remains held. Camera movement acts on the view/target only, never on selected object transforms; text-entry focus suppresses these shortcuts.
- Holding the middle mouse button pans the current view in Galaxy and map modes; moving the pointer upward moves the view down. In Free map-camera mode, right-drag orbits the camera, with vertical rotation following the pointer's movement direction. Pan gestures never edit authored positions.
- Selection boxes use a high-contrast white viewport overlay drawn in front of map content. They must remain visible while dragging and must not turn a box drag into an empty-space deselection.
- The status area identifies the active camera view, transform mode and Snap state/spacing. A Help menu lists the active shortcuts. Context menus expose only actions valid for the clicked map/object and current view.
- Provide selection focus and visibility controls when applicable. The View menu provides `Show Grid` and a Grid spacing selector; the map-view spacing defaults to 50 m. When shown, grid helper lines cover the visible viewport and are clipped at its bounds, with no finite grid edge or border rendered. At subpixel densities, the renderer may omit intermediate helper lines to bound geometry; every rendered line remains aligned to the selected spacing and Snap still uses the exact selected spacing. Editor-only visual aids are not persisted into map data.
- The viewport remains correctly positioned and framed when the editor resolution or viewport size changes; resizing must not shift the map view to the right.
- The P30 baseline edited asteroid instances and Highway data/instances. P34 adapts the editor to P33's generic objects and saved transforms; unsupported data/gameplay types must not be fabricated or represented as implemented.

## Menus and keyboard shortcuts

- **File:** New Map (`Ctrl+N`), Reload (`Ctrl+R`, with confirmation before discarding changes), Save (`Ctrl+S`).
- **Edit:** Undo (`Ctrl+Z`), Redo (`Ctrl+Y`), Delete (`Delete`). Delete follows the active view and selection: maps in Galaxy view, supported objects in map view.
- **Open Map:** visible only in Galaxy view and enabled only when exactly one map is selected. Double-clicking a map has the same effect.
- **View:** In map view, Top (`KP_5`/`5`), Front (`KP_Up`/`KP_8`/`8`), Side (`KP_Right`/`KP_6`/`6`), Free (`KP_Subtract`/`-`), Focus (`KP_Add`/`+`), Show selected, Snap, Show Grid and Grid spacing. Galaxy (`F1`) and Map (`F2`) are available in both views; F2 opens the last map opened during the current editor session, if one exists.
- **Objects:** visible only in map view; P34 replaces New Asteroid with New Object (`Ctrl+A`). The new instance's Inspector asset dropdown lists every validated generic object asset and edits its `asset_id`. New Highway (`Ctrl+H`) and New Gate (`Ctrl+G`) remain separate actions. Right-clicking the content hierarchy offers `Clone selected` for generic objects, Highways and Gates; clones retain their source transforms and the complete action is undoable.
- **Help:** show the current keyboard and mouse bindings; context menus in the Galaxy canvas, object hierarchy and map viewport offer the commands applicable to that item.
- Shortcuts must not trigger editor commands while a text-entry control owns focus. Gate Up/Down and context-sensitive deletion are Inspector actions rather than permanent toolbar buttons.
- Mouse gestures: middle-drag pans the active view; right-drag orbits only the Free map camera; Shift-drag over a selected map/object duplicates the selection and moves the originals. Tap Alt to toggle Move/Rotate mode.

## Session diagnostics

Each editor launch writes a timestamped JSON Lines log under `state/map-editor-logs/`. Use **Help → Show session log location** to locate the current file. The log records editor mode, camera and selection context, modifier/shortcut events, viewport picks and transforms, grid/Snap changes, saves/reloads and callback errors. Inspector text-entry contents are not logged.

## Highways

- A Highway belongs to exactly one map, is directed, and consists of an ordered list of Highway Gates. Its route is derived from its gate positions, rotations and the existing route configuration. A reverse route, if authored, is a separate Highway instance.
- Support creating, editing and deleting a Highway. Support creating and deleting individual Highway Gates and editing Highway properties and gate transforms/order.
- Expose the existing Highway properties: `max_speed`, `acceleration`, `gate_straight_length`, `curve_strength` and `additional_arcs`, subject to the game's loader validation and defaults.
- Recompute and display the route immediately after a gate position, rotation, order or route-setting change. The line is an editor visualization of the actual route geometry, not extra map geometry.
- Keep gate identity independent from route order. The current map format assigns each gate a unique, stable map-local ID; inserting, deleting or reordering another gate does not change IDs. The former schema-v3 loader derived IDs from list indices; those generated IDs are not part of the current contract.
- Highway Gate assets remain reusable definitions referenced by map instances. Editing a gate instance must not silently mutate the shared gate asset.

## Stargates

- Stargates are separate map-local instances with unique stable `instance_id` values. Each has one destination: either a Stargate instance in another map or a free-space point in another map. No other object types are valid destinations.
- Linking one Stargate instance to another automatically sets the reverse destination reference on the target instance. The editor validates that both references agree; no hidden runtime inference creates or changes links.
- Provide an auto-align command that points the gate's local `+Y` forward axis along the 3D vector from its map's galaxy position to the destination map's galaxy position. Use the project's Z-up convention and the established Highway-frame up rule: project global `+Z` onto the plane perpendicular to forward; when `abs(dot(forward, +Z)) > 0.95`, use global `+X` instead. Convert this complete frame to the project's stored heading/pitch/roll representation.
- Auto-alignment is an editor operation, not a saved/runtime mode. It initializes the gate rotation; manual rotation edits replace the generated value and the final rotation is saved in the map data.
- For a gate-to-gate link, orient the destination gate back toward the source system so its passage axis supports a straight transit through the destination aperture. For a free-space destination, use the inter-system galaxy vector for the transit course and arrival orientation.
- Stargate model/instance schemas, destination references and transit behavior must be implemented before Stargate editing is exposed. Do not model a Stargate as a Highway or reuse Highway route state.

## Skybox

- Skybox is a per-map optional resource and is independent of map objects and route data.
- Populate the per-map dropdown at editor startup and refresh it on Reload from image files discovered in the project skybox directory. Offer only formats the game's texture loader can load for its current equirectangular skybox renderer; preview the choice using that renderer and report missing or unloadable resources clearly. A skybox change must not mutate object positions, Highway configuration or map links.
- The current runtime supports equirectangular skybox textures. Cubemaps or other formats are out of scope until the game renderer and asset schema support them.

## Fields

- **Tools → Field Asset Editor** opens a separate small Tkinter window for creating, editing and deleting `assets/fields/<field_id>/field.json`. It supports ID/name validation, registered function controls, weighted object-asset choices and scale bounds, nebula density/color (including a color picker), atomic save/cancel and actionable validation errors. Object references must resolve to generic object assets. A field asset referenced by any map cannot be deleted or renamed; the editor reports the referencing map IDs.
- Field functions come from the shared registry and their validation/serialization contracts. Only the registered `objects` and `nebula` functions are accepted. Unknown function keys are rejected; adding a future function requires registering its schema and behavior instead of accepting opaque data.
- In map view, the Field Inspector supports creating a placement from the validated field catalog, selecting, editing, duplicating and deleting it. The existing schema-v3 `MapFieldInstance` remains authoritative. Placement transforms, positive semi-axis sizes, unsigned 64-bit seed, object count/spacing and applicable area settings are validated by the shared schema and generator. Changes use the existing undo/redo and dirty-state model, preserve field ordering, and share map-local identity validation with objects, Highways and gates.
- The Inspector shows only settings relevant to the selected asset. Without `objects`, object settings are hidden; without `nebula`, nebula fade settings are hidden. An objects-only asset uses effective `object_area = 1.0`, hidden from editing. Adding Nebula resets the editable object area to `0.75`. Generated preview status reports actual/requested counts and whether the target was reached or deterministic saturation stopped generation. A field without a cached preview shows **Renew** until it is generated.
- The viewport draws the authored ellipsoid, the object-area boundary when both functions are present and the nebula fade boundary when present. Generated objects can be shown/hidden and optional collision-radius outlines can be toggled without changing generation inputs or outputs. Clicking the field boundary or any field preview content selects the owning field; generated objects and nebula are not separate authored/selectable objects and are never saved as map objects.
- The editor generates every existing field once when the map is first opened and retains its generated objects for the editor session. Moving/rotating a field moves its cached content with it; editing other map objects, field settings or field assets does not regenerate fields. A newly placed field remains ungenerated until its **Renew** button is clicked. **Renew** regenerates only that field with current settings and Highway clearances, then replaces its cached preview. Reloading the map clears the session cache and regenerates fields on the next open. Preview visibility and collision-outline toggles reuse cached outputs and never change generator inputs.
- Cached world-space output is remapped from its generation frame into field-local coordinates on every content rebuild. Placement lifetimes are editor-only history state: deleting and recreating the same textual ID creates an ungenerated placement; undo/redo restores that lifetime's own preview without regeneration.
- Picking aggregates all visible map/field traversal results before ordering. Field boundary picks use the rotated ellipsoid, not its bounding sphere as the final decision; visible preview content still selects its owning field. Existing gizmo priority and ordinary-object-versus-field ordering remain unchanged.
- The Field Asset Editor protects raw unsaved input on asset switching, New, refresh, Delete and every close path (Cancel, Escape, title-bar close, parent close). Save/Discard/Cancel is explicit; invalid or failed saves retain the form and block navigation.
- The preview calls the shared field generator with the same assets and Highway clearances as map loading. Identical complete inputs therefore produce the same objects irrespective of viewport visibility or timing.

## Editing, saving and validation

- Use one change/history model for Galaxy and map editing. Undo and redo cover supported changes, including map and Highway creation/deletion, map properties, gate creation/deletion/order and object transforms. A multi-object or multi-map move/delete is one undoable action.
- A Shift-drag duplicate-and-move operation is one undoable action. Duplicate IDs are unique in their owning scope, and Highway Gate route order is preserved except for the specified insertion immediately before each copied original.
- Keep unsaved state visible. Saving validates the affected data before writing. A failed save must not leave a partially written map or a partially applied Galaxy change.
- Validate unique IDs, unique occupied grid cells, supported schema fields, typed asset references, finite transforms, resource availability, valid Highway references and gate order/count, and any applicable route-geometry constraints. Report errors and warnings separately and identify the affected map or object.
- When deleting data that has inbound references, prevent deletion and identify the references unless a future domain rule explicitly defines a confirmed cascade. Never silently break references.
- Saved map content must survive application restart and reload. Editor session history need not persist across restarts unless a later requirement adds it.

## Map schema transition

The current project uses schema v3 after P35 added map-local field placements; schema-v2 maps and older asteroid-list map schemas are rejected. Do not introduce parallel legacy and editor formats or silently reinterpret old fields.

The editor schema keeps `galaxy_position` as the field name with integer XYZ grid coordinates and XY-only occupancy. It represents editable map instances with stable IDs, including individual Highway Gates; Stargate instances also require unique stable IDs when their editor extension is implemented. Each subsequent schema version must be introduced deliberately when its data contract changes.

P33 implemented the schema transition: position-only asteroid instances became generic object instances with saved position and Z-up heading/pitch/roll rotation, initially zero for migrated content. Existing Highway Gate transforms already use this form and remain unchanged. P34 consumes the migrated contract for authoring without another version step or parallel legacy representation. No supported instance may silently lose rotation on save/reload; unsupported instance types are outside this transition.

## Current status and acceptance

The P30/P32 Map Editor baseline and its visible desktop acceptance have been accepted by the user. P33 introduced the generic-object map contract; P34 adapts the editor to generic objects and adds asset selection, transforms, duplication and viewport interactions; the user has accepted the package after successful visible desktop inspection. P35 advances the map to schema v3 with field placements; P38 implements field asset and map-placement authoring. P38 visible desktop acceptance is tracked separately from headless checks.

The editor is ready for its initial release when:

- `python map-editor/editor.py` opens without starting gameplay and can discover, create, edit, save and delete maps.
- Galaxy positions are integer XYZ grid cells at the same scale; duplicate XY occupancy is rejected regardless of z, and map movement persists.
- Skyboxes are selectable per map and preview through the game's current rendering path.
- P34 generic object authoring, transform editing and save/reload use P33's schema; the user has accepted the complete workflow after visible desktop inspection.
- P38 field assets and map placements use the shared registry, schema-v3 documents, P37 generator, safe persistence, reference validation, undo/redo and deterministic preview status; visual desktop acceptance is separate.
- Explorer and viewport multi-selection follow the documented Ctrl/Shift and selection-box rules; group moves/deletes, last-selected Inspector behavior and contextual Inspector actions work consistently.
- Inspector values apply on control commit without an Apply button; invalid input is retained and clearly reported.
- Toolbar menus and shortcuts match the documented view-dependent commands; F2 opens the last map opened in the current session.
- Map-view Grid spacing defaults to 50 m. When shown, helper lines cover the viewport and clip at its bounds without rendering a finite grid edge or border. At subpixel densities, intermediate lines may be omitted for bounded rendering, while every displayed line remains aligned to the selected spacing and Snap retains that exact spacing. Grid display and Snap share one spacing value; the gizmo remains usable and visually stable across camera modes and zoom; empty-space clicks clear object selection.
- Object movement follows the pointer at the correct scale in every camera view; middle-drag pans Galaxy and map views without editing content; white selection boxes remain visible above the scene.
- Shift-drag duplicates the selected map/object group while moving the originals; IDs are fresh and unique, copied gates are ordered immediately before their originals, and the full operation is atomic and undoable. Ctrl+A/H/G invoke the matching object-creation commands without affecting text editing. In Free camera mode, holding Shift increases movement speed fivefold.
- P34 Alt-axis rotation is available for generic objects and Highway Gates, with saved Z-up heading/pitch/roll transforms; axis arrows remain visible/pickable in fixed views and have no free-rotation center. Context menus, Help and status indicators match the active view and selection.
- Changing resolution or resizing the viewport does not shift the map view; this and the other rendering interactions received visible desktop acceptance with P34.
- Highway routes match the game's deterministic geometry and update after edits.
- Undo/redo, validation, visible unsaved state, safe saving and reload persistence cover the supported edit operations.
- Unsupported game systems are not presented as implemented editor features.
- Automated checks cover schema loading/migration, validation, save/reload, IDs, grid collisions, Highway edits and route updates; visible UI/rendering acceptance is checked separately.
