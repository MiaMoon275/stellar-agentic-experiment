# NPC and World Simulation

## Scope and status
NPCs, a populated multi-system world, NPC persistence and background simulation are planned prototype capabilities. They are not implemented. The repository has placeholder test-world objects, a `sol` start map with a three-gate Highway geometry test, target registration, player flight/weapons/damage, and static asset conventions; it has no NPC actor model, NPC AI, highway traversal, world persistence or event processor.

The initial world plan is approximately 10-30 star systems, extensible with further maps. Activity varies by region, including trade centers, borders, mining regions and remote systems. Intended NPC roles include traders, patrols, combatants, miners, stations, convoys, police/military, pirates and rescue/help missions. This is a design target, not a current content count or guaranteed population density.

## Shared systems and role behavior
NPCs use shared flight/movement rules, targeting and combat calculations, [Navigation and Autopilot](navigation-and-autopilot.md), and the same interaction authorization and damage rules as player-controlled ships. AI chooses intent and timing; it must not create separate NPC-only hit physics, navigation or interaction implementations.

NPC behavior may decide whether combat is worthwhile based on ship capability, opposition, role/order, escorts, mission risk, escape options and nearby friendly/safe destinations. Exact weights remain role- and balance-level decisions. A combat decision interrupts the route/autopilot; after combat, the NPC can resume the original valid order. A retreat can select a nearby safe destination and request an authorized station interaction. Avoid perfect reactions: roles, experience or difficulty may change reaction time and decision quality, not authoritative projectile collision or damage rules.

NPCs can navigate and form up outside combat; in combat they use the free-flight model to maneuver, position and fire through the common weapon/mount checks. Escorts protect their assigned trader/convoy, miners operate preferentially near asteroid-belt edges, and military units patrol or engage according to faction hostility, sight/contact and current order. A patrol is not required to chase every possible target.

Economic roles and their dependencies are specified in [Economy and Quests](economy-and-quests.md). Faction behavior and hostility must use centrally defined faction/rule data; current faction assets and diplomacy are not implemented.

## Persistent actors and time-based travel
An NPC is a persistent actor, not disposable scenery removed merely because no player sees it. Persist only role-relevant state, with an identity stable across simulation modes. Candidate state includes NPC ID, ship/loadout reference, faction, system, origin/destination, route, current leg/progress, planned gate passages and arrival times, damage/status, cargo/order, missions and resolved travel events. The actual schema must be derived from role needs and existing models; do not duplicate derivable values without a reason.

During inactive travel, advance route progress and expected passage/arrival times from elapsed time rather than continuously simulating every ship. A trader observed in one system and later sought in another must appear at a plausible, reproducible position along its planned route at that time, not at a newly randomized location. Entry to a system with players should instantiate the ship at the route's gate entry and then hand it to detailed flight simulation consistent with the actual movement model.

Activate detailed spatial simulation when an NPC can be seen or directly influenced, when a player enters a system where the NPC should be according to its route/time, when the NPC enters a player-occupied system, or when a relevant event changes its state. Do not activate every NPC in the galaxy merely because it exists.

## Simulation transitions and events
Transitions between background and detailed simulation preserve identity/faction, route and schedule, relevant position/motion, damage, cargo/order, resolved events and danger-section results. A transition must not duplicate a ship, discard cargo, reset an order, move the NPC implausibly or replay an already resolved event. If combat, detours or blockages alter a route, recompute affected schedule segments consistently.

Background danger is evaluated when the NPC reaches the applicable route segment, based on the segment and relevant threats, faction state, ship/escort capability and protection. Event probabilities and formulas are not set here. Store each outcome as a durable, idempotent event so repeated map visits or server processing do not reroll it. A destroyed actor remains destroyed unless a separately defined replacement/spawn rule applies.

Do not resolve the same situation simultaneously as abstract background danger and detailed observed combat. Once a player can observe or interact with it, the detailed simulation owns that encounter. Transition state must make the handoff explicit so that abstract loss and real combat cannot both apply.

## Proposed module boundaries
No NPC modules exist. Candidate boundaries for a later implementation include `game/npc_state.py` for role-neutral actor state, `game/npc_simulation.py` for simulation-mode transitions and time-based travel/events, and separate role/decision components as justified by actual behavior. Persistent storage must be owned behind an explicit adapter, not by HUD, scene nodes or AI widgets. These names are proposals, not existing APIs.

## Open decisions
- Authoritative owner and storage contract for durable NPC state and events.
- NPC spawn/identity lifecycle, replacement policies and what happens after permanent loss.
- Time source, schedule precision, deterministic event seed/idempotency key and retry behavior.
- Criteria for visibility, direct influence, relevant event and active-simulation radius.
- NPC activity densities by system/region and the workload/quality thresholds.
- Threat information available to an NPC and role-specific decision weights.
- Formation spacing, collision avoidance and escape behavior.
- How persistent actor state and active simulation migrate between processes/hosts if later needed.

## Implementation boundary
The NPC world is a planned prototype scope, not an implemented system. First establish navigation, persistence ownership, event idempotency and simulation handoff contracts; then add role behavior incrementally. The multiplayer authority and measurement requirements are in [Multiplayer Architecture](multiplayer-architecture.md).
