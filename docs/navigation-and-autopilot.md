# Navigation and Autopilot

## Scope and current status
This document defines route planning and route execution boundaries. Pathfinding, general autopilot and multi-map travel are not implemented. The asset loader supports schema-v3 highway instances; placed gates are rendered/registered as targets, have instance-local weapon damage and recovery, and a pure deterministic geometry module samples their route with transported frames. The player can traverse the `sol` four-gate test route through the renderer-independent `game/highway_traversal.py` controller. NPCs can later consume the same movement boundary, but no NPC runtime or general interaction-authority service exists.

Navigation planning is shared by player-facing route requests and NPCs. It is independent of rendering and does not directly steer a ship.

## Route planning
Pathfinding returns an ordered route from the current navigable location to a destination. A route may include intermediate systems, gates, highways, stations, other navigation points, and spatial waypoints needed to avoid obstacles.

Keep these route concepts distinct:

- **Geometric shortest path:** shortest distance through open space without using map connections or considering obstacles.
- **Network route:** shortest eligible route using the currently available travel links, including gates and highways.
- **Flyable route:** a route that also accounts for ship movement constraints, stationary obstacles, object dimensions, approach geometry and safety clearance.

The approved initial network-route cost is estimated travel time; geometric distance remains a separately reportable route measure. Estimate free-flight legs using the ship's maximum travel-mode speed and highway legs using the highway's `max_speed`, even when that value exceeds the ship's free-flight maximum. Thus a longer highway may be faster than a shorter free-flight route. Initially use constant-speed segment estimates (`distance / applicable speed`); add acceleration/convergence time when the movement profiles are available to the planner. A highway's distance is its sampled curve arc length, including only the traversed fraction for partial entry/exit. A stargate contributes no spatial distance; its transition time is a separate unresolved input and must not be silently mixed with distance. Keep the route model extensible for future danger, fuel, toll, restricted-space or economic costs, but do not activate those factors now. If route times are equal within the planner's documented numeric comparison tolerance, choose the lexicographically smallest canonical sequence of directed link IDs. This tie-break is independent of JSON ordering; the tolerance must be centralized and tested.

Graph node identity is the canonical pair `(map_id, map_local_object_id)`, using the stable ID of the placed navigation object (an `instance_id` where the map schema defines one). A highway is a directed link identified by `(map_id, highway_instance_id)`; its direction follows the ordered gate list, and a reverse direction requires a separate highway instance. Because ships may enter or leave at any route point within `capture_radius`, route planning may create virtual entry/exit nodes at deterministic projections onto the directed highway curve and price only the traversed arc-length fraction.

Stargates are directed links with an explicit destination `(map_id, stargate_instance_id)`. A reverse connection must be authored as a separate directed link; do not infer bidirectionality. Highways and stargates connect reachable map locations; their runtime travel interactions are not implemented. A highway's internal curve is separate from network route planning: the map's ordered gate instances define a one-way deterministic 3D route through their passage centers, with each rotated gate `forward` axis defining the directed tangent. Per-highway straight gate distances, curve strength and additional arc cycles affect only this internal geometry, not route-planning costs, gate access or passage clearance. The route may use multiple Hermite segments, deterministic internal subdivisions or circular arcs to meet the required hairpin and loop shapes. A route-planning leg may use the highway as a link, but it does not define or alter that internal curve.

Flyable-route obstacle data uses explicit configured collision envelopes, not runtime mesh inspection. For initial static objects, use configured collision radii where available; represent the ship by the envelope derived from its size class. Expand obstacle envelopes by the applicable authored safety clearance. Missing dimensions or clearance data makes that segment ineligible for a flyable route rather than silently treating the object as harmless. Stations may be destinations or intermediate navigation points, but are obstacles unless the route explicitly approaches them as a destination. A route may approach an object only when it is the intended navigation/interaction target and corresponding approach requirements are met. Concrete general-purpose clearance values and arrival tolerances remain to be authored and tested.

## Highway traversal
Highway traversal is a distinct movement mode, not network route planning. Every ship assigned or authorized to follow a highway uses the same route motion and orientation rules. A player may enter at any point along the route by entering the `capture_radius` corridor while mouse-look is inactive; this radius comes from the highway-gate asset and applies along the entire route. Entry is not limited to either endpoint. NPC entry is controlled by its autopilot/interaction state, not by player mouse input.

Traversal eligibility is controlled by the referenced reusable highway-gate asset's `access` policy. `allowed_types` allowlists world-object types; type-specific allowlists further constrain those objects, with `ship_classes` applying to ships. Read a ship's class from the top-level `class` in its referenced `modelweaver.anchors.v1` document, not from its individual mount anchors. If the policy, applicable type, or ship class is missing or does not match, do not initiate highway entry; missing policy data is not unrestricted access. The initial policy allows only ships of classes S and M. Eligibility does not guarantee physical fit: passage-radius, collision-envelope and clearance requirements remain separate. The loader validates the declared anchor metadata and radius values but does not inspect model mesh geometry; actual opening clearance belongs to visual/model acceptance.

Each highway gate is a visible portal structure with a round opening perpendicular to its local `forward` axis. The opening must be unobstructed; frame, supports and decorative geometry stay outside the required passage clearance. The route's usable passage radius is separate from its `capture_radius` and from the curve's bend radius. Use the Medium class maximum envelope in the [Scale Guide](scales.md) as its game collision envelope. For its transverse width `D_M`, set every ship-to-ship and outer-ship-to-opening clearance to `S = D_M / 4`, giving `passage_radius >= 1.5 * D_M + 2 * S = 2 * D_M` (currently `24 m` for `D_M = 12 m`). Validate the actual gate opening and the route-wide passage against this class-derived clearance; do not treat the entry capture range as available flight space.

On entry, project the ship onto the closest route point within `capture_radius` without teleporting its position, and set its route progress to that point. Preserve the velocity component along the route tangent. Below highway `max_speed`, preserve speed and accelerate using the highway's configured acceleration; above it, reduce speed linearly to `max_speed` over exactly 3 seconds. This deterministic overspeed profile was selected for the first playable slice. Smoothly remove lateral displacement and velocity while correcting the relative ship-to-route rotation over exactly 3 seconds. At the end, the nose points exactly along the route tangent. Use a rotation-minimizing frame (parallel transport) to carry ship-up continuously through steep curves and loops; interpolate authored gate roll as a controlled twist around the tangent. For the player, entering highway traversal is driven by the spatial capture condition while mouse-look is inactive; exiting is driven by mouse-look becoming active, not by a click event. The current mouse-look activation threshold (drag beyond 4 pixels) applies. During normal traversal, switching mouse-look off again inside `capture_radius` immediately re-enters; no cooldown, hysteresis or radius exit/re-entry is required. A forced ejection at a damaged gate is different: the ship remains ineligible until the next downstream full-hull gate or until that same gate is fully repaired; repaired-gate re-entry is local to that gate.

At manual exit or forced ejection, the ship leaves the curve along the current route tangent and continues in a straight line. Over 3 seconds, linearly reduce its speed to the ship's active maximum speed if it is currently faster; do not accelerate it if it is already at or below that limit. Highway traversal does not choose a network route or authorize a separate gate/station interaction.

Each placed highway gate has independent current shield and hull state initialized from its gate asset. Only direct weapon hits damage gates; collisions and environmental damage do not. Damage follows the shared hit-start shield rule: if shield is above zero at hit start, only shield takes damage; hull damage applies only when shield was already zero. A gate below maximum hull is unavailable for route traversal. A ship is ejected shortly after the last fully repaired gate before the unavailable gate, as if that preceding gate were the route endpoint; place the ejection point one ship-collision radius beyond that gate along the route, capped at half the distance to the next gate. If none of the preceding gates is fully repaired, eject one collision radius before the first route sample along its reverse tangent. The disabled gate object and curve point remain in route data. After ejection, it may re-enter only at a downstream gate with full hull or at the damaged gate after full repair. Shields do not affect passage eligibility.

Gate shield and hull regenerate independently at their asset-authored rates, using simulation `dt` and capped at their maxima; shield recovery follows the normal damage-recovery delay. A persistent gate remains visible and registered at zero hull and regenerates in place, but is unavailable for traversal until fully repaired. A non-persistent gate is removed at zero hull and does not respawn automatically. An external system may explicitly reactivate its declared map instance; activation recreates the target and presentation at the asset's maximum shield and hull without rebuilding route samples.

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
- Stargate transition timing and map loading behavior.
- Schema-v3 migration behavior and map discovery.
- Concrete general-purpose obstacle safety-clearance values, station approach corridors and arrival tolerances.
- How a route is refreshed after a blocked/changed edge.
- Flight-controller command interface and how player manual input pauses/resumes autopilot.
- Which conditions permit each interaction and what state a failed interaction returns.

## Implementation boundary
These are future rules and proposed module boundaries, not implemented features. Navigation must reuse the existing time-based flight model rather than replace or simplify it. See [Implementation Plan](implementation-plan.md) for package sequencing.
