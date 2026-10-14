# Flight Controls and Camera

This document defines required behavior. The repository currently contains only model-viewer camera/navigation controls; the ship controls described here are not implemented.

## Coordinates and axes
The module data declares meters and forward `+Y`; the viewer uses Z-up. The game therefore uses Z-up: ship forward is local `+Y`, right is `+X`, up is `+Z`. Compute angles in radians. Positive yaw rotates about local `+Z`, positive pitch about local `+X`, and positive roll about local `+Y`. Do not silently invert these conventions in the input curve.

## Input bindings

| Input | Effect |
|---|---|
| Hold left mouse and move horizontally | Ship yaw; moving right produces positive yaw about local `+Z`. |
| Hold left mouse and move vertically | Ship pitch; moving up produces positive pitch about local `+X`. |
| W / S | Forward / reverse component along local `+Y` / `-Y`. |
| A / D | Left / right strafe along local `-X` / `+X`. |
| Q / E | Roll left / right about local `-Y` / `+Y`. |
| Mouse wheel up / down | Increase / decrease propulsion setpoint by 5 percentage points. |
| T | Toggle travel-drive request; pressing again requests exit. |
| Hold right mouse | Continuous fire request for equipped weapons; cooldown and any implemented resource limits still apply. |

Normalize combined WASD maneuver vectors so diagonal input is not faster. WASD controls movement direction, not mouse aim. Rotation remains available without translation. Propulsion is a scalar for translational maneuvering; at zero, no input produces translation.

## Values and timing
- Propulsion setpoint is clamped to `[0, 100]%`; each wheel event changes it by 5 percentage points.
- Simulation updates use `dt`, not frame-based constants. Key-repeat must not multiply wheel increments.
- Initial tuning for the first playable implementation: maximum normal speed 80 m/s at 100%, maximum travel speed 320 m/s (4x), linear acceleration limit 40 m/s^2 normal and 80 m/s^2 in travel mode. These are proposed starting values, not measured repository data. Adjustments require documented acceptance tests and must preserve the control invariants.
- Rotation rate is bounded, initially at no more than 180 degrees/s per axis. Mouse delta uses a sensitivity value independent of `dt`; do not multiply it by `dt` again. Q/E roll is time-based.
- With maneuver keys released and propulsion above 0, velocity decays toward the current maneuver target in a controlled manner. Setting propulsion to exactly 0 immediately sets translational velocity to zero and holds the ship at its current position; no braking drift is permitted at zero. This deliberate arcade rule takes precedence over inertial realism.

These values are tuning parameters. They do not permit changing zero-propulsion behavior, bindings or synchronized UI state.

## Mouse capture and conflicts
Mouse motion steers only while the left button is held and no GUI window owns input. Capture/relative motion may recenter the cursor or use continuous normalized deltas; release ends capture and restores pointer interaction.

Because left mouse also selects world objects, evaluate a click on release: movement below a small click threshold (initially 4 screen pixels) performs a raycast; movement beyond it is a flight-rotation gesture only. A GUI hit takes focus and does not rotate or fire. On focus loss, clear held input so keys cannot stick. Travel drive is a toggled state; the wheel does not change its state.

## Movement and travel drive
Compute translational target velocity from propulsion setpoint, normalized WASD vector and mode, then apply the acceleration limit while propulsion is above 0. With neutral WASD there is no automatic forward flight, even at a nonzero setpoint. When the setpoint reaches exactly 0, immediately clear translational velocity and hold position regardless of WASD or travel mode. Rotational input is unaffected.

T toggles one mode request. Travel drive may activate only when propulsion is above zero; otherwise it remains off and the UI shows that state. Entry and exit blend target speed and camera parameters smoothly. Disabling travel returns to the normal speed profile without resetting propulsion. Pressing T during a transition reverses the request; it must not start a competing second throttle.

Travel drive changes only speed limit/acceleration profile and camera effects. Weapon cooldowns and targeting continue unchanged. If later balancing disables weapons in travel mode, that must be a separate visible rule.

## Idle and boundaries
At propulsion 0 there is no continued translation, artificial minimum speed or automatic forward motion. The camera still follows ship orientation. For the prototype, collisions use a simple documented response: stop at contact or remove velocity normal to the surface. The test area is bounded; leaving its volume stops the ship or returns it to a marked start point. Realistic multi-body or impulse physics is optional and out of scope.

## Camera states

### Normal flight
Follow from behind and slightly above. The look point is ahead of the ship, not a fixed world point. Follow rotation with bounded smoothing; never let the camera control ship orientation or roll uncontrollably on each turn. Initial distance is about 12 m, scalable by model radius; initial FOV is 65 degrees.

### Travel flight
Blend distance to about 18 m and FOV to 78 degrees. Subtle speed streaks or background parallax are optional, must fade out when travel is disabled and must not obscure targets. Blend camera mode with an approximately 0.35 s time constant.

### Idle
Keep translation stopped while following the ship's orientation. No automatic orbit, drift or forced forward look. Distance and FOV match normal flight.

## Transitions and abrupt turns
Follow camera pose with time-based smoothing; use the shortest quaternion path for rotation changes. A maximum lag of about 0.2 s prevents visible jitter without persistently delaying precise orientation. Interpolate distance, FOV and effects independently. Discard mouse delta on focus loss rather than applying accumulated motion on regain.

## Testable invariants
- At propulsion 0, translational velocity is immediately zero and position remains unchanged without external forces, in every mode.
- All three rotation axes remain controllable at propulsion 0.
- Simultaneous WASD input never exceeds the configured speed limit.
- Travel drive has one state, visibly reports transitions and does not compete with a second throttle.
- GUI input and mouse drag cannot cause duplicate selection/control.
