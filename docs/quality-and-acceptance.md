# Quality and Acceptance

## Verification process
Test each work package against its criteria in the [Implementation Plan](implementation-plan.md). A review round includes startup or automated tests, observation of the affected behavior and checks for new critical errors. Allow no more than three review/fix rounds per work package. After round three, close the task; document remaining non-critical issues and impact rather than entering an endless cycle.

## Overall acceptance criteria

| Area | Verifiable condition |
|---|---|
| Startup | Documented launch command starts the game runtime in a clean environment using declared dependencies. Errors identify the resource and cause. |
| Runtime stability | The test world runs for 10 minutes without an unhandled error, continuously growing task/node count or critical log message. |
| Ship and modules | Exactly one hull and exactly five correct modules: two Blasters, one Sentinel and two Boosters on the five defined anchors. No required asset is missing. |
| Repeatability | Identical inputs for identical simulation duration produce the same flight state within defined tolerance. Movement uses `dt`/fixed steps, not render-frame count. |
| Zero speed input | Setting the user speed input to 0 immediately updates the target while actual velocity decelerates using ship-profile tuning; C stops within the configured emergency-stop time. After braking, position changes by no more than 0.01 m over 5 s without RCS or external forces. All three rotation axes remain controllable while braking. |
| Current prototype mouse control | Left-button drag controls pitch/yaw with the current virtual-stick axes and signs; a click selects exactly one object. GUI interaction does not rotate the ship. The full-screen cursor/lead design is a future criterion below. |
| WASD/QE | WASD moves along local axes, combined input remains normalized, Q/E rotates about the longitudinal axis. At 100%, normal speed does not exceed its configured limit. |
| Travel drive | T changes the visible state; speed does not exceed the initial 320 m/s target. Entry/exit is smooth, pressing T mid-transition reverses the request, and propulsion setpoint is preserved. |
| Current prototype continuous fire | Holding right mouse produces repeated per-mount requests; cooldown, cone and own-ship geometry limit each weapon independently. Cursor direction is camera-ray based and unaffected by target selection. Window-focus loss blocks new fire. Automated tests verify that a 20-degree half-angle rejects a 30-degree request and that 3 shots/s yields three shots in one second at both 30 and 60 updates/s. Future weapon enable/lead behavior is specified below. |
| Current prototype reticle | The current reticle and firing camera ray use the same screen coordinate. Each mounted muzzle independently aims at the nearest registered sphere intersection on that ray, or a stable 1000 m point when unobstructed; offset mounts converge without changing projectile collision or damage rules. This verifies the current prototype only, not the approved lead-display target behavior. |
| Targeting presentation sprites | Four independently tintable 2D target corners use the atlas and projection-sized bounds with a configurable pixel minimum; an off-screen target uses a viewport-clamped direction indicator. The player reticle is a separate sprite. The lead sprite stays hidden without an explicitly supplied world-space intercept; camera-ray fire aim is never presented as lead. Presentation does not change selection, firing or damage. |
| Target selection | A left-button click with no more than 4 pixels of mouse movement sets the target ID independently from firing; a drag remains flight rotation. Empty space clears selection; overlapping hits select the nearest interactive target. Selection never steers projectiles. Automated tests cover instance/asset ID separation, selection cleanup, and target positions. |
| Runtime target instances | The player ship and every interactive test object have one unique instance ID, matching scene node, category and damage state. Reusable asset IDs are not instance keys; scale cubes are absent from `TargetManager`. `main.py --validate` checks registration and repeated scene reconstruction. |
| Map asteroid targets | The ten `sol` map instances load the bundled Asteroid-Mk1 model and texture at their declared positions. Each has a unique selectable instance ID, shared asset ID, zero-shield positive-hull state, and independent damage lifecycle; destruction removes its node, registry entry and damage state. Rebuild restores all ten deterministically without adding map bounds or test-world constraints. |
| Damage and destruction | Ship shield/hull maxima come from schema-v2 `configs.damage`; weapon hits select shield or hull damage from shield-at-hit-start, with no overflow. A shield-depleting hit does not damage hull. Damage/destruction are instance-local and destruction removes the registry/damage entry and scene representation. Test-world damage numbers remain explicitly labeled test data. |
| P16 combat attributes | Ship and weapon base values load from schema-v2 immutable assets. Weapon level, projectile speed, fire rate, separate shield/hull damage and energy-per-shot fields validate; ship shield/hull/energy/cargo capacities are distinct. The pure effective-attribute calculator applies each unique additive modifier once, rejects duplicate IDs/invalid results, and does not mutate its base input. Energy use, regeneration and cargo operations remain out of scope. |
| Visual effects | Engine core/shell layers follow target throttle and stop new births at zero; existing particles expire by profile lifetime. Optional plume core/shell geometry follows commanded throttle with a smoothed scale and remains aligned under module transforms. Weapon core/shell/trails originate on the simulated projectile; muzzle flashes follow spawned shots; shield/hull/destruction effects occur only after confirmed `DamageResult` at the simulated hit position. JSON ranges validate, transient effects recycle within the configured global cap, and headless integration tests cover emission, plume response, hit gating and cleanup. |
| Object list | `All`, `Enemies` and `Stationary` show exactly the corresponding categories; filter changes do not change the current target ID. |
| Status displays | Own shield and hull bars read separate status values and update after a status change. Unknown is distinguishable from zero. Target status always follows the current target ID. |
| Windows | Settings and Debug Tools open, close, focus, move, dock and undock at four screen edges. Every title bar remains reachable after resize. |
| Window/game input | GUI dragging/clicking causes no ship rotation, firing or 3D selection; focus loss clears held input. |
| Window sizes | HUD is usable without overlapping text at 16:9, 4:3 and narrow window sizes; long names are safely truncated or wrapped. |
| Debug | FPS, speed, propulsion setpoint, travel state and target match runtime values. Missing data is reported as unavailable. |
| Regression | Existing viewer behavior/assets remain usable; game implementation does not unintentionally alter preview behavior. |

## Future prototype acceptance criteria
The following criteria are approved design targets, not currently implemented or verified. Add focused executable and visible checks when their implementation packages are authorized.

| Area | Future condition |
|---|---|
| Main weapon lead | One shared lead point is computed from valid enabled/ready front weapons and turrets only. Each mount accounts for muzzle position/orientation, cone/occlusion/readiness, projectile parameters and launch-time ship velocity. Average valid world intercept positions, not speeds. No valid mount means no valid lead. |
| Main weapon controls | HUD controls enable/disable individual main weapons; right mouse fires enabled ready front weapons and turrets. The displayed lead candidate set matches the authoritative firing-ready set. |
| Mouse aiming | Cursor can move across the full screen and the player manually places it on the lead point. No cursor auto-movement, auto-turn or shot correction. Flight steering, target selection and cursor aim do not block or duplicate one another. |
| Unguided rockets | A distinct lead reticle appears only with an eligible enabled mount; the projectile keeps its launch direction and never homes. Configurable default fire key is Space. |
| Guided missiles | Share target selection but use separate lock/acquisition and guidance. Lock behavior, range and post-launch rules must be separately approved before implementation; no acceptance result is implied yet. |
| NPC combat | NPCs call the same target/intercept and projectile/damage rules as the player. Difficulty/role may change reaction and decision quality, not hit physics. |
| Navigation/autopilot | Distance-only route planning supports multi-system gate/highway links, intermediate stops and flyable obstacle avoidance. Autopilot follows route legs and only requests authorized interactions. Player and NPC use the same boundaries. |
| NPC/background world | NPC identity/order/damage/cargo/route state survives active/background transitions. Time-based routes reconstruct plausibly; danger events are persistent/idempotent and never resolve abstractly during an observed real-time encounter. |
| Economy/orders | A staged trade/mining/order loop uses explicit cargo, stock and route data and persists consistently; no complete economy is implied. |
| Multiplayer readiness | Authoritative state and persistence boundaries are explicit; tests include evenly distributed and single-system hotspot workloads and report tick, network, CPU/memory and persistence measurements. Target at least 1,000 concurrent players without claiming that capacity until measured. |

## Test-data limits
Weapon cooldowns, projectile damage, shield/hull hit selection and ship capacities are implemented prototype behavior. Current weapon values (level 1, 12 shield/hull points per hit, zero energy units per shot) and Interceptor capacities (50 shield, 100 hull, 100 energy units, 50 abstract cargo units) are provisional test data, not evidence of balance. Test-world target values remain explicit test data. Record non-critical visual issues remaining after the third review round.
