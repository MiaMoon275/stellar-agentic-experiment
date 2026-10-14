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
| Mouse control | Left-button drag controls pitch/yaw with the specified axes and signs; a click selects exactly one object. GUI interaction does not rotate the ship. |
| WASD/QE | WASD moves along local axes, combined input remains normalized, Q/E rotates about the longitudinal axis. At 100%, normal speed does not exceed its configured limit. |
| Travel drive | T changes the visible state; speed does not exceed the initial 320 m/s target. Entry/exit is smooth, pressing T mid-transition reverses the request, and propulsion setpoint is preserved. |
| Continuous fire | Holding right mouse produces repeated fire requests; cooldown limits frequency. GUI focus blocks fire. Implemented ammunition/energy limits are respected; absent resource simulation is not represented as a real reserve. |
| Target selection | 3D click and list selection set the same target ID and update marker/HUD. Empty space clears selection; overlapping hits select the nearest interactive target. |
| Object list | `All`, `Enemies` and `Stationary` show exactly the corresponding categories; filter changes do not change the current target ID. |
| Status displays | Own shield and hull bars read separate status values and update after a status change. Unknown is distinguishable from zero. Target status always follows the current target ID. |
| Windows | Settings and Debug Tools open, close, focus, move, dock and undock at four screen edges. Every title bar remains reachable after resize. |
| Window/game input | GUI dragging/clicking causes no ship rotation, firing or 3D selection; focus loss clears held input. |
| Window sizes | HUD is usable without overlapping text at 16:9, 4:3 and narrow window sizes; long names are safely truncated or wrapped. |
| Debug | FPS, speed, propulsion setpoint, travel state and target match runtime values. Missing data is reported as unavailable. |
| Regression | Existing viewer behavior/assets remain usable; game implementation does not unintentionally alter preview behavior. |

## Test-data limits
Shield/hull changes, damage values and weapon cooldowns are not existing features or asset values. Implement only minimal, explicitly labeled prototype/test rules and tests; do not present them as existing balance. Record non-critical visual issues remaining after the third review round.
