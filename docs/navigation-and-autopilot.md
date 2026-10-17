# Navigation and Autopilot

## Scope and current status
This document defines future route planning and route execution boundaries. The current repository has no pathfinding, autopilot, station/gate/highway world-content runtime, or multi-map travel. `assets/sols/sol/map.json` is the only map definition and its content lists are empty. The map loader validates lists of IDs but does not load or simulate those content types.

Navigation planning is shared by player-facing route requests and NPCs. It is independent of rendering and does not directly steer a ship.

## Route planning
Pathfinding returns an ordered route from the current navigable location to a destination. A route may include intermediate systems, gates, highways, stations, other navigation points, and spatial waypoints needed to avoid obstacles.

Keep these route concepts distinct:

- **Geometric shortest path:** shortest distance through open space without using map connections or considering obstacles.
- **Network route:** shortest eligible route using the currently available travel links, including gates and highways.
- **Flyable route:** a route that also accounts for ship movement constraints, stationary obstacles, object dimensions, approach geometry and safety clearance.

The approved initial route cost is distance only. The route model must permit future cost components such as danger, fuel, tolls, restricted space or economic interest without making those factors active now. Do not introduce unapproved weights. If multiple routes have equal distance, tie-breaking must be deterministic; the exact stable ordering is an implementation detail to settle before implementation if asset order is insufficient.

Highways and gates are graph connections between reachable endpoints; their travel semantics are not implemented. Stations may be destinations or intermediate navigation points, but are also obstacles unless the route explicitly approaches them as a destination. Gates, stations and other relevant stationary objects must be avoided using their actual configured dimensions and a suitable clearance. A route may approach an object only when it is the intended navigation/interaction target and the corresponding approach requirements are met. Object collision sizes and safe approach distances have not yet been defined by current map schemas.

Support multi-leg routes and named intermediate stops. Return route intent/data (legs, destinations and required transition/interaction points); do not own steering, arrival actions or interaction authorization.

## Autopilot
The autopilot consumes a route and the authoritative ship movement state, guides the ship along the current leg, makes course corrections, and detects arrival at intermediate and final destinations. It may request an interaction when the current route leg reaches an eligible target.

Keep responsibilities separate:

| Responsibility | Owns | Does not own |
|---|---|---|
| Pathfinding | Route graph, route costs, obstacle-aware route result and intermediate stops | Ship control or interaction execution |
| Autopilot | Following a route, steering requests, course correction and arrival state | Route choice or bypassing interaction rules |
| Interaction system | Validating and executing docking, gate travel, highway entry and other supported actions | Route planning or NPC intent |
| NPC AI | Choosing an objective and when to use, interrupt or resume autopilot | A duplicate navigation/interaction implementation |

Docking, gate travel and highway entry must be requested only for the corresponding interactive object and only after its access conditions are satisfied. Combat or escape behavior may interrupt autopilot; the NPC retains enough route/mission state to resume or explicitly replace its intent.

## Proposed implementation boundary
The renderer-independent navigation responsibility is a proposed `game/navigation.py`; route execution is a proposed `game/autopilot.py`. Neither exists today. Existing `game/interaction.py` implements camera-ray target selection, not general world interactions; it should not silently acquire docking/gate behavior without an explicit interface. Map and asset ownership remains with `game/asset_loader.py` and the versioned definitions described in [Asset Systems](asset-system.md).

## Open decisions
- Gate directionality, destination validation, transition timing and map loading behavior.
- Highway route/traversal semantics and how a ship joins or leaves one.
- Map graph identifier and route endpoint representation.
- Obstacle geometry source, safety clearances, station/gate approach corridors and arrival tolerances.
- Deterministic route tie-breaking and how a route is refreshed after a blocked/changed edge.
- Flight-controller command interface and how player manual input pauses/resumes autopilot.
- Which conditions permit each interaction and what state a failed interaction returns.

## Implementation boundary
These are future rules and proposed module boundaries, not implemented features. Navigation must reuse the existing time-based flight model rather than replace or simplify it. See [Implementation Plan](implementation-plan.md) for package sequencing.
