# Flight Controls and Camera

This document records implemented flight controls, including P18 full-screen mouse aim. Broader behaviors that remain future work are labelled separately.

## Coordinates and axes
The module data declares meters and forward `+Y`; the viewer uses Z-up. The game therefore uses Z-up: ship forward is local `+Y`, right is `+X`, up is `+Z`. Keep orientation as a normalized quaternion and apply yaw, pitch, and roll increments around the ship's current local axes. Positive yaw uses local `+Z`, positive pitch local `+X`, and positive roll local `+Y`. Do not derive ship roll from a projected world-up vector; that reference is singular when forward points along world Z.

## Input bindings

| Input | Effect |
|---|---|
| Hold left mouse and drag | After movement exceeds 4 px, the player reticle follows the absolute pointer across the viewport. Its normalized offset from viewport center controls yaw and pitch, reaching full turn rate at the viewport edges. A short click does not steer. |
| W / S | Vertical strafe along local `+Z` / `-Z`. |
| A / D | Left / right strafe along local `-X` / `+X`. |
| Q / E | Roll left / right about local `-Y` / `+Y`; angular velocity eases out on release. |
| Num Lock | Toggle automatic pitch/roll recovery after left mouse release; the ship's horizontal world heading is preserved. |
| Mouse wheel up / down | Increase / decrease the persistent speed input by 5 percentage points; actual speed follows according to the ship profile. |
| T | Toggle travel-drive request using `travel_toggle_key` from `userconfig.json`; pressing again requests exit. |
| C | Immediately set the speed input to 0 and smoothly brake current translation using the ship's emergency-stop setting. |
| Hold right mouse | Continuous fire request for equipped weapons; cooldown and any implemented resource limits still apply. |

The ship moves forward along local `+Y` toward its user-selected speed input. The input is a target, not the current ship speed: `speed_input_percent` is controlled by the wheel, while `forward_speed` and `velocity` report actual movement as the ship accelerates or decelerates. A/D and W/S provide independent RCS strafing on local X/Z; normalize combined strafe input so diagonals never exceed the configured strafe speed. C immediately sets the target to zero and brakes the full current translation smoothly. At rest with a zero target, no movement is added unless RCS input is applied.

## Values and timing
- User speed input is clamped to `[0, 100]%`; each wheel event changes it by 5 percentage points. Actual speed is independent and approaches the target using the active ship profile's acceleration/deceleration.
- Simulation updates use `dt`, not frame-based constants. Key-repeat must not multiply wheel increments.
- Flight tuning belongs to the ship's asset-local `.ship.json` profile: maximum normal/travel speed, acceleration, deceleration, RCS response and emergency-stop time. The Interceptor starts at 80 m/s normal and 320 m/s travel speed, accelerates at 40/80 m/s^2 and stops from maximum speed in about 1 second when C is pressed. These are ship tuning values, not universal constants.
- Mouse pitch/yaw uses a 1.3-power response curve on each normalized screen axis and caps at 120 degrees/s at the viewport edge. Q/E roll is time-based, eases toward a maximum 90 degrees/s, and eases out when released. Releasing a steering drag smoothly levels pitch and roll against the world ecliptic while preserving the ship's actual horizontal world heading; near a vertical pole, the last stable heading is retained. The recovery time constant is configurable. Mouse-induced bank is capped at 18 degrees and returns as a relative local-roll offset, without measuring against world-up.
- With speed input above zero, the ship continues toward its persistent target even when WASD is released. Setting the input to 0 removes the target immediately but lets actual velocity decay according to ship handling. Once stopped, neutral controls hold position, while explicitly held RCS controls can translate the ship.

These are current tuning parameters. Full-screen mouse aim changes only the mouse input mapping; it does not change zero-propulsion behavior, compatible flight axes, ship-profile movement, or synchronized UI state.

## Full-screen mouse aim
The player reticle follows the absolute pointer across the viewport. The OS cursor is hidden and is neither captured, confined nor recentered; the player reticle is the only visible cursor target. While left is held, movement over 4 px switches from click-pending to steering. Each normalized pointer axis is the current offset from viewport center, clamped independently to `[-1, 1]`; right yaws right and up pitches up. The existing 1.3-power response curve and 120 degrees/s cap keep the response soft near center and time-based through `dt`.

On release, movement of at most 4 px selects the object under the release position; larger movement steers only and does not raycast. The same current pointer position drives the player reticle, camera aim ray and weapon direction. Selection and lead presentation never change that ray, move the cursor or rotate the ship. The lead remains a distinct sprite for manual cursor placement. GUI-owned input and focus loss suppress controls; focus regain clears held state and applies no accumulated pointer motion.

This control preserves Z-up, local `+Y` forward, quaternion rotations, time-based movement, zero-speed behavior and ship-profile propulsion. See [Targeting and Interaction](targeting-and-interaction.md) for weapon lead eligibility and firing responsibilities.

## Highway traversal (player slice implemented)
On the starting-map Highway, the player ship enters within the gate asset's `capture_radius` while mouse-look is inactive and only when its forward axis is within 45 degrees of the local route tangent at the projected entry point. The check uses the curve tangent, including on steep bends, not the gate's forward axis. Entry projects onto the nearest route point without teleporting and preserves the velocity component along the route tangent. The route is virtually extended along its endpoint tangents for capture projection; this does not alter the sampled route. It lets a ship just before the first sample approach the route smoothly instead of snapping to that sample. Below highway `max_speed`, the current speed is preserved and accelerates at the map highway's configured rate; above it, speed decreases linearly to `max_speed` over 3 seconds. The latter is the selected deterministic time-based overspeed profile. The shared controller removes lateral displacement and velocity and aligns orientation to the route's rotation-minimizing frame, including gate roll, over exactly 3 seconds. Mouse-look becoming active exits from the current route point; this is a mouse-look state transition, not a click event. The existing activation threshold of movement beyond 4 pixels applies. Switching mouse-look off again while within `capture_radius` immediately re-enters; no leave/re-enter cycle is required.

On manual exit, forced ejection or end-gate arrival, the ship continues along the current route tangent and normal flight controls resume on the next simulation frame. If its speed is above the active ship maximum, reduce it using the ship's configured `emergency_stop_seconds` deceleration profile, stopping the correction at that maximum rather than at zero. Do not accelerate it if it is already at or below the limit. Speed correction does not lock steering or other flight input.

This highway-mode rule is separate from the ordinary click-versus-drag mapping above, which remains unchanged outside the route corridor. `game/highway_traversal.py` is renderer-independent so NPC movement can later consume the same route contract, but only player runtime integration exists. Manual exit and forced ejection return control immediately. Overspeed is reduced to the active ship maximum with the same constant deceleration scale as the ship's `emergency_stop_seconds`, while lower speed is not raised. A damaged gate ejects one ship-collision radius past the preceding fully repaired gate, capped at half the distance to the next gate. If no preceding gate is fully repaired, the deterministic fallback places the ship one collision radius before the route's first sample along the reverse tangent. Re-entry is blocked until the same gate is repaired (then only locally) or a downstream full-hull gate is reached.

## Movement and travel drive
Compute forward velocity toward the user speed input along local `+Y`. Independently compute RCS velocity from the normalized local `+/-X` and `+/-Z` inputs; combined RCS input never exceeds its ship-configured speed. With neutral WASD, the ship continues toward its selected speed while the input is above 0. Setting the input to 0 does not erase actual velocity: ordinary reductions decelerate according to the ship profile, and C applies the profile's emergency-stop deceleration to current translation. Rotation remains available during braking.

T toggles one mode request. Travel drive may activate only when propulsion is above zero; otherwise it remains off and the UI shows that state. Entry and exit blend target speed and camera parameters smoothly. Disabling travel returns to the normal speed profile without resetting propulsion. Pressing T during a transition reverses the request; it must not start a competing second throttle.

Travel drive changes only speed limit/acceleration profile and camera effects. Weapon cooldowns and targeting continue unchanged. If later balancing disables weapons in travel mode, that must be a separate visible rule.

## Idle and boundaries
At speed input 0, no new forward drive is added; existing translation decelerates according to the ship profile. After stopping, the ship remains still without RCS input; explicit RCS input can move it again. The camera still follows ship orientation. The active `sol` map has no flight bounds or test-world obstacle collisions. Standalone test-world constraint checks retain their documented stop-at-contact and boundary-clamp behavior. Realistic multi-body or impulse physics is optional and out of scope.

## Camera states

### Normal flight
Follow from behind and slightly above. The look point is ahead of the ship, not a fixed world point. Follow rotation with bounded smoothing; never let the camera control ship orientation or roll uncontrollably on each turn. Base distance is about 20 m and increases smoothly by up to 8 m with actual speed relative to the active speed limit; initial FOV is 65 degrees.

### Travel flight
Blend base distance to about 26 m and FOV to 78 degrees; speed adds the same smoothly capped 0-8 m setback used in normal flight. Subtle speed streaks or background parallax are optional, must fade out when travel is disabled and must not obscure targets. Blend camera mode with an approximately 0.35 s time constant.

### Idle
Keep translation stopped while following the ship's orientation. No automatic orbit, drift or forced forward look. Distance and FOV match normal flight.

## Transitions and abrupt turns
Follow camera pose with time-based smoothing; use the shortest quaternion path for rotation changes. A maximum lag of about 0.2 s prevents visible jitter without persistently delaying precise orientation. Interpolate distance, FOV and effects independently. Discard mouse delta on focus loss rather than applying accumulated motion on regain.

## Testable invariants
- At speed input 0, the target is immediately zero; actual velocity decelerates smoothly and emergency stop completes within the ship profile's configured time. Once stopped, position remains unchanged without RCS input.
- All three rotation axes remain controllable at speed input 0 and during emergency braking.
- Simultaneous WASD input never exceeds the configured speed limit.
- Travel drive has one state, visibly reports transitions and does not compete with a second throttle.
- GUI input and mouse drag cannot cause duplicate selection/control.

## Runtime implementation and manual checks
`game/flight.py` owns the authoritative flight state, user speed input, actual velocity, travel request/blend, and movement integration. The asset-local ship profile supplies speed, acceleration, deceleration, strafe and emergency-stop tuning. `userconfig.json` supplies the travel-toggle and emergency-stop key bindings (`T` and `C` by default). Mouse pitch/yaw uses normalized absolute screen coordinates, a 1.3-power response curve and a 120 degrees/s cap. Q/E roll eases toward a maximum 90 degrees/s. `game/runtime.py` translates Panda3D key, wheel, pointer and focus state into one `FlightInput` per task update. The pointer stays in absolute mode without confinement or recentering; the OS cursor is hidden while the player reticle tracks it. Losing focus clears held controls. Reacquiring focus requires a fresh input press.

`game/follow_camera.py` reads the flight state only. It follows from a base distance of 20 m behind/6 m above in normal and idle flight, aims 5 m forward and 3 m above the ship origin, and blends to a 26 m base distance and 78-degree FOV in travel. Actual speed relative to the active speed limit adds up to 8 m of setback, eased with a 0.35-second time constant. A single shortest-path orientation interpolation with a 0.2-second time constant drives the camera position offset, look point and up direction in both normal and travel flight. The resulting offsets are applied to the ship's current world position each frame, so the speed-based setback is bounded and cannot accumulate into translation lag. Auto-level recovery does not alter camera follow timing. Camera up follows the smoothed ship orientation, avoiding a world-up look-at singularity when the ship points vertically; the ship remains below screen center.

Automated checks: `python -B -m unittest discover -s tests -v` and `python -B main.py --validate`. Visible desktop checks must confirm full-viewport pointer reach, hidden OS cursor/player-reticle alignment, drag steering, click selection, right-button fire, focus loss/regain and manual placement on a separately visible lead. Headless checks do not count as visual acceptance.
