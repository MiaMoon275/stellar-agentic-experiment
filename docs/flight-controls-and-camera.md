# Flight Controls and Camera

This document records implemented flight controls and the approved future mouse-aiming direction. Where a current behavior conflicts with that target, it is explicitly labelled as the current prototype implementation until a later, separately tested flight-control change replaces it.

## Coordinates and axes
The module data declares meters and forward `+Y`; the viewer uses Z-up. The game therefore uses Z-up: ship forward is local `+Y`, right is `+X`, up is `+Z`. Keep orientation as a normalized quaternion and apply yaw, pitch, and roll increments around the ship's current local axes. Positive yaw uses local `+Z`, positive pitch local `+X`, and positive roll local `+Y`. Do not derive ship roll from a projected world-up vector; that reference is singular when forward points along world Z.

## Input bindings

| Input | Effect |
|---|---|
| Hold left mouse and move (current prototype) | A virtual joystick with an invisible centered 0.3 aspect2d-radius boundary; moving right yaws right and moving up pitches up. Displacement is clamped; a softened response curve gives finer pitch/yaw control near center while retaining full rate at the boundary. On release, the marker glides to center in sync with ship leveling and camera follow. This is not the approved final mouse-aim design. |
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
- Mouse pitch/yaw uses a 1.3-power virtual-stick response curve and caps at 120 degrees/s at the 0.3 aspect2d joystick boundary, which has no visible rim. Q/E roll is time-based, eases toward a maximum 90 degrees/s, and eases out when released. Releasing the left mouse button smoothly levels pitch and roll against the world ecliptic while preserving the ship's actual horizontal world heading; near a vertical pole, the last stable heading is retained. The recovery time constant is configurable. Mouse-induced bank is capped at 18 degrees and returns as a relative local-roll offset, without measuring against world-up.
- With speed input above zero, the ship continues toward its persistent target even when WASD is released. Setting the input to 0 removes the target immediately but lets actual velocity decay according to ship handling. Once stopped, neutral controls hold position, while explicitly held RCS controls can translate the ship.

These are current tuning parameters. The approved mouse-aim redesign may replace the virtual-stick mapping, but does not by itself authorize changes to zero-propulsion behavior, the compatible flight axes, ship-profile movement, or synchronized UI state.

## Current mouse capture and click behavior
Mouse motion steers only while the left button is held and no GUI window owns input. A joystick marker is drawn over `aspect2d` without a visible outer ring; its position is mathematically clamped to a 0.3-unit radius and pitch/yaw rates use a softened 1.3-power response curve. On Windows, the hidden physical cursor is confined and recentered each update; releasing the button smoothly returns the marker to the center using the same time constant as attitude recovery and camera follow.

Because left mouse also selects world objects, evaluate a click on release: movement below a small click threshold (initially 4 screen pixels) performs a raycast; movement beyond it is a flight-rotation gesture only. A GUI hit takes focus and does not rotate or fire. On focus loss, clear held input so keys cannot stick. Travel drive is a toggled state; the wheel does not change its state.

## Approved future mouse aiming
The target feel is inspired by Microsoft Freelancer without using its protected artwork, audio, game content or program code. The player moves the mouse cursor over the full screen as the flight-direction reference and manually places it on the displayed weapon lead point. The cursor is never moved automatically to the lead point, and the lead aid does not steer the ship or correct a shot.

Do not constrain this control to the current 0.3-unit virtual-joystick circle. Mouse location/deviation controls desired ship direction and turn response, while the existing maximum-turn-rate principle can remain. Preserve the ship's Z-up, local `+Y` forward orientation, time-based movement, quaternion rotations, zero-speed behavior, and current ship-profile propulsion unless separately reviewed. Aim calculation and flight steering remain distinct internally but must compose into a coherent cursor/crosshair presentation without multiple competing visible cursors.

The precise cursor reference mapping, response curve, whether turn rate depends on cursor displacement or angular error, dead zone, and whether left-button hold remains necessary are not specified by the approved design. Determine them by examining the current input adapter and validating a focused control prototype; do not invent a new small joystick boundary. Left-click target selection must continue to work without accidental steering or firing. Any temporary development cursor/diagnostic is removable or disableable in the final presentation.

The current capture/recenter behavior and 0.3-unit stick remain facts about the existing runtime only. They must not be presented as the target design. See [Targeting and Interaction](targeting-and-interaction.md) for main-weapon lead, rocket crosshairs and firing responsibilities.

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
`game/flight.py` owns the authoritative flight state, user speed input, actual velocity, travel request/blend, and movement integration. The asset-local ship profile supplies speed, acceleration, deceleration, strafe and emergency-stop tuning. `userconfig.json` supplies the travel-toggle and emergency-stop key bindings (`T` and `C` by default). Mouse pitch/yaw rates use a 1.3-power response curve and cap at 120 degrees/s at the invisible joystick boundary; the boundary radius is 0.3 aspect2d units. Q/E roll eases toward a maximum 90 degrees/s. `game/runtime.py` translates Panda3D key, wheel, mouse, and focus state into one `FlightInput` per task update. While left mouse is held, the cursor is hidden and confined to the window, then recentered each update; Panda3D's `M_relative` mode has no effect on Windows. Losing focus clears held controls, releases capture, and resets the virtual stick. Reacquiring focus requires a fresh input press.

`game/follow_camera.py` reads the flight state only. It follows from a base distance of 20 m behind/6 m above in normal and idle flight, aims 5 m forward and 3 m above the ship origin, and blends to a 26 m base distance and 78-degree FOV in travel. Actual speed relative to the active speed limit adds up to 8 m of setback, eased with a 0.35-second time constant. A single shortest-path orientation interpolation with a 0.2-second time constant drives the camera position offset, look point and up direction in both normal and travel flight. The resulting offsets are applied to the ship's current world position each frame, so the speed-based setback is bounded and cannot accumulate into translation lag. Auto-level recovery does not alter camera follow timing. Camera up follows the smoothed ship orientation, avoiding a world-up look-at singularity when the ship points vertically; the ship remains below screen center.

Automated state checks: `python -m unittest discover -s tests -v`. Existing visible checks: run `python main.py`, increase speed with the wheel, use the current captured virtual stick, strafe with A/D and W/S, roll with Q/E, toggle travel with T and press C at speed. Verify C zeros the target immediately but brakes smoothly to rest within the active ship profile's stop time, rotation remains available during braking, and alt-tabbing clears held inputs. A future mouse-aim acceptance check must verify full-screen cursor reach, steering response, manual cursor placement on the computed lead point, weapon firing through the actual cursor ray and continued target selection without input conflict. The existing mouse/focus behavior is not evidence that this future requirement is implemented.
