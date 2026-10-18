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

Highways and stargates are graph connections between reachable endpoints; their travel semantics are not implemented. A highway's internal curve is separate from network route planning: the map's ordered gate instances define a one-way Hermite spline through their passage centers, with each rotated gate `forward` axis defining the local tangent. A route-planning leg may use the highway as a link, but it does not define or alter that internal curve. Stations may be destinations or intermediate navigation points, but are also obstacles unless the route explicitly approaches them as a destination. Gates, stations and other relevant stationary objects must be avoided using their actual configured dimensions and a suitable clearance. A route may approach an object only when it is the intended navigation/interaction target and the corresponding approach requirements are met. Object collision sizes and safe approach distances have not yet been defined by current map schemas.

## Highway traversal
Highway traversal is a distinct movement mode, not network route planning. Every ship assigned or authorized to follow a highway uses the same route motion and orientation rules. A player may enter at any point along the route by entering the `capture_radius` corridor while mouse-look is inactive; this radius comes from the highway-gate asset and applies along the entire route. Entry is not limited to either endpoint. NPC entry is controlled by its autopilot/interaction state, not by player mouse input.

Traversal eligibility is controlled by the referenced reusable highway-gate asset's `access` policy. `allowed_types` allowlists world-object types; type-specific allowlists further constrain those objects, with `ship_classes` applying to ships. Read a ship's class from the top-level `class` in its referenced `modelweaver.anchors.v1` document, not from its individual mount anchors. If the policy, applicable type, or ship class is missing or does not match, do not initiate highway entry; missing policy data is not unrestricted access. The initial policy allows only ships of classes S and M. Eligibility does not guarantee physical fit: passage-radius, collision-envelope and clearance requirements remain separate. The loader validates the declared anchor metadata and radius values but does not inspect model mesh geometry; actual opening clearance belongs to visual/model acceptance.

Each highway gate is a visible portal structure with a round opening perpendicular to its local `forward` axis. The opening must be unobstructed; frame, supports and decorative geometry stay outside the required passage clearance. The route's usable passage radius is separate from its `capture_radius` and from the curve's bend radius. Use the Medium class maximum envelope in the [Scale Guide](scales.md) as its game collision envelope. For its transverse width `D_M`, set every ship-to-ship and outer-ship-to-opening clearance to `S = D_M / 4`, giving `passage_radius >= 1.5 * D_M + 2 * S = 2 * D_M` (currently `24 m` for `D_M = 12 m`). Validate the actual gate opening and the route-wide passage against this class-derived clearance; do not treat the entry capture range as available flight space.

On entry, project the ship onto the closest route point within `capture_radius` without teleporting its position, and set its route progress to that point. Preserve the velocity component along the route tangent; smoothly remove lateral displacement and velocity while correcting the relative ship-to-route rotation over exactly 3 seconds. At the end, the nose points exactly along the route tangent. Use a rotation-minimizing frame (parallel transport) to carry ship-up continuously through steep curves and loops; interpolate authored gate roll as a controlled twist around the tangent. For the player, entering highway traversal is driven by the spatial capture condition while mouse-look is inactive; exiting is driven by mouse-look becoming active, not by a click event. The current mouse-look activation threshold (drag beyond 4 pixels) applies. During normal traversal, switching mouse-look off again inside `capture_radius` immediately re-enters; no cooldown, hysteresis or radius exit/re-entry is required. A forced ejection at a damaged gate is different: the ship remains ineligible until the next downstream full-hull gate or until that same gate is fully repaired, so immediate recapture cannot bypass the gate restriction. If entry speed exceeds `max_speed`, the convergence behavior remains open.

At manual exit or forced ejection, the ship leaves the curve along the current route tangent and continues in a straight line. Over 3 seconds, linearly reduce its speed to the ship's active maximum speed if it is currently faster; do not accelerate it if it is already at or below that limit. Highway traversal does not choose a network route or authorize a separate gate/station interaction.

Each placed highway gate has independent current shield and hull state initialized from its gate asset. Only direct weapon hits damage gates; collisions and environmental damage do not. Damage follows the shared hit-start shield rule: if shield is above zero at hit start, only shield takes damage; hull damage applies only when shield was already zero. A gate below maximum hull is unavailable for route traversal. A ship is ejected shortly after the last fully repaired gate before the unavailable gate, as if that preceding gate were the route endpoint; place the ejection point one ship-collision radius beyond that gate along the route, capped at half the distance to the next gate. The disabled gate object and curve point remain in route data. After ejection, it may re-enter only at a downstream gate with full hull or at the damaged gate after full repair. Shields do not affect passage eligibility.

Gate shield and hull regenerate independently at their asset-authored rates, using simulation `dt` and capped at their maxima; shield recovery follows the normal damage-recovery delay. The general asset `persistent` rule controls destruction: a gate without `persistent: true` may be destroyed at zero hull; a persistent gate remains in logical state at zero and regenerates, provided its asset has the required positive hull-regeneration rate. A persistent zero-hull gate is hidden from world rendering, while its route point remains.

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
- Speed convergence when entering above highway `max_speed`.
- Map graph identifier and route endpoint representation.
- Obstacle geometry source, safety clearances, station/gate approach corridors and arrival tolerances.
- Deterministic route tie-breaking and how a route is refreshed after a blocked/changed edge.
- Flight-controller command interface and how player manual input pauses/resumes autopilot.
- Which conditions permit each interaction and what state a failed interaction returns.

## Implementation boundary
These are future rules and proposed module boundaries, not implemented features. Navigation must reuse the existing time-based flight model rather than replace or simplify it. See [Implementation Plan](implementation-plan.md) for package sequencing.
