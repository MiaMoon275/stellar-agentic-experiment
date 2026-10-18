# Economy and Quests

## Scope and status
The prototype is intended to include a basic functional economy and mission/order foundation so NPC activity has understandable purposes. Neither system is implemented: there are no goods, inventories, prices, production, trading, mining or mission definitions/runtime. Current ship data has shield/hull maxima and flight tuning, but no cargo capacity. The current test station is a placeholder, not an economic asset.

This document records required information and responsibilities, not an economic formula or committed balance values.

## Trade and transport
Traders move goods between stations or other eligible trade locations when the route presents an economically sensible opportunity. Decisions need, at minimum, buy/sell prices, available quantities, cargo capacity, route distance and relevant operating/transport costs, route threats and the trader's current order. Trade state must be persistent enough to survive inactive simulation and consistent with [NPC and World Simulation](npc-and-world-simulation.md).

Do not model traders as random goods movement. The calculation must explain why a trade is viable, but profitability thresholds, fees, price updates and market behavior remain open. Cargo capacity's unit and how mixed goods occupy it must be decided before real inventory data is authored.

## Mining and refining
Miner behavior needs an eligible asteroid-belt/field, a mining-capable actor or equipment, extractable resource definitions, output quantities and an appropriate refining destination. A miner selects a suitable region, travels there, works preferentially near the belt edge, transports resources to a compatible refining station, and may repeat the cycle if its order remains valid. Military escort is possible in threatened areas.

The system needs data for resources, extraction duration/yield, cargo, station processing capability, route and assignment/order state. Quantities, recipes, extraction balance and danger formulas remain undecided and must coordinate with asset schemas and NPC persistence.

## Missions and NPC orders
The prototype requires a basic order/mission foundation. NPC roles use orders such as trade, patrol, escort, mining, rescue/help or hostile engagement. An order needs an identity, owner/actor references, objective, relevant route/stops, state/progress, timing and completion/failure outcome sufficient to resume after simulation transitions. Avoid defining a complete campaign or quest framework until concrete mission workflows require it.

Combat or emergency behavior may suspend an order; after the interruption the NPC checks whether the order remains valid before resuming it. Navigation, autopilot, interaction, NPC intent and mission completion remain separate responsibilities.

## Proposed implementation boundaries
There is no current economy or mission code. Possible future boundaries are a renderer-independent economy/trade rules module and a mission/order state module, with asset/data loading through the existing `game/asset_loader.py` conventions where appropriate. Exact filenames and persistence models should be chosen after the state ownership and asset/schema needs are defined; no files or APIs are implied to exist.

## Open decisions
- Goods/resource identity, units, quality, storage and mixed-cargo capacity rules.
- Market ownership, price/quantity changes, replenishment/production and trade profitability criteria.
- Transport and operating costs, risk representation and how these affect route choice; initial route ranking uses estimated travel time but does not yet include economic or risk costs.
- Mining resource distribution, extraction time/yield, refining recipes and station compatibility.
- Mission/order authoring, assignment, cancellation, failure, reward and recovery rules.
- Persistence and consistency model for inventories, markets, orders and background time advancement.

## Implementation boundary
The prototype scope calls for foundations, not a complete economy simulation. Implement the smallest coherent trade/mining/order loop only after cargo capacity, NPC persistence and multi-system navigation contracts are defined. See [Implementation Plan](implementation-plan.md) for dependencies.
