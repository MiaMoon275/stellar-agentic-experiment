# Multiplayer Architecture

## Scope and status
Multiplayer is a future pure-multiplayer direction; the current prototype target remains single-player. The long-term goal is to design for at least 1,000 simultaneously active players, while making no capacity guarantee before implementation, profiling and realistic load tests. The repository currently has a Panda3D client/runtime only: no Gameserver, Django project, network transport, account service, persistent game database or distributed simulation.

This document defines desired boundaries and questions, not a selected library, protocol, hosting topology or final server design.

## Responsibility boundaries

| Component | Candidate responsibility | Boundary |
|---|---|---|
| Game client | Input, presentation, responsive local feedback and non-authoritative display calculations | Does not authoritatively decide hits, damage, inventory, NPC outcomes or persistent state |
| Python Gameserver | Authoritative real-time simulation for connected players and relevant active NPCs; validates actions and state transitions | Owns low-latency combat/movement decisions; communicates with persistence/backend services through explicit contracts |
| Django backend | Candidate owner for account-facing services, management/configuration and suitable non-tick-critical application workflows | Should not automatically process every movement/projectile tick; exact responsibilities require measurement and design |
| Persistent data store | Durable records for identities, NPC/world state, economy, missions and resolved events | Storage technology and consistency guarantees remain unselected |

## Client-server gameplay command boundary

Gameplay actions that may eventually cross the client/server boundary must enter game logic through a clearly defined central command interface. Introduce this boundary incrementally when relevant gameplay features are implemented or modified; existing systems do not all need speculative interfaces.

In the current local prototype, the runtime invokes a local dispatcher that forwards commands to the responsible existing gameplay systems. The dispatcher routes commands but does not implement gameplay rules. Reuse those systems wherever possible, and keep internal simulation operations that do not need to cross the client/server boundary outside the dispatcher. Gameplay systems must not depend on the dispatcher or network transport.

This is a desired boundary, not an implemented multiplayer or networking system. Its initial scope does not include a generic network API, network simulation, message serialization, connection lifecycle management or distributed infrastructure. Future multiplayer can transmit the same logical commands to an authoritative server for validation and execution; the boundary should make that transition easier without requiring every gameplay module to be rewritten.

Shared deterministic rules should be renderer-independent and reusable where appropriate, including effective attributes, targeting, weapons, damage, navigation and movement constraints. The standalone Map Editor may share applicable map schemas, validation and deterministic geometry with the runtime and eventual server, but its UI and viewport are not server dependencies. Client use can support display and responsiveness; the authoritative server validates consequential state. Avoid letting Panda `NodePath`, GUI widgets or process globals become domain interfaces. Refactor shared code narrowly when a real second consumer requires it, and preserve behavior with focused tests; this does not select multiplayer infrastructure or require sharing renderer-specific code.

## World simulation and authority
Use the active/background simulation distinction specified by [NPC and World Simulation](npc-and-world-simulation.md). Avoid global work over every ship each tick. Spatial indexes should support relevant queries for ships, targets, projectiles and collisions. Interest/visibility filtering should avoid sending every world update to every client.

Map-authored destructible world objects have one authoritative lifecycle record keyed by `(map_id, instance_id)`, including current health and an absolute UTC `respawn_at` when destroyed. This is shared world state, not a separate copy in each player's save. The authority resolves the respawn delay once, and restores the same map instance when `now >= respawn_at`; connected clients do not schedule or decide respawns independently. P33 provides graphics-free lifecycle rules, validated serialization and an in-memory state-store implementation; there is still no durable store or Gameserver, and the in-memory state does not survive restart.

The authoritative simulation must validate plausible state transitions using elapsed time and applicable movement/acceleration/turn rules. Legitimate discontinuities such as gates and highways must be explicit authorized transitions, not generic teleport exceptions. Event processing and persistence must prevent duplicate damage, loss, trade or route-danger outcomes.

## Field awareness and map presentation
Fields are not implemented in the current single-player prototype. When they are added, each generated object must carry an explicit stable association to exactly one owning field; clients must not have to infer that relationship from position alone.

Future multiplayer clients must receive the complete field definition, including its generation settings and seed, as well as the stable association between each generated object and exactly one field. The player-facing visual 2D map shows a field-level region or marker, not individual map markers for objects generated by that field. This is only a 2D-map presentation rule: it does not hide objects from 3D rendering, targeting, collision or other gameplay, and does not decide which objects the client receives for those purposes.

The authoritative simulation remains responsible for field-generated object identity, placement and mutable lifecycle state. Clients knowing the complete field definition does not make them authoritative and does not require them to generate objects. A client may use the received definition and explicit object-to-field association for presentation, but must not decide damage, destruction or respawn. Transport, update timing and interest filtering remain open. No network protocol or client/server implementation is selected here.

The first networked deployment need not be distributed across hosts. Keep process and ownership boundaries explicit so later partitioning is possible, but introduce no distributed infrastructure until measured load and failure requirements justify it.

## Scalability goals and measurement
At least 1,000 simultaneous players is an architectural target to pursue, not a verified capacity claim. Hundreds may be achievable with a suitable design, but that too requires profiling and load evidence. Performance depends on concentration by system as well as total population.

Plan staged load tests covering evenly distributed players and an extreme single-system hotspot. Measure:

- Simulation time per tick, tick delay and response latency.
- Concurrent players/NPCs, active fights and projectiles per system.
- Network messages and bytes per player and per spatial region.
- CPU and memory, including worst-case collision/query work.
- Database/persistence load, write amplification and recovery behavior.
- System/zone population skew and handoff overhead.

Use measurements to decide when to partition systems across processes or hosts. No benchmark result or fixed maximum is currently available.

## Django and Gameserver relationship
Django is the planned constant backend and must be considered in future design. A candidate split is Django for accounts, durable application data, management and non-real-time workflows, with the Python Gameserver owning low-latency authoritative simulation. Batch/event persistence may be appropriate, but transaction boundaries, update intervals and recovery behavior require explicit design. Django need not own every real-time position update.

Plausibility checks should consider position, velocity, elapsed time, acceleration/turn limits and authorized transitions. Validate transitions against server-owned simulation or signed/authorized events rather than trusting a syntactically valid client value. Include gates/highways and other legitimate changes to avoid false positives. This is an architectural requirement, not an anti-cheat guarantee.

## Simulation and persistence handoff
Persistent actor state and the detailed active simulation must have a clear owner and a single transition protocol. Durable state should include only the fields needed to reconstruct a consistent active actor; resolved events need stable identity/idempotency so retries cannot apply an outcome twice. Use a controlled handoff for system/zone migration and ensure an actor cannot be active authoritatively in two places at once.

Which process owns a system, how ownership is transferred, how failures recover in-flight state, and what consistency is required for each domain value remain open. The prototype should define modular contracts without implementing a multi-host cluster prematurely.

## PvP questions deferred
PvP-specific rules are intentionally deferred until server design begins and PvP behavior is concrete. Do not decide neutral-player attackability, security levels, faction penalties, group rules, ship-loss/recovery, respawn or harassment protection here. Maintain shared player/NPC combat rules and server authority so later PvP policy can be added without a second damage or hit system. See [Decisions and Open Questions](decisions-and-open-questions.md) for the decision timing.

## Open decisions
- Network transport/protocol, replication format and update frequencies.
- Authority and prediction model for movement, firing, hits, damage and interactions.
- Django API/service responsibilities, Gameserver/backend communication and persistence batching.
- Data store, transaction and consistency requirements by domain.
- System/zone ownership, spatial index design, handoff/failover and multi-process partitioning.
- NPC simulation ownership and safe catch-up after downtime.
- Load-test hardware, latency budgets, workload profiles and release thresholds.
- PvP rules, deferred until server/PvP planning.

## Implementation boundary
No multiplayer technology or network transport is selected, and no Gameserver or local command dispatcher is implemented. Introduce the local command boundary incrementally as relevant gameplay systems are changed. Select dependencies and infrastructure only after focused design and representative tests. Do not claim scalability based on architecture intent alone.
