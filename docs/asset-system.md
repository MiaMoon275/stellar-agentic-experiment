# Asset Systems

## Scope and status
This document defines requirements for static world/faction assets plus weapon and engine effect assets. The loader supports versioned ship/module, map, generic object, field, weapon-effect and engine-effect definitions, and separate Highway-gate assets/map instances. The current map contract is schema v3; it builds on P33's generic `objects` migration and adds map-local field placements. P34's generic-object authoring and P38's field asset/map-placement authoring use the game's authoritative formats; visible desktop acceptance for P38 is pending. Highway traversal, pathfinding, faction/stargate/station behavior, NPC, trade and mission systems remain future work. Add asset types deliberately, without changing the meaning of existing schemas. Combat values and target-state damage semantics are specified in [Combat and Balancing](combat-and-balancing.md); navigation and NPC asset needs are described in [Navigation and Autopilot](navigation-and-autopilot.md) and [NPC and World Simulation](npc-and-world-simulation.md).

Static content is stored in individual JSON asset files and referenced by stable, unique IDs. Names and descriptions may change; IDs should remain stable so references do not break. Keep shared definitions immutable at runtime. Mutable reputation, discovery, damage and other play-session state belongs to runtime state, not shared asset files.

## General conventions
- Use valid JSON: double-quoted strings, lowercase `true`, `false` and `null`; JSON files contain no comments.
- Follow the existing asset-definition convention of `id`, `name`, `asset_type` and integer `schema_version`. Each asset type must document required and optional fields, value types, ranges and reference rules.
- Use `asset_type` consistently with existing ship/module definitions; do not introduce a second discriminator such as `type`.
- Reference other assets by ID, never by display name. References must resolve to an asset of the expected type.
- Use `faction_id: null` for a globally neutral or unowned object. Omit it only when the asset type explicitly permits no faction assignment.
- Use meters for 3D world positions and sizes, with the project's Z-up coordinate system and ship forward along +Y. Use degrees for Euler rotation fields. Galaxy-map coordinates are a separate 2D map space and must not be treated as meter positions.
- Define numeric ranges and units in the schema documentation. Do not infer density, reputation or other scales from example values.
- Keep rules that affect multiple assets in centralized rule/configuration assets, rather than duplicating action outcomes in each object definition.

## Factions and player reputation
Each faction is its own asset. A faction may define a display name, title, description and relationships to other factions. Store relationships from the perspective of the faction that owns the relationship entry; relationships are directional, so A-to-B does not imply B-to-A.

The player has a separate, mutable reputation value for each faction. Actions may affect several factions at once. Define action outcomes and reputation changes in centralized rules, using faction relationships as appropriate, rather than embedding player-specific outcomes in faction or ship assets.

Player alignment is a separate optional state identifying the faction the player actively associates with. It is not derived from reputation. Reputation thresholds and their benefits are configurable rules. Possible benefits include displaying a faction title, NPC protection in hostile territory, discounts and access to faction-exclusive goods. The scale, thresholds, relationship vocabulary and exact effects remain to be specified before implementation.

## Maps and star systems
A map is a scene, usually a star system, and owns static references to its contents. `galaxy_position` stores integer XYZ grid coordinates, independent of positions measured in the map's 3D world. Galaxy-cell occupancy is keyed only by `(x, y)`; two maps cannot share that pair even when their z coordinates differ. The Galaxy view may be rendered in 2D while retaining z for spatial geometry and gate orientation. The runtime loader and editor require integer XYZ coordinates; legacy XY positions are not accepted.

Schema v3 requires `id`, `name`, `asset_type: "map"`, `schema_version: 3`, `faction_id`, `visible_by_default`, integer XYZ `galaxy_position`, `fields`, `stargates`, `stations`, `objects` and `highways`. `fields` is an ordered list of map-local field instances; each stores a unique `instance_id`, reusable field `asset_id`, position, rotation, size and seed. Stargates and stations remain empty until their game-side definitions are implemented. `objects` and `highways` are ordered lists of map-local instances. The legacy `asteroids` key is rejected; there is no parallel on-disk format. The map's `faction_id` identifies its controlling faction or is `null` when unowned. Optional `skybox` is a project-relative resource path; when present it must resolve to a file and is rendered as an equirectangular environment texture.

The first start map has stable ID `sol` and definition path `assets/sols/sol/map.json`. Every object entry requires a unique map-local `instance_id`, a typed reusable `asset_id`, finite `{x, y, z}` `position` values in meters, and `rotation_degrees: {heading, pitch, roll}` in degrees. A field map instance stores the same transform convention, positive ellipsoid semi-axes in `size`, and a per-instance unsigned 64-bit `seed`; it references a reusable `asset_id`. Field instance IDs also participate in map-wide instance uniqueness. The current `sol` map is unowned, uses galaxy coordinate `(0, 0, 0)` and has the `asteroid_belt_01` field placement. The player starts in this map. Startup flight has no map boundary or test-world collision constraints.

## Reusable world-object assets (P33 implemented)
Reusable, map-placeable definitions with `asset_type: "object"` are stored at `assets/objects/<asset_id>/object.json`. An object definition uses the shared `id`, `name`, `asset_type` and integer `schema_version` fields, plus a nonempty free-string `category`, `model`, `textures`, `materials`, optional `targetable` and `configs`. `category` is descriptive metadata (for example, `asteroid` or `decoration`), not a behavior switch. `textures.diffuse` and the project's `materials.mtl` reference follow the existing asset resource convention; all paths are project-relative and validated. `targetable` defaults to `true` and controls selection/lock eligibility only; it does not itself enable or prevent projectile hits or damage. The current catalog contains one object asset, `asteroid_mk1`, whose category is `asteroid`; it is a generic object asset, not an asteroid-only instance type.

`configs.collision_radius` is a required positive finite radius in meters. `configs.scale` is a positive finite dimensionless multiplier and defaults to `1.0`; it scales both the rendered model and effective collision radius. The base scale is authored on the reusable asset. A field's `objects.assets` scale range supplies a deterministic per-generated-instance multiplier without mutating that shared definition. An authored object's static map instance has stable map-local `instance_id`, shared `asset_id`, finite `position: {x,y,z}` in meters and `rotation_degrees: {heading,pitch,roll}` in degrees, using Z-up and +Y forward.

P33 migrated the former schema-v1 position-only asteroid placements to schema-v2 generic objects with zero rotation, preserving all ten IDs, positions and asset IDs. P35 advances the map document to schema v3 to store map-local field transforms, sizes and seeds separately from reusable field assets. Existing Highway Gate transforms, route order, IDs and configuration remain unchanged; Highway Gates remain their own Highway data, not generic `object` instances, and Highways do not acquire their own rotation field. Unsupported instance types are not added by the migration. P34 consumes the generic-object schema for editor interaction; P38 implements authoring over the existing field schemas without adding another migration.

`configs.damage` is optional. If absent, the object has no damage state. When present, `maximum_shield` and `maximum_hull` use finite nonnegative health values; `maximum_shield` defaults to `0` and `maximum_hull` is optional. A positive `maximum_hull` makes the object destroyable: damage reduces hull to zero, removes the active instance and schedules its respawn. If `maximum_hull` is omitted, the object is not destroyable. A shield-only object loses shield to zero and remains present; further damage cannot destroy it. Current health is mutable per-instance state initialized from the immutable maxima.

`configs.respawn` optionally sets `min_seconds` and `max_seconds`, finite durations with `0 <= min_seconds <= max_seconds`; omission defaults to 3600 and 7200 seconds. These values apply only to objects with a hull. Once destruction occurs, the authoritative world-state owner chooses one delay in the configured range and stores one absolute UTC `respawn_at` for that map-local instance. It does not store or decrement a per-frame timer and must not reroll on load. Respawn is due when `now >= respawn_at`; the existing instance ID and placement return with health initialized to asset maxima. Respawn state is keyed by map and instance ID and is shared world state, not a per-player copy. The asset definition and static map file never contain current health or `respawn_at`.

`game/world_object_state.py` defines a narrow graphics-free persistence contract: validated state serialization and per-instance read/write operations keyed by `(map_id, instance_id)`, with a testable in-memory implementation. It preserves current health, active/destroyed status and the already resolved UTC timestamp. The in-memory implementation is process-local; serialization and in-memory restoration do not prove restart survival. No durable backend or server integration is implemented. Static map-file saving is a separate authoring concern, not world-state persistence.

P33 also delivers runtime object rendering, projectile/object hit and target integration, and lifecycle behavior; P34 subsequently adds all generic object Map Editor workflows. An object's `collision_radius` does not define physical player-ship/world-object collision behavior; no such collision system is specified by P33, and it remains deferred. The current editor has not been adapted for safe generic-object editing and must not be used to author this format before P34. The future field system may reference these object asset IDs; P33 does not implement fields, procedural spawning or NPC behavior.

Example object definition:

```json
{
  "id": "asteroid_mk1",
  "name": "Asteroid-Mk1",
  "asset_type": "object",
  "schema_version": 1,
  "category": "asteroid",
  "model": "content/models/asteroids/Asteroid-Mk1/Asteroid-Mk1.obj",
  "textures": {
    "diffuse": "content/models/asteroids/Asteroid-Mk1/Asteroid-Mk1.png"
  },
  "materials": {
    "mtl": "content/models/asteroids/Asteroid-Mk1/Asteroid-Mk1.mtl"
  },
  "targetable": true,
  "configs": {
    "collision_radius": 5.0,
    "scale": 1.0,
    "damage": {
      "maximum_shield": 0.0,
      "maximum_hull": 100.0
    },
    "respawn": {
      "min_seconds": 3600,
      "max_seconds": 7200
    }
  }
}
```

## Migrated asteroid content
The former `assets/asteroids/<asset_id>/asteroid.json` definition and map `asteroids` list no longer exist. Asteroid content is now one generic object asset at `assets/objects/asteroid_mk1/object.json` plus ten static map placements whose category comes from that shared definition.

## Existing damageable asset persistence
Existing damageable asset definitions such as Highway Gates may include the optional top-level boolean `persistent`. If it is missing or `false`, the object is destroyed and removed when current hull reaches zero. If `persistent` is `true`, the object remains present at zero hull and regenerates hull; this setting requires a finite, strictly positive `configs.recovery.hull_regeneration_rate` in hit points per second. Regeneration advances by simulation `dt`, is capped at the asset's maximum hull, and current hull remains per-instance runtime state. This existing rule remains unchanged for those asset types. Generic `object` assets use the scheduled `configs.respawn` lifecycle above instead and do not use `persistent`.

```json
{
  "id": "map_cool_starsystem",
  "name": "Cool Starsystem",
  "asset_type": "map",
  "schema_version": 3,
  "faction_id": "faction_cool",
  "visible_by_default": true,
  "galaxy_position": {
    "x": 0,
    "y": 0,
    "z": 0
  },
  "fields": [],
  "stargates": [],
  "stations": [],
  "highways": [],
  "skybox": "content/textures/skyboxes/purple-glow.png"
}
```

## Fields
Local field loading, deterministic object generation and bounded raymarched nebula presentation are implemented by P35. Reusable field templates are ID-addressed schema-v2 assets at `assets/fields/<field_id>/field.json`; schema-v3 maps place them with map-local `instance_id`, `asset_id`, `position`, `rotation_degrees`, ellipsoid `size` (semi-axes in meters) and unsigned 64-bit `seed`. A map may place the same template more than once with distinct instance IDs and seeds. Templates hold `name` and composable `functions`; no required field `type` is used. Per-placement generation settings live on the map field instance, not the reusable asset: optional `object_max_count` defaults to `500`, while `object_spacing` is required when the template has an `objects` function. Optional `object_area` (default `0.75`) limits generated objects to an inner ellipsoid fraction of each semi-axis and accepts values from `0.1` through `1.0`, inclusive. At `1.0`, the entire field ellipsoid is available, while every generated object's complete collision body remains inside it. For an Objects-only field, the effective area is `1.0`; adding Nebula resets the editable setting to `0.75`. Optional `nebula_intensity_area` (default `0.7`) marks the normalized radius where nebula density starts a smooth falloff; it reaches exactly zero at normalized radius `1`. Both area fractions use the ellipsoid's normalized center-to-boundary distance, independent of its meter dimensions; `nebula_intensity_area` must be less than `1`. Map parsing and generation quantize these fractions to six decimal places; `object_area: 1.0` remains exactly `1.0`.

The initial `objects` function has weighted `assets` entries. Each entry names an existing generic object asset, an integer `weight` and `minimum_scale`/`maximum_scale`. A map placement's `object_spacing` is a finite, nonnegative minimum surface-to-surface clearance in meters: every pair of generated objects is separated by at least the sum of their effective collision radii plus this clearance. Candidate placement is rejected if it violates the gap, full-body `object_area` containment or Highway clearance. `object_max_count` (default `500`) is the requested count and hard upper bound; it is not estimated from field volume. Up to 64 initial slots use seeded global ellipsoid samples to spread low requested counts broadly. Later slots use seeded candidates around existing placements to fill locally; each slot chooses its asset and scale once before attempts, so rejected positions do not bias the weighted asset/scale distribution. Each slot receives at most 16 candidates, so total work is bounded by `object_max_count * 16`; generation stops after 256 consecutive slots cannot be placed or the requested count is reached. This deterministic work bound permits skipped unplaceable slots while other asset sizes or regions remain viable; dense sphere packing is not guaranteed. Positions are conservatively inset by each generated object's scaled collision radius, so its full collision body remains inside the configured region. Generator version 5 derives SplitMix64 streams with FNV-1a from the field instance, slot, attempt and property; positions, rotations and scales are quantized, and field rotation uses a precomputed fixed-point matrix derived with fixed-precision Decimal trigonometry. Version 2 corrected swapped sine/cosine assignments in version 1; version 3 applied the object-area constraint; version 4 moved settings to map placements and enforced minimum collision-surface spacing; version 5 introduced target-driven global/local packing and bounded saturation. Each generator-version change can alter generated positions and signatures; existing state-bearing slots still require explicit migration rather than silent reassignment. The per-instance seed and referenced asset definitions control placements, generated count, weighted asset/scale choices, rotations and stopping result. Golden-vector and Panda3D orientation comparison tests pin the output; cross-platform builds have not been separately executed in this environment.

For the asteroid belt asset, `collision_radius` is kept close to the source mesh's bounding radius so its scaled collision clearance also approximates the visible gap; using a substantially larger conservative radius makes objects appear farther apart than `object_spacing` suggests.

Generated objects are ordinary map-local object instances with stable IDs `field_<field_instance_id>_slot_<index>` and explicit field-instance ownership. They resolve through the existing object asset loader, target registry, collision radius, damage, destruction and respawn lifecycle; runtime state remains in the P33 in-memory store and does not survive process restart. The in-memory store remembers generated slot signatures and fails closed if a state-bearing slot changes or disappears; no durable migration/storage layer is implied.

Highway clearance uses quantized existing route samples and the usable passage radius, effective generated-object collision radius and optional nonnegative `field_clearance_margin` in meters (default `0`). Only generated objects are suppressed. The optional margin is an additive schema-v3 highway property; zero is omitted when serializing.

The `nebula` function retains a separate normalized `density` and RGB `color`. Runtime draws an ellipsoid proxy and raymarches its seeded-noise density field with 16 samples per visible proxy fragment. The `nebula_intensity_area` fraction is evaluated in ellipsoid-normalized coordinates, so uneven X/Y/Z semi-axes preserve the same proportional cloud shape; density stays at its configured baseline through this radius, then smoothly fades to exactly zero at the volume boundary. This lets the cloud extend beyond the object placement area without a hard edge. An opaque surface in front of the ellipsoid occludes its proxy through normal depth testing; integration itself runs to the field boundary rather than sampling a scene-depth texture. When the camera is inside, the inner proxy faces are rendered and the cloud is composited over the visible scene. A small per-field noise offset is derived from the map instance seed. This is a local volume, not hardware ray tracing or Panda3D's scene-global `Fog`. `userconfig.json` exposes `nebula_enabled` (default `true`). P35's 1920x1068/60 FPS outcome was accepted by the user on 2026-10-23 after a reported 450–550 FPS while looking at the nebula and rotating. The run's hardware, resolution, duration and field population were not recorded, so the project-wide minimum-PC benchmark remains unverified.

The later player-facing visual 2D map must show a field-level representation, not individual generated-object markers; its detailed style remains deferred. The project-wide minimum PC target is AMD Ryzen 5 5600, 16 GB RAM and NVIDIA GeForce RTX 2060 with 6 GB VRAM, but this is not a measured performance result. Future multiplayer clients receive complete field definitions and generated-object ownership associations while authority remains server-side. Those network responsibilities are future requirements, not current prototype features. See [Map fields and generated content](planned-features.md#map-fields-and-generated-content) for the remaining follow-up scope.

P38's standalone Map Editor reuses these schema-v2/schema-v3 formats and the shared generator for field asset and placement authoring. Its shared function registry exposes only the registered `objects` and `nebula` schemas; unregistered function keys fail validation. The Field Asset Editor validates typed object references, saves each asset atomically, and blocks deletion or ID changes while maps reference the asset. Generated preview objects are presentation-only, report actual/requested counts and target/saturation status, and are not serialized as authored map objects. Preview output is generated once per map open and cached for the editor session; **Renew** regenerates only the selected field. See [Fields](map-editor.md#fields) for editor workflows; visible desktop acceptance remains pending.

## Faction assignment
Maps, NPCs and stations have a `faction_id` identifying their owning or controlling faction, or `null` for neutral/unowned objects. Apply the same meaning and reference validation across these asset types. This assignment is used by reputation, diplomacy, protection and access rules; it does not itself define those rules.

## Stargates
A Stargate is a map-local, placed instance with its own stable `instance_id`, position and stored rotation. It links to exactly one destination: either another Stargate instance in a different map or a free-space point in a destination map. No other destination object types are supported. When a Stargate is linked to another Stargate, the editor sets the two destination references to each other, forming a reciprocal pair; the two placed instances remain separately identified and stored.

```json
{
  "instance_id": "gate_cool_outer",
  "asset_id": "stargate_mk1",
  "position": {"x": 100, "y": 0, "z": 250},
  "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0},
  "destination": {
    "map_id": "map_outer_system",
    "stargate_id": "gate_outer_cool"
  }
}
```

For a free-space destination, `destination` instead contains `map_id` and a finite map-local `{x, y, z}` `position`. Validate destination maps and, for gate destinations, the referenced instance and reciprocal reference. Stargate rotations use Z-up and local `+Y` forward. The Map Editor's auto-align command points local `+Y` along the 3D vector between the source and destination maps' galaxy positions. It determines roll from global `+Z` projected onto the plane perpendicular to forward; when `abs(dot(forward, +Z)) > 0.95`, it uses global `+X` as the reference. This produces heading, pitch and roll using the existing `heading`/`pitch`/`roll` convention. Auto-alignment supplies only the initial editor rotation: manual edits replace it and the final rotation is saved. There is no runtime auto-align flag. A reusable Stargate definition supplies a finite positive jump speed used while the ship waits for a preloaded destination map.

Stargate transit is a distinct inter-map system, not Highway traversal. Entry conditions reuse the approved player Highway input rule: approach aligned to the stored gate rotation, then release mouse-look to enter. The ship is drawn into and moved straight through the gate; the transition can be cancelled before 500 m of passage, after which it commits and blocks ship control while HUD/UI remain active. The destination map preloads in the background. If it is not ready at commit, the ship continues straight in the source system at the gate's configured jump speed until ready. The destination entry point is far enough from the target point/gate that local objects are not initially visible; the ship continues on a straight course toward the target. A paired-gate arrival is aligned to pass directly through the target gate. Free-space arrival orientation follows the source-to-destination galaxy vector. Preserve velocity through the transition subject to the gate-frame transform, and reduce speed toward the ship's maximum flight speed near arrival. Fade the target skybox over the old one for two seconds, then release the old skybox. If loading fails, save the ship beside the source gate, report the error and pause the game. Save/load recovery during committed transit, NPC transit visuals and inactive-map simulation are later goals and depend on their respective persistence, NPC and multiplayer systems.

## Stations
A station is a spatial object in a map and references the station model or station asset it uses. Required data includes `id`, `name`, `faction_id`, `position`, `station_asset_id` and `dockable`.

`dockable: true` means the station supports docking in principle; it does not grant access to every ship. At a faction station, the player's reputation must be at least neutral. Additional restrictions belong in configurable docking rules. The reputation scale and neutral threshold must be defined centrally.

## Highways and highway gates
A highway is a one-way, map-local route defined by its ordered physical highway gates. A highway gate is a visible portal structure framing a round, unobstructed passage opening; it is not merely an invisible route marker. Model the opening as circular in the plane perpendicular to local `forward` (`+Y`). Keep the complete usable passage clear: the ring/frame, supports, trim and decorative geometry must remain outside its required radius, with no bars, panels or other geometry crossing the opening. The structure may use any visual style as long as the circular opening and its clearance are unambiguous.

The route passes through the center of every gate opening. A gate asset supplies the reusable model, resolved positive `capture_radius` and usable `passage_radius` in meters, and its local `forward` axis; the gate's map-instance rotation transforms that axis into the route tangent. The same `capture_radius` governs entry along the entire route, while the same `passage_radius` provides the clear cross-section along the entire route for every highway using that gate asset. These are separate values: `capture_radius` is the entry range, and `passage_radius` is physical clearance, not the curve's bend radius. Both radii may be overridden in the gate asset's `configs`; when an override is absent, that radius defaults to the model metadata's top-level `passage_radius`.

The usable passage must allow three maximum-size Medium ships to fly side by side with the required clearance. Use the Medium class maximum envelope from the [Scale Guide](scales.md) as the game's collision envelope, not the visible model extents. Let `D_M` be its transverse width and set the clear gap between adjacent ship envelopes and between each outer ship and the opening boundary to `S = D_M / 4`. Thus `passage_radius >= 1.5 * D_M + 2 * S = 2 * D_M`, and the clear opening diameter is at least `4 * D_M`. With the current `D_M = 12 m`, this is a `24 m` usable radius; derive it from the scale class instead of hardcoding it. The gate model's actual clear opening must be at least this usable radius.

The project uses Z-up and local `+Y` forward. The model origin must be at the passage center, or the asset must identify that center with a `path_center` anchor. The circular opening's normal aligns with local `+Y`. `passing_offsets` are not part of this contract.

Generate a deterministic open 3D route through the ordered gate centers. Cubic Hermite segments may be used; each gate's transformed `forward` axis supplies the directed route tangent, and tangent magnitude is derived deterministically from neighboring gate spacing. The route must interpolate every gate center and remain tangent-continuous through each gate. The route representation is not limited to one cubic segment per pair of gates: it may add deterministic internal subdivisions/control points or circular-arc segments when needed to satisfy the required route shape. A single cubic Hermite segment does not guarantee an exact semicircle. Highways may bend in all three world axes and may contain full loop-shaped sections. Every ship's nose follows the route tangent. Construct the remaining ship orientation with a rotation-minimizing frame (parallel transport) along the curve, avoiding arbitrary roll and flips; apply authored gate roll as a smoothly interpolated twist about the tangent. A reverse-direction lane is a separate highway instance with its own ordered gates and orientations; it may use a different path.

Each schema-v1 highway instance may independently configure route shaping:

- `gate_straight_length` is a positive distance in meters from each gate center along its directed tangent to the beginning of the adjacent curved section. The route also extends this distance before the first gate and after the last gate. If omitted, it defaults to half the maximum Medium ship depth from the Scale Guide, so the maximum Medium collision envelope can pass the gate plane while the centerline remains straight. This is a route-shape constraint, not an additional obstacle-clearance value.
- `curve_strength` is a positive dimensionless multiplier for the Hermite tangent handles and additional-arc amplitude. `1.0` preserves the baseline handle scale; increasing it makes the transition bow more strongly, while decreasing it tightens the transition. It does not change gate centers, directed gate tangents, or straight-corridor lengths.
- `additional_arcs` is a nonnegative integer number of deterministic side-to-side bow cycles added to every curved inter-gate section. Each cycle adds two opposing lateral arcs and returns to the unmodified curve at the section endpoints with zero lateral derivative. Omission defaults to `0`. This setting changes route shape, not gate eligibility or passage clearance.

The route generator must reject parameters that cannot produce a finite continuous path; straight gate corridors must remain exact, and any added arc must join them with matching endpoint tangents. Defaults preserve the baseline curve shape apart from the derived straight gate corridors.

Route geometry acceptance includes both of these authored cases:

- **Two-gate hairpin:** Place two gates about 1 km apart with their forward directions opposed and neither pointing toward the other. The route leaves the first gate toward its authored right-hand side, forms a semicircular U-turn, reaches the second gate and follows its authored leftward exit tangent. It must not collapse to the straight chord between gates.
- **Three-gate vertical loop:** Place Gate 1 and Gate 3 at the same elevation, with Gate 3 east of Gate 1; both point north and remain upright. Place Gate 2 halfway between them horizontally and above them; it points south and is upside down: rotate it 180 degrees around its own local forward axis so its local up points down. The route rises in a first semicircular arc from Gate 1 through Gate 2, then descends in a second semicircular arc through Gate 3, with the small horizontal offset implied by Gate 1/Gate 3 separation. The route must pass through all three centers, preserve the authored directed tangent at every gate, and remain continuous in position and orientation. The orientation frame must incorporate Gate 2's inverted roll smoothly without a discontinuity or flip.

Both cases must be deterministic and covered by geometry tests that inspect sampled positions, gate-center interpolation, tangent alignment, expected rise/fall or turn side, gate-roll alignment, frame continuity and absence of unintended shortcuts or flips. If a mathematically exact semicircle is required, use circular-arc geometry; otherwise the chosen approximation must have a documented geometric tolerance and pass the same shape checks.

In map schema v1, each highway instance requires a unique map-local `instance_id`, `gate_asset_id`, `max_speed` in meters per second, `acceleration` in meters per second squared, and an ordered `gates` list. Each gate requires its own unique stable map-local `instance_id`, finite meter-based `position` and a `rotation_degrees` object with `heading`, `pitch` and `roll`. Reordering a gate does not change its identity. The referenced gate asset requires an ID, name, `asset_type: "highway_gate"`, schema version, an `anchors` reference to its model's `modelweaver.anchors.v1` metadata, `configs.damage`, `configs.recovery`, an `access` policy, model path and any texture/material references required by the model. The referenced metadata must be a valid `modelweaver.anchors.v1` document of type `highway_gate` with a positive finite top-level `passage_radius` in meters; it supplies the model's local `forward` and passage center. Positive finite `configs.capture_radius` and `configs.passage_radius` are optional independent overrides; each defaults to the metadata's `passage_radius` when absent. The resolved usable `passage_radius` must not exceed the metadata's `passage_radius`. The loader validates these references and numeric values only; it does not inspect model geometry or verify the actual opening. Physical opening clearance remains a separate model/render acceptance requirement. Damage and recovery fields follow the rules below. For current project compatibility, load the gate model as OBJ with its MTL and PNG texture references, following the existing model-resource pipeline. Use the same model-metadata `passage_radius` and optional override/fallback rule for Jumpgate models.

The highway-gate asset's `access` object requires `allowed_types`, a list of permitted world-object types. Type-specific allowlists constrain objects of that type; for ships, `ship_classes` lists permitted ship classes. Determine a ship's class from the top-level `class` field in its referenced `modelweaver.anchors.v1` ship-anchor document, not from the classes of its individual mount anchors. If the access policy, an applicable allowed type, or a ship class is missing or does not match, do not initiate highway entry. Missing access data never means unrestricted access. The initial policy is `{"allowed_types": ["ship"], "ship_classes": ["S", "M"]}`. Future types may be added deliberately with appropriate type-specific constraints; they are not implicitly accepted. Access eligibility is independent from physical clearance: permitted objects must also fit through the usable passage and satisfy applicable collision-envelope rules. These policy fields belong to the reusable gate asset, so all routes referencing that asset share its access policy.

Each route is open, has at least two gates and rejects coincident consecutive gate centers. Route sampling and error tolerance must be deterministic and independent of render frame rate. The highway's configured acceleration brings the ship toward `max_speed` along the route. Gravity and physical g-force simulation are not implied. On entry, the ship must face within 45 degrees of the local route tangent at the projected capture point; use the curve tangent, not gate forward. Project onto the closest route point within `capture_radius` and begin traversal there without teleporting its position. Preserve its velocity component along the route tangent; smoothly remove lateral displacement and velocity while correcting the relative ship-to-route rotation over exactly 3 seconds. After that, the nose follows the tangent and rotation-minimizing frame, with gate roll as the only authored twist. Entry overspeed decreases linearly to `max_speed` over exactly 3 seconds. On exit, forced ejection or end-gate arrival, player controls resume on the next simulation frame. Excess speed is corrected to the active ship maximum using the ship's configured `emergency_stop_seconds` deceleration scale; do not accelerate if already at or below the limit. Gravity and physical g-force simulation are not implied.

Each placed highway gate is a separately selectable world object registered with the shared target system under a unique map-local instance ID and category `highway_gate`; its reusable definition ID is not its instance ID. It is interactive and targetable, using the same selection rules as other world targets. Damage or route unavailability does not by itself remove targetability. Selecting a gate only selects it; it does not start traversal or bypass interaction checks. A persistent gate remains visible and registered even at zero hull. A non-persistent gate is removed at zero hull and does not respawn automatically; an external system may explicitly reactivate its map instance, restoring it with the asset's maximum shield and hull.

The reusable highway-gate asset authors `configs.damage.maximum_shield` and `configs.damage.maximum_hull`, plus `configs.recovery.shield_regeneration_rate` and `configs.recovery.hull_regeneration_rate`. Maximum hull must be positive; maximum shield and regeneration rates must be finite and nonnegative. A highway-gate asset used for recoverable route infrastructure sets `persistent: true`, which requires a strictly positive hull-regeneration rate. Regeneration rates use hit points per second, advance with simulation `dt`, and cap at the authored maximum. These are asset defaults; current shield and hull are independent runtime state on each placed gate instance, initialized at their maxima. Damage uses the standard shield-at-hit-start rule: while shield is above zero, a hit affects shield only; with shield already at zero, it affects hull.

A gate below maximum hull is unavailable for route traversal. A ship following the route is ejected shortly after the last fully repaired gate before the unavailable gate, as if that preceding gate were the route endpoint; the disabled gate and curve sample remain in route data. Place the ejection point one ship-collision radius beyond that repaired gate along the route, capped at half the distance to the next gate. It may next enter at a downstream gate whose hull is fully restored, or at the repaired gate after its hull is full. Shields do not determine route availability. Persistent gates remain visible at zero hull and regenerate in place, but are unavailable for traversal until fully repaired. Non-persistent gates are removed at zero hull; only an explicit external activation recreates them from their map instance and asset maxima, with no automatic respawn. Direct weapon hits are the only gate damage source; collisions and environmental damage do not damage gates. Shield regeneration follows the normal damage-recovery rules.

## Weapon shot effects
A weapon shot effect is a standalone `weapon_effect` asset stored at `assets/weapon_effects/<effect_id>/effect.json`. Weapon module definitions reference it by stable ID in `configs.effect_id`; they do not embed effect presentation data. Damage, projectile speed, range, lifetime and fire rate remain module gameplay values, separate from the effect's visual description.

VFX1 replaces the placeholder payload **in place**. Metadata and `schema_version: 1`
remain unchanged; `effect_type` is now `vfx-wpn-shooting`. Old `energy_projectile`
payloads, `visual.layers`, fixed backward trail lines and obsolete fields are rejected,
not adapted. `visual` has exactly `header`, `emitters`, and `events`.

### Shooting contract
- `header`: invisible presentation follower of the successful authoritative projectile
  spawn. Optional positive `duration` limits emission only. It never changes projectile
  speed, collision, range, lifetime, energy, or cooldown.
- `emitters`: 1–16 independent objects with unique nonempty `id`; required `shape`,
  `emission`, `size`, `lifetime`, `binding`, `orientation`, and `color`. No recursion.
- `emission`: `mode` is `once`, `interval`, or `rate`; `count` is 1–64 per event.
  Interval requires positive `interval` seconds; rate requires positive `rate` elements
  per second (before count multiplication). Repeating modes require explicit Boolean
  `immediate`; the other mode's field is forbidden. Optional `delay` and `duration`
  are seconds relative to shot start and emitter delay respectively. The duration
  endpoint is inclusive. Each update samples the observed projectile path linearly;
  overdue births receive scheduled positions and correct ages, not a frame-end clump.
- `shape`: `sphere`, `ring`, `smoke`, `horizontal_line`, or `vertical_line`.
  `size` is initial diameter (sphere/smoke/ring) or length (line), in metres.
  Positive size ≤100 m and lifetime ≤60 s may be scalars or ordered `[min,max]`
  random ranges. Ring requires `plane: "XZ"|"XY"|"YZ"` and `width` in metres,
  less than the smallest initial radius. Lines require positive `width` (thickness).
  `constant_width: true` retains ring width/line thickness while growing; a shrinking
  ring clamps its inner radius at zero. Otherwise all proportions scale together.
  Spheres and smoke are shared soft planar impostors, **not** true 3D volumes.
- `binding: "attached"` follows the header plus local XYZ `offset` (default zero);
  velocity fields are forbidden. `"free"` detaches at birth, with optional
  `speed_factor` (default 0, scalar/range within −10…10) multiplying projectile speed
  **at birth**, not adding to it. Subsequent speed changes do not accelerate it.
  Optional `cone_half_angle_degrees` uses uniform solid-angle sampling.
- Coordinates are Z-up, +Y forward, +X right. A continuously transported local
  frame avoids the world-up pole. `orientation` is `camera` (billboard), `projectile`
  (current header frame), `velocity` (own velocity, header direction for attached),
  or `world` (birth-fixed frame). Ring planes and line axes refer to this frame.
- Optional `brightness` (default 1, 0–100), `growth` (metres/second, default 0),
  `fade_in`/`fade_out` seconds, `rotation` degrees and `angular_velocity` degrees/second.
  Size is `initial_size + growth * age`; zero ends visibility, with no inverted scale.
  `shimmer` requires `frequency` Hz, `amplitude` 0–1 and Boolean `random_phase`.
  This is sinusoidal brightness, not refraction, illumination, or bloom.
- `color` is `{"rgb":[r,g,b],"opacity":0…1}` with sRGB components in 0…1.
  Optional `palette` entries add nonnegative `weight`, with positive total; choose once
  per element, independently of gameplay randomness. Seed/emitter/event/member
  identities determine random choices, including discarded birth identities.
- Optional `spatial_gradient` requires `axis: horizontal|vertical|radial`;
  `lifetime_gradient` has no axis and uses normalized age. Both have ordered `stops`
  of `{"at":0…1,"rgb":[...],"opacity":...}` with strictly increasing positions,
  including endpoints 0 and 1 (2–32 stops). Interpolation clamps endpoints.
  Base × selected palette × spatial × lifetime modulation is computed in linear
  light, then brightness/shimmer and opacity/fades. White/1 is neutral.
  The shared GLSL 1.30 shader handles texture sRGB decoding and display encoding
  (or leaves encoding to an sRGB framebuffer).
- Optional `texture` must be a decodable project-relative image under `assets/` or
  `content/`, ≤4096 pixels per axis. Absolute paths, directory escapes (including
  resolved links), scripts/shader paths and missing/corrupt resources fail loading
  with asset/emitter/field context. Procedural textures and geometry are shared.
  `blend: alpha|additive` defaults to alpha, with depth testing but no depth writes.
  Use alpha for smoke and readable rainbow bands; no per-particle dynamic lights.
- `end: stop|drain` defaults to stop for attached and drain for free.
  Confirmed hit, expiry, or removal stops emission. Stop hides elements immediately;
  drain lets their lifetimes finish. Existing trails drain in either case.
  Scene replacement and shutdown forcibly release all nodes and resources.

### World-history trails and safety budgets
Optional `trail` requires positive `lifetime` seconds, `width` metres, sampling
`distance` metres and maximum `interval` seconds, integer `segments` (1–256),
`width_falloff`/`opacity_falloff` exponents (0–8), and `color`. Optional
`spatial_gradient` selects `trail_length` (oldest→newest) or `trail_width`
(negative→positive ribbon side); these are distinct from lifetime coloring.
Width is subdivided at authored color stops to preserve parallel rainbow bands.
Trail color modulates the element's birth/palette and appearance at the point's
sample time; point-age falloff is separate. Points are world-fixed and expire at
their configured age within update resolution. No duplicate stationary segments.
`break_distance` (default 1000 m) or an explicit discontinuity separates histories;
no connecting segment crosses the break. At constant speed, length approximates
visual speed × point lifetime, subject to sample/segment limits.

Safety ceilings: 256 shot headers, 512 retained elements globally, 192 per shot,
64 per emitter by default (`limit` 1–256), 2048 trail segments globally, and 64
processed births per shot/update. Excess births are discarded, advancing identities
without a deferred burst. `priority` 0–10 sorts emitters within a shot, reserving
earlier opportunities for its core. No cross-shot priority guarantee is claimed.
Caches and detached node pools are bounded (128 entries each); ribbons batch
segments in one mesh per element. Counters expose dropped births/segments without
per-element logging. These are conservative safety limits, **not measured supported
capacity**; representative desktop CPU/GPU/memory acceptance remains required.

### Event profiles and shared preview
`events` requires `size` (metres), `brightness`, `muzzle_flash`, and `impacts`.
The explicit event profiles retain their established RGBA colors and core/shell
scales: muzzle adds `enabled`; muzzle and impacts have `lifetime_seconds` and
`fade_power`; impact profiles add `shape` (`orb|diamond|ring`) and `growth_scale`.
`impacts` requires `hull` and `shield`, with optional `destruction`.
These remain separate pooled event sprites (96 transient flashes), not flying
header emitters. Muzzle appears only for actual spawns; impacts/destruction require
confirmed `DamageResult`, never inferred projectile disappearance. Collision still
provides no surface normal.

Bundled authoring references are `blaster_pulse` (blue core, purple 0.2 s rings:
0.4 m + 1.2 m/s × 3 s = 4 m, slower palette sparks in a **20° total / 10° half**
cone), `sentinel_burst` (red projectile with 0.5 s history), `rainbow_prism`
(parallel-width and along-history rainbow examples), and `form_study`
(smoke, shrinking vertical lines, shimmer, negative speed). The latter two are
preview references, not new weapon assignments. Speeds/rates are visual tuning.

`python -B main.py --vfx-demo --vfx-speed 20 --vfx-seed 1` loads these through the
same validator and renderer as gameplay. `--vfx-seed -1` prints a fresh seed;
`--vfx-emitter rings` isolates an emitter; `--vfx-stress 8` repeatedly spawns eight
shots/profile/burst (clamped to 64), with live budget counters. Speed/fire cadence
are preview inputs, never saved into shooting assets. Controls: P pause, O 0.1×,
N one 1/60 s step, J single burst, R repeat toggle, H synthetic confirmed shield
hit, U hull, D destruction (where authored), E expiry, B bright/dark background,
V alternate camera. Synthetic shots expire after two seconds and drain; preview
never enters `WeaponSystem` or applies real damage. Engine layers remain active.
Offscreen shader execution is automated evidence, not visible desktop acceptance.

Each weapon module has its own effect asset: `blaster_mk1` references `blaster_pulse`, and `sentinel_mk1` references `sentinel_burst`. The booster is an engine module and has no shot effect.

Module definitions may include a `sounds` object: weapon modules use `fire`, while engine modules use `engine_loop`. The block is optional for backward compatibility. Values are project-relative resource paths, currently pointing to OGG files under `content/sounds/`. The runtime selects Panda3D's `p3openal_audio` backend before `ShowBase` initialization; all module audio is loaded through `loader.loadSfx` and played through that backend. Fire sounds play only for projectiles successfully spawned by a weapon; engine loops start with the mounted module and their volume follows target throttle. Sounds and particle effects are stopped or cleaned up when the scene is rebuilt or the runtime closes.

## Engine effects
An engine effect is a standalone `engine_effect` asset stored at `assets/engine_effects/<effect_id>/effect.json`. An engine module references it in `configs.effect_id`. The configured emitter offset is in the module's local coordinates and places the effect at the exhaust nozzle.

Schema v1 requires `id`, `name`, `asset_type` (`engine_effect`), `schema_version` and `visual`. The visual object defines 3D `emitter_offset`, `idle_intensity`, `maximum_intensity`, `glow_intensity`, a `particles` object and `layers`. `particles` requires `birth_rate_idle` and `birth_rate_maximum` (particles/second), `size_meters`, `lifetime_seconds`, `lifetime_spread_seconds`, `velocity_mps`, `velocity_spread_mps` and `emitter_radius_meters`. Each `core` and `shell` layer defines RGBA `color`, `size_scale`, `opacity`, `birth_rate_scale` and `velocity_scale`. Size, radius and emitter offset are in meters; velocity is meters/second; intensity is normalized from 0 to 1; glow intensity is a brightness multiplier from 0 to 8. Maximum intensity and birth rate must be at least their idle values.

The optional `visual.plume` object enables a generated tapered mesh in addition to the particle streams. It defines `enabled`, `shape` (`plume` or `orb`), `length_meters` (0.1-20), `width_meters` (0.05-10), `core_width_scale` (0.1-0.8) and `fade_power` (0.2-4). The outer shell uses the configured shell color/opacity and the narrow core uses the core layer. Length, width, brightness and particle emission respond to the commanded throttle; the geometric transition is smoothed. At zero throttle, new regular particles stop immediately while existing particles expire and the mesh fades away. The entire field is optional, so earlier schema-v1 engine effects remain valid.

The effect consists of separate core and shell Panda3D SpriteParticleRenderer streams emitted from a small sphere at the nozzle, travelling along local negative Y, plus the optional transparent core/shell plume mesh. Emission rate, particle speed and intensity follow commanded `speed_input_percent`, not actual velocity. Zero throttle stops new emission; existing particles fade out over their configured lifetime. Each particle layer's runtime pool is capped at 512 particles. Particle properties, plume parameters and numeric ranges are validated by the loader.

The current `booster_mk1` module references `booster_exhaust`. The same engine asset is used for both installed Booster-Mk1 instances; changing the asset reference allows a different engine module to use another effect.

### VFX3 target (planned; not implemented)
VFX3 replaces the engine-specific core/shell particle and plume configuration with
a small `engine_effect` schema-v2 description at the same asset path. Keep stable
effect IDs and module `configs.effect_id` references; migrate `booster_exhaust`
instead of adding a parallel engine-effect family or a schema-v1 compatibility
renderer. A flame-only profile must not require particle-emitter settings.

The runtime derives one normalized output factor from commanded target throttle:
`clamp(target_throttle_percent / 100, 0, 1)`. It does not use actual ship velocity.
There is no idle output: at zero throttle the flame and engine-emitted elements are
not visible and no new elements are born. Between zero and full throttle, effect
strength varies continuously and linearly. The optional flame's authored color,
maximum strength (0-1), and full-throttle size define its appearance at full output;
its dimensions, including exhaust depth, scale by the normalized factor, and its
visible strength is that factor multiplied by `maximum_strength`.

`visual` keeps the module-local nozzle offset and may define the flame and/or a flat
list of continuous emitters. Emitters reuse the family-independent shape,
appearance, color/palette, gradient, texture and blend behavior of the VFX1
shooting emitters, including sphere, ring, smoke and line shapes; the engine
adapter supplies the module/nozzle frame, continuous births and exhaust motion.
Throttle scales emitter birth rate and visible strength. Only `flame` is a new
visual primitive: it uses the shared appearance/gradient path and adds no separate
engine shader. Projectile headers, projectile-speed binding, shot trails and
muzzle/impact/destruction event profiles remain weapon-specific. Preserve the
existing shape limitations, deterministic VFX randomness, bounded resource use
and scene-owned cleanup. Do not add a VFX editor, custom shader authoring,
dynamic lights, bloom or gameplay behavior in this package.

## Supported weapon boundary
The runtime implements projectile shooting visuals and prototype shield/hull damage. Schema-v2 weapon modules define level, projectile speed, fire rate, separate shield/hull damage, energy units per shot, range, lifetime and firing cone. At hit start, positive shield receives only shield damage; a hit that depletes it does not damage hull, and a later hit against zero shield applies hull damage. `vfx-wpn-shooting` is a presentation contract, not a damage category. Ship energy/cargo capacities are loaded base attributes; runtime maintains per-instance energy when a maximum is configured (`None` remains unavailable), charges only successfully spawned shots, and applies optional time-based energy/shield recovery. Cargo remains capacity data only; no cargo simulation exists. The runtime does not implement kinetic projectiles, beam simulation, guided or unguided rockets, explosions, material-dependent impacts, shield surfaces or collision normals. The effect schema keeps projectile, muzzle and impact profiles separate from gameplay values; additional families should be added only with their corresponding authoritative simulation events. A visual effect never changes targeting, collision or damage.

## Validation and implementation boundary
Load and validate each definition by stable ID, schema version, asset type, required fields, finite numeric values, ranges and typed references. Resolve all references before using the content; report the source asset and invalid reference on failure. Keep per-session discovery, reputation, alignment, docking permission and other mutable state outside static asset definitions.

Weapon energy cost uses schema-v2 `configs.energy_per_shot` in energy units/projectile. The player runtime passes its per-instance energy reserve to the weapon system; only returned projectile spawns are charged. Optional ship `configs.recovery` rates are in energy or shield units/second and absent rates do not regenerate. Confirmed shield/hull damage resets the three-second shield-recovery delay; recovery uses simulation `dt` and never exceeds the respective maximum.

The repository has no faction, field, stargate or station definitions. It contains one validated highway-gate definition and one schema-v1 test highway in `sol`. Each placed gate has independent `DamageSystem` state initialized from asset damage, recovery and persistence fields. Direct weapon hits use the shared shield-at-hit-start rule; shield recovery observes the three-second delay, hull recovery uses simulation `dt`, and both cap at their maxima. Persistent zero-hull gates remain visible and recover in place. Non-persistent zero-hull gates are removed and can return only through explicit external activation; route curves remain independent sampled data. Traversal and route authorization remain outside this slice. The deterministic test-world station and gate placeholders remain separate runtime test objects, not definitions in this asset system. Weapon and engine effect definitions are loaded and applied to projectile/exhaust visuals; their glow values do not imply bloom post-processing or arbitrary executable/custom shader behavior.
