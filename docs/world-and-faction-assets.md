# World and Faction Assets

## Status and scope

This document defines the intended static data model for factions and world content. It is a design specification, not evidence that these asset types or their gameplay systems are implemented. The current `game/asset_loader.py` supports ship and module assets only; no faction, map, field, stargate, station, or highway definitions currently exist.

## Shared asset conventions

Each static game object is defined by one UTF-8 JSON file. Every definition has a globally unique, stable `id`, an `asset_type`, and an integer `schema_version`. Names and descriptions are presentation text and may change; references always use IDs, never names. The existing ship/module definitions use `asset_type` and `schema_version`; new asset types should follow that convention rather than introducing a second `type` field.

- JSON must use double-quoted strings, `true`/`false`, and `null`; reject comments, trailing commas, and non-standard numeric values such as `NaN`.
- Use `faction_id: null` for an explicitly neutral or unowned object. Omit it only where the asset type does not define faction ownership.
- All 3D positions, dimensions, speeds, and distances use meters (m) and the project's Z-up coordinate system; ship forward is `+Y`. Galaxy-map positions use the same meter unit in the map's X/Y plane.
- Rotation values are expressed in degrees. The Euler rotation order for new world assets is not yet selected; do not interpret `rotation_degrees` in implementation until that order is recorded in [Decisions and Open Questions](decisions-and-open-questions.md).
- A reference must resolve to an asset with the expected type. Lists of referenced content contain asset IDs.
- Each asset type must identify required and optional fields, allowed value types, ranges, and reference constraints. Definitions are immutable content; mutable player and world state is stored separately.
- JSON files contain no comments. Put explanations and examples in documentation.

The current runtime loader additionally expects `model`, nonempty `textures` and `materials` objects, and `configs` for ship/module assets. Those existing requirements do not automatically apply to world-asset types.

## Factions, relationships, reputation, and alignment

A faction is its own asset with required `id`, `asset_type: "faction"`, `schema_version`, and nonempty display `name`. A display `title` and `description` are optional. Its `relations` object maps other faction IDs to directional relationship values. Relationship values are finite numbers from -100 to 100: -100 is maximally hostile, 0 neutral, and 100 maximally favorable. A missing entry means no explicit relationship is defined. The value from A to B is independent of B to A.

Player reputation is runtime state, separate from static faction relationships and from faction alignment. It contains one finite value per faction ID, initially neutral (0), on the same -100-to-100 scale. Gameplay actions may change several faction values. An action's reputation changes, thresholds, and resulting benefits belong in central gameplay rules/configuration, not individual faction assets or hard-coded per-object behavior. Rule effects must name faction IDs and must not assume that an asset's display name is stable.

Faction alignment is a separate optional player-state choice identifying the faction with which the player actively identifies. It does not replace or reset reputation. If the game permits alignment, its eligibility and effects are configurable rules. Configurable reputation benefits may include displaying a faction title, NPC protection in hostile territory, station discounts, or access to restricted goods. Their thresholds and effects are not yet selected.

No reputation/alignment state model or central reputation-rule file currently exists. Its filename, persistence, action event vocabulary, relationship-to-reputation formula, benefit thresholds, and final policy for clamping or missing faction entries must be decided before implementation.

## Maps and star systems

A map is a scene, typically a star system, with required fields:

| Field | Requirement |
|---|---|
| `id` | Unique stable asset ID |
| `asset_type` | `"map"` |
| `schema_version` | Supported integer schema version |
| `name` | Nonempty display name |
| `faction_id` | Faction ID or `null` |
| `visible_by_default` | Boolean |
| `galaxy_position` | Object with finite numeric `x` and `y` coordinates in meters |
| `fields` | Array of field asset IDs; may be empty |
| `stargates` | Array of stargate asset IDs; may be empty |
| `stations` | Array of station asset IDs; may be empty |
| `highways` | Array of highway asset IDs; may be empty |

Each referenced object must belong to this map, and an ID must not be repeated in the same list. These arrays are references rather than copies of the referenced definitions.

```json
{
  "id": "map_cool_starsystem",
  "asset_type": "map",
  "schema_version": 1,
  "name": "Cool Starsystem",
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

A field is a bounded region in one map. Its required fields are `id`, `asset_type: "field"`, `schema_version`, `position`, `size`, `rotation_degrees`, `faction_id`, and `content`. `position` is a finite 3D vector in meters. `size` is a finite, strictly positive 3D vector of ellipsoid radii in meters; a spherical field has equal radii on all three axes. Rotation is in degrees and uses the project-wide rotation order once that order has been selected.

`content` may define:

- `asteroids`: optional object with required `asset_id`, positive `min_size` and `max_size` in meters (`min_size <= max_size`), and `density` from 0 to 1 inclusive.
- `nebula`: optional object with `density` from 0 to 1 inclusive and a six-digit HTML RGB `color` such as `"#AA336A"`.
- `npc_spawns`: optional array of NPC-spawn definition IDs. Spawn definitions must specify their NPC asset and any spawn-specific parameters; spawn rules and value ranges require their own schema.

An absent content category means that category is not authored in the field. Asset IDs used for asteroid and NPC content must resolve to the expected asset types.

```json
{
  "id": "field_asteroids_01",
  "asset_type": "field",
  "schema_version": 1,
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

## Faction ownership

Maps, fields, NPCs, and stations use the same `faction_id` rule: a valid faction asset ID means faction-owned; `null` means neutral/unowned. Validate non-null references against faction assets. Ownership is input to reputation, diplomacy, protection, and access rules; it does not itself implement those rules.

## Stargates

A stargate is a positioned map object. Its required fields are `id`, `asset_type: "stargate"`, `schema_version`, `position`, and `destination`. `position` is a finite 3D vector in meters. `destination.map_id` is required and references a map; `destination.stargate_id` is optional and identifies a fixed counterpart gate on that map.

Each direction is represented by its own stargate asset. A reciprocal route therefore has two gate assets, each with its own position and destination reference. A one-way destination may omit `stargate_id`. Gate use also requires a reachable gate and satisfaction of gameplay access rules; those conditions are not encoded as an automatic consequence of the destination reference.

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

## Stations and docking

A station has required `id`, `asset_type: "station"`, `schema_version`, nonempty `name`, `faction_id` (faction ID or `null`), `position` (finite 3D vector in meters), `station_asset_id` (reference to its station model/content asset), and `dockable` (boolean). `dockable: false` always forbids docking. `dockable: true` means only that docking is supported, not that every ship is allowed to dock.

For a faction-owned station, the baseline rule requires player reputation with that faction to be at least neutral (0). Central docking rules may add configurable requirements. A neutral station has no faction-reputation check unless another explicit docking rule applies. Discounts and access to exclusive goods are also rules, not effects implied by `faction_id`.

```json
{
  "id": "station_cool_trade",
  "asset_type": "station",
  "schema_version": 1,
  "name": "Cool Trade Station",
  "faction_id": "faction_cool",
  "position": {
    "x": 0,
    "y": 600,
    "z": 0
  },
  "station_asset_id": "station_model_trade",
  "dockable": true
}
```

## Highways

A highway is a route associated with a map. It has required `id`, `asset_type: "highway"`, `schema_version`, positive finite `speed` in meters per second, `allowed_ship_classes`, and `connectors`. The connector list has at least two entries and preserves route order. Each connector has a unique route-local `id` and a finite 3D `position` in meters. Connector positions define the route; the resulting path may curve and change along all three axes.

Only S and M ships may use highways; L ships are prohibited. The serialized `allowed_ship_classes` must be `["S", "M"]` and is validated against that rule, not treated as permission to enable L ships.

The route is interpolated using an open centripetal Catmull-Rom spline (`alpha = 0.5`) through the ordered connector positions. Use duplicated endpoint control points for the first and last spline spans. This fixes route shape and endpoint handling for reproducible evaluation; no general physics simulation is implied.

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

## Implementation boundary

These definitions extend the current asset design; they do not change the existing ship/module schema or claim that the runtime can load world assets. The current `assets/ships/...` JSON definitions already use stable IDs, `asset_type`, `schema_version`, and project-relative resource references, and no migration is needed for this specification. Add world-asset loading, reference validation, faction/reputation state, map construction, docking, and highway traversal as separate implementation work. Record schema and gameplay decisions in [Decisions and Open Questions](decisions-and-open-questions.md) before treating them as verified runtime behavior.
