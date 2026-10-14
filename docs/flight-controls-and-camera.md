# Flight Controls and Camera

This document defines required behavior and records the implemented flight controls and camera behavior.

## Coordinates and axes
The module data declares meters and forward `+Y`; the viewer uses Z-up. The game therefore uses Z-up: ship forward is local `+Y`, right is `+X`, up is `+Z`. Keep orientation as a normalized quaternion and apply yaw, pitch, and roll increments around the ship's current local axes. Positive yaw uses local `+Z`, positive pitch local `+X`, and positive roll local `+Y`. Do not derive ship roll from a projected world-up vector; that reference is singular when forward points along world Z.

## Input bindings

| Input | Effect |
|---|---|
| Hold left mouse and move | A virtual joystick with an invisible centered 0.3 aspect2d-radius boundary; moving right yaws right and moving up pitches up. Displacement is clamped; a softened response curve gives finer pitch/yaw control near center while retaining full rate at the boundary. On release, the marker glides to center in sync with ship leveling and camera follow. |
| W / S | Vertical strafe along local `+Z` / `-Z`. |
| A / D | Left / right strafe along local `-X` / `+X`. |
| Q / E | Roll left / right about local `-Y` / `+Y`; angular velocity eases out on release. |
| Num Lock | Toggle automatic pitch/roll recovery after left mouse release; the ship's horizontal world heading is preserved. |
| Mouse wheel up / down | Increase / decrease persistent forward-thrust setpoint by 5 percentage points. |
| T | Toggle travel-drive request; pressing again requests exit. |
| Hold right mouse | Continuous fire request for equipped weapons; cooldown and any implemented resource limits still apply. |

The ship moves forward along local `+Y` whenever propulsion is above zero. A/D and W/S provide independent RCS strafing on local X/Z; normalize combined strafe input so diagonals never exceed the configured strafe speed. The propulsion setpoint persists between wheel events and controls only the main forward drive. At zero, forward velocity is cleared immediately; intentional RCS strafing remains available, and no input holds position.

## Values and timing
- Propulsion setpoint is clamped to `[0, 100]%`; each wheel event changes it by 5 percentage points.
- Simulation updates use `dt`, not frame-based constants. Key-repeat must not multiply wheel increments.
- Initial tuning for the first playable implementation: maximum normal speed 80 m/s at 100%, maximum travel speed 320 m/s (4x), linear acceleration limit 40 m/s^2 normal and 80 m/s^2 in travel mode. These are proposed starting values, not measured repository data. Adjustments require documented acceptance tests and must preserve the control invariants.
- Mouse pitch/yaw uses a 1.3-power virtual-stick response curve and caps at 120 degrees/s at the 0.3 aspect2d joystick boundary, which has no visible rim. Q/E roll is time-based, eases toward a maximum 90 degrees/s, and eases out when released. Releasing the left mouse button smoothly levels pitch and roll against the world ecliptic while preserving the ship's actual horizontal world heading; near a vertical pole, the last stable heading is retained. The recovery time constant is configurable. Mouse-induced bank is capped at 18 degrees and returns as a relative local-roll offset, without measuring against world-up.
- With propulsion above zero, the ship continues toward its persistent forward-thrust target even when WASD is released. Setting propulsion to exactly 0 immediately clears main-drive velocity; neutral controls then hold position, while explicitly held RCS controls can still translate the ship.

These values are tuning parameters. They do not permit changing zero-propulsion behavior, bindings or synchronized UI state.

## Mouse capture and conflicts
Mouse motion steers only while the left button is held and no GUI window owns input. A joystick marker is drawn over `aspect2d` without a visible outer ring; its position is mathematically clamped to a 0.3-unit radius and pitch/yaw rates use a softened 1.3-power response curve. On Windows, the hidden physical cursor is confined and recentered each update; releasing the button smoothly returns the marker to the center using the same time constant as attitude recovery and camera follow.

Because left mouse also selects world objects, evaluate a click on release: movement below a small click threshold (initially 4 screen pixels) performs a raycast; movement beyond it is a flight-rotation gesture only. A GUI hit takes focus and does not rotate or fire. On focus loss, clear held input so keys cannot stick. Travel drive is a toggled state; the wheel does not change its state.

## Movement and travel drive
Compute forward velocity from the propulsion setpoint and local `+Y`. Independently compute RCS velocity from the normalized local `+/-X` and `+/-Z` inputs; combined RCS input never exceeds its configured speed. With neutral WASD, the ship continues forward when propulsion is above 0. At zero propulsion, immediately clear forward velocity; with no RCS input, hold position. Rotational input is unaffected.

T toggles one mode request. Travel drive may activate only when propulsion is above zero; otherwise it remains off and the UI shows that state. Entry and exit blend target speed and camera parameters smoothly. Disabling travel returns to the normal speed profile without resetting propulsion. Pressing T during a transition reverses the request; it must not start a competing second throttle.

Travel drive changes only speed limit/acceleration profile and camera effects. Weapon cooldowns and targeting continue unchanged. If later balancing disables weapons in travel mode, that must be a separate visible rule.

## Idle and boundaries
At propulsion 0 there is no continued main-drive translation or artificial minimum speed. Explicit RCS input still strafes; with all controls released the ship remains stationary. The camera still follows ship orientation. For the prototype, collisions use a simple documented response: stop at contact or remove velocity normal to the surface. The test area is bounded; leaving its volume stops the ship or returns it to a marked start point. Realistic multi-body or impulse physics is optional and out of scope.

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
- At propulsion 0, main-drive velocity is immediately zero; without RCS input, position remains unchanged in every mode.
- All three rotation axes remain controllable at propulsion 0.
- Simultaneous WASD input never exceeds the configured speed limit.
- Travel drive has one state, visibly reports transitions and does not compete with a second throttle.
- GUI input and mouse drag cannot cause duplicate selection/control.

## Runtime implementation and manual checks
`game/flight.py` owns the authoritative flight state, propulsion setpoint, travel request/blend, and movement integration. Mouse pitch/yaw rates use a 1.3-power response curve and cap at 120 degrees/s at the invisible joystick boundary; the boundary radius is 0.3 aspect2d units. Q/E roll eases toward a maximum 90 degrees/s. `game/runtime.py` translates Panda3D key, wheel, mouse, and focus state into one `FlightInput` per task update. While left mouse is held, the cursor is hidden and confined to the window, then recentered each update; Panda3D's `M_relative` mode has no effect on Windows. Losing focus clears held controls, releases capture, and resets the virtual stick. Reacquiring focus requires a fresh input press.

`game/follow_camera.py` reads the flight state only. It follows from a base distance of 20 m behind/6 m above in normal and idle flight, aims 5 m forward and 3 m above the ship origin, and blends to a 26 m base distance and 78-degree FOV in travel. Actual speed relative to the active speed limit adds up to 8 m of setback, eased with a 0.35-second time constant. A single shortest-path orientation interpolation with a 0.2-second time constant drives the camera position offset, look point and up direction in both normal and travel flight. The resulting offsets are applied to the ship's current world position each frame, so the speed-based setback is bounded and cannot accumulate into translation lag. Auto-level recovery does not alter camera follow timing. Camera up follows the smoothed ship orientation, avoiding a world-up look-at singularity when the ship points vertically; the ship remains below screen center.

Automated state checks: `python -m unittest discover -s tests -v`. Visible checks: run `python main.py`, increase throttle with the wheel and confirm forward motion continues without further wheel input, steer with the mouse inside the centered joystick boundary, strafe with A/D and W/S, roll with Q/E, and toggle travel with T. Verify that zero propulsion stops forward drive while intentional RCS strafing and rotation remain available, the invisible boundary still clamps the marker, releasing left mouse levels pitch and roll while retaining yaw, and alt-tabbing clears held inputs. Manual mouse/focus and camera-feel checks require a visible desktop session.
