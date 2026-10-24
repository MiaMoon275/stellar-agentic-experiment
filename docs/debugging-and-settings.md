# Debugging and Settings

## Separation
Normal settings control usability and presentation. Debug tools expose technical state and do not change it without an explicit test action. Present debug tools in their separate window as defined in [Window Management](window-management.md).

## Minimum debug readouts
- FPS and actual frame time from runtime measurements.
- Actual flight speed (magnitude and optionally local components) and separate user speed-input target.
- In-game flight diagnostics are toggled with F11 and refresh their values once per second. They show target/actual speed, velocity, measured acceleration, ship position, travel blend, active braking and estimated remaining stop time, attitude/rotation, mouse/RCS/key inputs, and the active ship's handling profile.
- Travel drive: requested, active, entering or exiting. Do not report a key press as a confirmed state.
- Current target ID and display name, or “No target”.
- Optional active simulation rate/step duration if a fixed step is implemented.
- Toggles for world axes, grid, collision bounds and module anchor/slot axes.

Every number must come from actual runtime state. If a measurement/status source does not exist, show “unavailable”. Do not present an estimate as an exact simulation value.
The F11 overlay is read-only; opening or updating it must not change flight state.

## Runtime tracebacks
The runtime enables Python's `faulthandler` at startup and prints full tracebacks for errors handled by its entry point. Start it from a terminal to see the output. For fatal signals such as `SIGABRT`, `faulthandler` may print the active Python frames; it does not provide a native Panda3D C++ stack trace, and a native assertion may terminate without passing through Python's exception handler.

## Normal settings
Keep the initial set small and safe: mouse sensitivity, HUD scale, and audio volume only if audio exists. Bound sensitivity and UI scale and apply them immediately. Do not show audio options before audio is implemented.

The root `userconfig.json` is the editable controls/settings file. It configures whether mouse-release horizon recovery starts enabled, the key that toggles recovery at runtime (`num_lock` by default), the travel toggle (`t`) and emergency stop (`c`). It also stores joystick opacity from 0.0 to 1.0 and visual scale from 0.5 to 2.0. Joystick scale affects only the indicator presentation; mouse input normalization and maximum turn rate remain unchanged. Startup display options are `resolution_width` (640-7680), `resolution_height` (360-4320), `window_mode` (`fullscreen`, `windowed` or `borderless`), independent `ui_scale`/`text_scale` values (0.5-2.0), and HUD `panel_opacity` (0.0-1.0). `nebula_enabled` enables or disables the bounded raymarched field cloud and defaults to `true`. Invalid or missing values use defaults; display settings are applied before Panda3D creates the window.

`highway_path_lines_enabled` is a boolean in the existing `userconfig.json`, default `false`. It hides yellow Highway debug centerlines in the game without affecting gates, route calculation or traversal; missing/invalid values use the default. The Map Editor has an independent session-local View toggle, initially on for route authoring; it does not overwrite this runtime preference. Do not introduce or rename a file to `user-settings.json`. See [P38.3](implementation-plan.md#p383---map-editor-transform-gizmos-and-debug-visibility) for implementation evidence and the remaining visual acceptance.

The root `video_settings.json` controls VSync and field presentation. Set `vsync` to `true` to enable Panda3D's `sync-video`; it defaults to `false` when the file or value is missing or invalid. `field_visibility_distance` sets the maximum camera distance in meters at which generated field objects are presented (250-100000; default 5000). `field_lod_enabled` enables a low-polygon distant representation (default `true`); when enabled, field objects switch to it at 35% of the configured visibility distance. Disabling LOD keeps the full model visible until it is culled at the configured distance. Missing or invalid values use these defaults. All video settings are applied/read before the graphics window is created.

## Test parameters
Tests may adjust normal/travel speed or collision visualization if values are validated, show units and can be reset to documented defaults. Changing a parameter is an explicit debug action; it must not take effect each frame or merely by opening the window. Initial movement values are in [Flight Controls and Camera](flight-controls-and-camera.md).

`Reset defaults` restores all editable debug parameters to named initial values and refreshes the display. It does not erase game state or modify resources.

## Acceptance criteria
- F11 toggles the read-only flight overlay; values refresh once per second, with speed input, target speed and actual speed shown separately.
- FPS, acceleration, braking, ship profile, travel state and target reflect runtime values.
- Travel readout distinguishes off, transition and active.
- Axes, grid, collision bounds and module anchors toggle independently.
- Invalid test values are rejected or clamped to allowed bounds.
- Reset restores the exact documented initial values; normal operation remains unchanged unless an explicit debug action is used.
