# Static World and Faction Asset System

## Scope and status
This document defines the intended data model for static world and faction content. It is a requirement, not evidence that these asset types or their runtime systems are implemented. The current asset loader supports the existing versioned ship and module definitions only. Add support for new asset types deliberately, without changing the meaning of existing schemas.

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
A map is a scene, usually a star system, and owns static references to its contents. `galaxy_position` is a 2D location in galaxy-map space; it is independent of positions measured in the map's 3D world.

Required map fields are `id`, `asset_type`, `name`, `faction_id`, `visible_by_default`, `galaxy_position`, `fields`, `stargates`, `stations` and `highways`. The four content fields are ordered lists of asset IDs. Empty lists are valid. The map's `faction_id` identifies its controlling faction or is `null` when unowned.

```json
{
  "id": "map_cool_starsystem",
  "name": "Cool Starsystem",
  "asset_type": "map",
  "schema_version": 1,
  "faction_id": "faction_cool",
  "visible_by_default": true,
  "galaxy_position": {
    "x": 0,
    "y": 0
  },
  "fields": [],
  "stargates": [],
  "stations": [],
  "highways": []
}
```

## Fields
Fields are bounded static regions within a map. A field may be spherical or ellipsoidal, has a world position, axis extents and a rotation, and may describe asteroid populations, nebulae, NPC spawn definitions or other static/procedural content. Field contents are data or asset references, not executable behavior.

The meaning of `size` (radius, semi-axis or full extent), supported shape values, density ranges, asteroid size units and spawn schema must be fixed by the field schema before content is authored. The example's density values are illustrative only.

```json
{
  "id": "field_asteroids_01",
  "asset_type": "field",
  "schema_version": 1,
  "shape": "ellipsoid",
  "position": {
    "x": 250,
    "y": 1420,
    "z": 0
  },
  "size": {
    "x": 70,
    "y": 95,
    "z": 50
  },
  "rotation_degrees": {
    "x": 65,
    "y": 0,
    "z": 0
  },
  "faction_id": null,
  "content": {
    "asteroids": {
      "asset_id": "rock_asteroids01",
      "min_size": 1,
      "max_size": 8,
      "density": 0.5
    },
    "nebula": {
      "density": 0.25,
      "color": "#AA336A"
    },
    "npc_spawns": []
  }
}
```

## Faction assignment
Maps, NPCs and stations have a `faction_id` identifying their owning or controlling faction, or `null` for neutral/unowned objects. Apply the same meaning and reference validation across these asset types. This assignment is used by reputation, diplomacy, protection and access rules; it does not itself define those rules.

## Stargates
A stargate is located in one map and points to a destination map. When the connection has a fixed endpoint, it also references the destination stargate. A ship may use a gate only when it can reach it and satisfies the applicable travel rules.

```json
{
  "id": "gate_cool_to_outer",
  "asset_type": "stargate",
  "schema_version": 1,
  "position": {
    "x": 100,
    "y": 0,
    "z": 250
  },
  "destination": {
    "map_id": "map_outer_system",
    "stargate_id": "gate_outer_to_cool"
  }
}
```

The connection model must decide whether two-way travel uses two directional gate assets or one shared bidirectional connection. Validate destination map and gate references and prevent invalid/self-referential connections according to the eventual rules.

## Stations
A station is a spatial object in a map and references the station model or station asset it uses. Required data includes `id`, `name`, `faction_id`, `position`, `station_asset_id` and `dockable`.

`dockable: true` means the station supports docking in principle; it does not grant access to every ship. At a faction station, the player's reputation must be at least neutral. Additional restrictions belong in configurable docking rules. The reputation scale and neutral threshold must be defined centrally.

## Highways
A highway is a fixed route whose ordered connectors define its path. Connectors have stable IDs and static 3D positions; the route may vary along X, Y and Z and need not be straight. Generate the traversed path with smooth spline interpolation so transitions do not have abrupt direction changes.

Each highway requires an ID, speed, an ordered connector list and permitted ship classes. Only S and M ships may use highways; L ships are not permitted. Specify the speed unit and range in the schema (project world speeds use meters per second).

The spline type, endpoint handling, behavior for too few or duplicate connectors, and route sampling/tolerance must be decided and documented before implementation so routes are reproducible.

```json
{
  "id": "highway_station_to_gate",
  "asset_type": "highway",
  "schema_version": 1,
  "speed": 250,
  "allowed_ship_classes": ["S", "M"],
  "connectors": [
    {
      "id": "connector_01",
      "position": {
        "x": 0,
        "y": 0,
        "z": 0
      }
    },
    {
      "id": "connector_02",
      "position": {
        "x": 400,
        "y": 120,
        "z": 250
      }
    },
    {
      "id": "connector_03",
      "position": {
        "x": 850,
        "y": 0,
        "z": 500
      }
    }
  ]
}
```

## Validation and implementation boundary
Load and validate each definition by stable ID, schema version, asset type, required fields, finite numeric values, ranges and typed references. Resolve all references before using the content; report the source asset and invalid reference on failure. Keep per-session discovery, reputation, alignment, docking permission and other mutable state outside static asset definitions.

The repository currently has no faction, map, field, stargate, station or highway assets. The existing deterministic test-world station and gate placeholders are runtime scene objects, not definitions in this asset system. Adding these schemas must not imply that the corresponding loader, map transition, NPC, diplomacy, docking or highway gameplay is implemented.
