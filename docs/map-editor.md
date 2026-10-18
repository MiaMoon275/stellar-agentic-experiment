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

Fields, factions, stations, navigation paths, navigation points and other content without implemented game definitions or behavior are outside the active editor scope. Add each only when its game-side data and behavior are sufficiently implemented for the editor to edit the real source of truth.

## Map data and Galaxy Editor

- Maps are stored under `assets/sols/<map_id>/map.json`. The stable map ID identifies the map; changing its display name does not change that ID.
- The Galaxy Editor presents a 2D fixed-cell grid while retaining 3D galaxy geometry. Every map has integer `(x, y, z)` grid coordinates using the same scale on all axes. At most one map may occupy an `(x, y)` cell, regardless of z; reject duplicate XY occupancy. Cell size and origin are presentation constants; panning and zooming never change authored coordinates. Show or otherwise expose z without projecting it away from the saved data.
- Preserve the field name `galaxy_position`; require integer `x`, `y` and `z`. They are grid coordinates, not map-local meters. Reject non-integer coordinates and duplicate occupied XY cells during validation and save.
- Provide map creation, editing and deletion. New maps receive a unique stable ID and an available grid cell. Map properties include ID, name, faction reference, `galaxy_position`, optional skybox reference, contents and validation status. Only properties backed by implemented game data are editable.
- Support click selection, opening a map in the 3D editor, moving a map between unoccupied XY cells, editing its z coordinate, zoom and pan. Preserve the previous Galaxy viewport, zoom and selection when returning from a map.
- Display unsaved changes and make save explicit. Conflicting occupied cells must be rejected visibly; never overwrite another map implicitly.

## Map Editor content

- Edit one map at a time in a Panda3D 3D viewport using the game's Z-up coordinates and existing model/render pipeline.
- Show the current map's supported objects in a selectable hierarchy. Selection through the hierarchy and viewport refers to the same stable map-local object identity.
- Provide a top-down starting view, fixed orthographic-style views and a free camera. Camera motion is independent of object transformations.
- Expose supported object positions and rotations numerically and in the viewport. Save transforms in the coordinate space defined by the relevant game data. Offer scale only when the game definition supports it.
- For selected asteroid and Highway Gate instances, show a free XYZ translation gizmo in the viewport; axis drags update the shared edit state and are undoable. Keep numeric transform fields available as an alternative.
- In a map view, `W`, `A`, `S` and `D` pan the camera in the current view plane. Camera movement acts on the view/target only, never on selected object transforms; text-entry focus suppresses these shortcuts.
- Provide viewport grid, snapping, selection focus and visibility controls when applicable. Editor-only visual aids are not persisted into map data.
- The initial editable object scope includes asteroid instances and Highway data/instances. Unsupported object classes must not be fabricated or represented as editable gameplay data.

## Highways

- A Highway belongs to exactly one map, is directed, and consists of an ordered list of Highway Gates. Its route is derived from its gate positions, rotations and the existing route configuration. A reverse route, if authored, is a separate Highway instance.
- Support creating, editing and deleting a Highway. Support creating and deleting individual Highway Gates and editing Highway properties and gate transforms/order.
- Expose the existing Highway properties: `max_speed`, `acceleration`, `gate_straight_length`, `curve_strength` and `additional_arcs`, subject to the game's loader validation and defaults.
- Recompute and display the route immediately after a gate position, rotation, order or route-setting change. The line is an editor visualization of the actual route geometry, not extra map geometry.
- Keep gate identity independent from route order. The schema-v1 map format assigns each gate a unique, stable map-local ID; inserting, deleting or reordering another gate does not change IDs. The former schema-v3 loader derived IDs from list indices; those generated IDs are not part of the current contract.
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
- Select from existing project skybox assets, preview the choice using the game's renderer, and report missing or unloadable resources clearly. A skybox change must not mutate object positions, Highway configuration or map links.
- The current runtime supports equirectangular skybox textures. Cubemaps or other formats are out of scope until the game renderer and asset schema support them.

## Editing, saving and validation

- Use one change/history model for Galaxy and map editing. Undo and redo cover supported changes, including map and Highway creation/deletion, map properties, gate creation/deletion/order and object transforms.
- Keep unsaved state visible. Saving validates the affected data before writing. A failed save must not leave a partially written map or a partially applied Galaxy change.
- Validate unique IDs, unique occupied grid cells, supported schema fields, typed asset references, finite transforms, resource availability, valid Highway references and gate order/count, and any applicable route-geometry constraints. Report errors and warnings separately and identify the affected map or object.
- When deleting data that has inbound references, prevent deletion and identify the references unless a future domain rule explicitly defines a confirmed cascade. Never silently break references.
- Saved map content must survive application restart and reload. Editor session history need not persist across restarts unless a later requirement adds it.

## Map schema transition

The current project has migrated to the editor's incompatible `schema_version: 1` baseline; the former map schemas v1-v3 are no longer accepted. Do not introduce parallel legacy and editor formats or silently reinterpret old fields.

The editor schema keeps `galaxy_position` as the field name with integer XYZ grid coordinates and XY-only occupancy. It represents editable map instances with stable IDs, including individual Highway Gates; Stargate instances also require unique stable IDs when their editor extension is implemented. Each subsequent schema version must be introduced deliberately when its data contract changes.

## Current status and acceptance

An initial Map Editor implementation now exists under `map-editor/`. It loads and edits the migrated `sol` map, supports Galaxy and 3D map views, asteroid and Highway/Gate edits, asset metadata, undo/redo, safe save/reload, and runs without starting gameplay. The `sol` map is schema v1 with integer XYZ grid coordinates, ten asteroid instances, one four-gate Highway with explicit stable gate IDs, and an equirectangular skybox. Full visible desktop acceptance across editing, resizing, camera and rendering workflows remains outstanding.

The editor is ready for its initial release when:

- `python map-editor/editor.py` opens without starting gameplay and can discover, create, edit, save and delete maps.
- Galaxy positions are integer XYZ grid cells at the same scale; duplicate XY occupancy is rejected regardless of z, and map movement persists.
- Skyboxes are selectable per map and preview through the game's current rendering path.
- The 3D editor can inspect and edit supported asteroid instances and create, edit and delete Highways and their Gates.
- Highway routes match the game's deterministic geometry and update after edits.
- Undo/redo, validation, visible unsaved state, safe saving and reload persistence cover the supported edit operations.
- Unsupported game systems are not presented as implemented editor features.
- Automated checks cover schema loading/migration, validation, save/reload, IDs, grid collisions, Highway edits and route updates; visible UI/rendering acceptance is checked separately.
