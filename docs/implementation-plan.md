# Implementation Plan

Packages follow verified assets and system dependencies. Integrate them sequentially; do not parallelize work that changes the same runtime/UI files. The documentation index is in [README](README.md). Allow at most three review/fix rounds per package, as defined by [Quality and Acceptance](quality-and-acceptance.md).

## P1 - Runtime and resource foundation
- **Status:** Implemented for the initial runtime slice. `main.py` starts the Panda3D window from a stable project root; `requirements.txt` pins Panda3D 1.10.16; model load errors retain resource context. Run `python <absolute-path-to-repository>/main.py --validate` for the headless resource/scene check.
- **Goal:** Establish a reproducible Panda3D game runtime and asset paths.
- **Prerequisites:** Repository and viewer reviewed; Panda3D 1.10.16 is installed in the active environment but not pinned.
- **Systems:** Startup, dependency declaration, resource resolution, logging.
- **Deliverables:** Declared/pinnable dependency, documented launch command, basic window and resource-aware load errors.
- **Acceptance:** A clean launch outside the repository working directory resolves assets; application closes cleanly.
- **Dependencies:** None.
- **Definition of done:** Version choice documented, project manifest and startup instructions exist; no game systems are assumed.

## P2 - Model pipeline and ship assembly
- **Status:** Implemented for the fixed initial loadout. The runtime OBJ pipeline uses the verified bundled asset subset, follows each MTL `map_Kd`, and assembles all five modules using the existing `game/ship_assembly.py` descriptors. Automated transform/resource checks are available through `--validate`.
- **Goal:** Render hull and complete five-module loadout correctly.
- **Prerequisites:** P1; OBJ/texture pipeline selected and tested.
- **Systems:** Asset loader, ship node hierarchy, JSON validation.
- **Deliverables:** `Interceptor-Mk1` with 2 Blasters, 1 Sentinel and 2 Boosters, each exactly once on its defined anchor.
- **Acceptance:** Slot positions/orientations within 0.01 m/1 degree; repeated scene construction creates no duplicates; missing/invalid assets produce precise errors.
- **Dependencies:** P1.
- **Definition of done:** All five anchors checked visually/automatically, textures visible and resource mapping documented.

## P3 - Test world and collisions
- **Status:** The deterministic test-world builder and independent flight-constraint tests remain available for isolated checks. Startup loads the empty `sol` map and does not add test objects, test-world bounds or test-world collisions.
- **Goal:** Build a fixed spatial test environment.
- **Prerequisites:** P2.
- **Systems:** World setup, test objects, collision, bounds, debug axes.
- **Deliverables:** Grid, scale cubes, station, gate, enemy, neutral objects and repeatable start positions.
- **Acceptance:** Repeated starts produce identical IDs/positions; automated checks cover swept obstacle contact and world-boundary clamping.
- **Dependencies:** P2.
- **Definition of done:** The world supports repeatable visual, close-range collision and boundary tests without random placement; interactive targeting remains a later package.

## P4 - Flight controller and propulsion
- **Status:** Implemented in `game/flight.py` and integrated into the existing Panda task in `game/runtime.py`. User speed input is distinct from actual velocity; `T`/`C` are configurable, and ship-specific speed/handling values load from each asset's `.ship.json`. Deterministic checks cover smooth emergency braking, input normalization, bounds, profile loading and travel transitions. Visible mouse/focus checks remain manual.
- **Goal:** Implement time-based arcade movement, rotation, throttle and travel-drive switching.
- **Prerequisites:** P2 and P3.
- **Systems:** Input adapter, flight state, movement simulation.
- **Deliverables:** Mouse, WASD, Q/E, wheel, configurable T and C behavior, distinct speed target/actual velocity, and asset-defined ship handling from [Flight Controls and Camera](flight-controls-and-camera.md).
- **Acceptance:** Zero speed input decelerates smoothly according to the ship profile and permits rotation; emergency stop reaches rest within its configured time; limits and travel transitions meet measured criteria.
- **Dependencies:** P1-P3.
- **Definition of done:** Input respects focus, uses `dt`/fixed steps and is repeatable; zero-state regression test passes.

## P5 - Follow camera
- **Status:** Implemented in `game/follow_camera.py`; normal, idle and travel poses are driven from flight state without changing ship movement. Visible camera-feel checks remain manual.
- **Goal:** Integrate normal, travel and idle camera behavior.
- **Prerequisites:** P4 provides authoritative pose and mode.
- **Systems:** Camera controller, FOV/distance, optional effects.
- **Deliverables:** Stable follow camera and smooth mode transitions without artificial idle translation.
- **Acceptance:** Camera follows abrupt turns without uncontrolled roll; travel effects blend in/out; idle stays with ship.
- **Dependencies:** P4.
- **Definition of done:** All three states and transitions tested in the world; camera does not alter flight values.

## P6 - Weapons and world target selection
- **Status:** Implemented `TargetManager` with unique instance IDs separate from reusable asset IDs, camera-lens click rays, a reticle driven by the firing screen coordinate, per-muzzle convergence on one camera-ray world point, per-anchor cooldown/cone checks, actual own-ship triangle occlusion, range/lifetime-limited projectiles and shield/hull damage. HUD and object-list presentation remain later work.
- **Goal:** Add right-button continuous fire and one target ID.
- **Prerequisites:** P3 and P4.
- **Systems:** Weapon cooldown, projectile/test effect, object registry, raycast and target marker.
- **Deliverables:** Repeated fire requests limited by cooldown; interactive test objects selectable in the world.
- **Acceptance:** Fire is independent of target ID; mouse clicks select nearest interactive object; per-mount cone, cooldown and own-geometry checks gate shots independently; projectiles hit once and expire by range/lifetime.
- **Dependencies:** P3-P4.
- **Definition of done:** Object IDs, selection, damage and weapon simulation have separate owners; selection never directs or starts fire.

## P7 - HUD and status state
- **Status:** A compact player/selected-target status prototype is implemented with DirectGUI, the new Kenney font, nine-sliced panel art, and segmented red hull/blue shield bars. It displays live player damage values and the selected target with explicit unavailable placeholders. The prototype slice closed as accepted at formal review 3/3; its automated checks and normal runtime construction passed, but a manual desktop rendering review remains outstanding. This is not completion of P7; the six-region layout and resize/focus acceptance remain outstanding.
- **Goal:** Implement the screen layout and target/ship status with DirectGUI.
- **Prerequisites:** P6 provides target ID; ship status model is defined.
- **Systems:** HUD, ship status/test values, input focus.
- **Deliverables:** All six HUD regions, placeholders and status bars.
- **Acceptance:** No overlap at 16:9/4:3/narrow sizes; unknown values are not presented as measurements; target selection stays synchronized.
- **Dependencies:** P4 and P6.
- **Definition of done:** UI reads rather than owns state; resize and focus tests pass.

## P8 - Object list and filters
- **Goal:** Add interactive table list with three categories and shared target selection.
- **Prerequisites:** P6 and P7.
- **Systems:** Object registry, list, filters and target commands.
- **Deliverables:** `All`, `Enemies`, `Stationary`, scrolling and row selection.
- **Acceptance:** Filter rows match categories; selection uses same ID as world click; filtering does not change target.
- **Dependencies:** P6-P7.
- **Definition of done:** Removed objects and empty filter states display correctly.

## P9 - Windows, settings and debug
- **Goal:** Integrate movable/dockable Settings and Debug windows.
- **Prerequisites:** P7 and P8; window rules in [Window Management](window-management.md).
- **Systems:** DirectGUI window base, focus/Z-order, settings and debug readouts.
- **Deliverables:** Two windows, safe settings, technical readouts and debug toggles.
- **Acceptance:** Drag/dock/focus/resize work; debug values come from runtime; reset restores defined defaults.
- **Dependencies:** P7-P8.
- **Definition of done:** GUI input cannot trigger flight/fire; debug changes are explicit and bounded.

## P10 - End-to-end acceptance
- **Goal:** Verify quality and protect existing viewer resources.
- **Prerequisites:** P1-P9.
- **Systems:** Entire application, documentation, startup/acceptance workflow.
- **Deliverables:** Repeatable test run and documented remaining non-critical issues.
- **Acceptance:** Execute all criteria in [Quality and Acceptance](quality-and-acceptance.md); no critical runtime errors.
- **Dependencies:** P1-P9.
- **Definition of done:** No package exceeds three review/fix rounds; criteria status and known limitations are recorded.

## P11 - Reticle aiming and throttle-shaped exhaust
- **Status:** Implementation, all 78 automated tests and headless project validation pass; visible desktop review remains pending. Formal review rounds: 0.
- **Goal:** Make the visible weapon reticle define a shared world aim point for every mounted weapon, and add a profile-driven, throttle-responsive exhaust volume without changing authoritative flight or hit rules.
- **Owner:** Current task owner; one implementation owner for the runtime and effect assets.
- **Relevant documents:** [Targeting and Interaction](targeting-and-interaction.md), [Asset Systems](asset-system.md), [Quality and Acceptance](quality-and-acceptance.md), [Architecture](architecture.md).
- **Affected systems/files:** `game/runtime.py`, `game/weapons.py`, `game/engine_effects.py`, `game/asset_loader.py`, `game/vfx.py`, the affected weapon/engine tests and their JSON/documentation profiles.
- **Dependencies:** P4 flight/camera, P6 weapon/projectile simulation, existing module anchors and the current JSON asset loader.
- **Acceptance criteria:** The reticle uses the same screen coordinate as the firing ray; each muzzle aims at the common ray hit point or stable 1000 m fallback; projectile collision, range, cooldown, cone and confirmed damage remain authoritative; the optional engine plume is aligned to its module, varies smoothly with commanded throttle, stops births at zero and preserves old profiles without the optional field.
- **Planned tests:** Focused weapon, engine-effect, runtime-VFX and loader tests; `python -B -m unittest discover -s tests -v`; `python -B main.py --validate`; visible desktop checks of reticle alignment, plume scaling, rotation and module cleanup.
- **Definition of done:** Automated checks and headless validation pass, visible behavior is reviewed, docs state any remaining unsupported effect families, and the package is closed by review round 3 at the latest. This package does not claim beam, kinetic, rocket, shield-surface or explosion gameplay absent authoritative events and corresponding schemas.

## P12 - Content root and empty starting map
- **Status:** Implemented. Project models, sounds and textures are under `content/`; startup loads `assets/sols/sol/map.json` and renders its `content/textures/skyboxes/purple-glow.png` skybox.
- **Goal:** Start the player in an empty, unbounded map at galaxy position `(0, 0)`.
- **Systems:** Map asset loading, startup scene construction, resource paths and skybox rendering.
- **Acceptance:** All map content lists are empty; the map is unowned; the player ship and gameplay systems remain; startup adds no test-world collisions or bounds; map and skybox paths are validated.
- **Verification:** Focused asset-loader and runtime integration checks, full unittest discovery and `python -B main.py --validate`.
- **Definition of done:** The map asset is loaded rather than duplicated in runtime constants, skybox rendering follows the JSON resource, project-owned resource references use `content/`, and test-world construction remains separate.

## P13 - Display configuration and responsive status HUD
- **Status:** Implemented; automated tests and out-of-repository headless validation pass. Startup resolution and window mode are applied before `ShowBase`; the HUD receives independent UI/text scales, reflows within the viewport, fits glyphs at narrow aspects, uses a screwless panel and overlaps bar segments by one physical pixel. Formal review round 1's narrow-text finding was corrected and accepted in round 2 (counter 2/3). Visible desktop inspection remains outstanding.
- **Goal:** Make startup display settings configurable and keep the existing player/target status prototype legible and on-screen across viewport sizes.
- **Owner:** Panda3D Architecture & Integration Engineer.
- **Relevant documents:** [Debugging and Settings](debugging-and-settings.md), [HUD and GUI](hud-and-gui.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** `userconfig.json`, `game/user_config.py`, `game/runtime.py`, `game/hud.py`, `tests/test_user_config.py`, `tests/test_hud.py`.
- **Acceptance:** Resolution and `fullscreen`/`windowed`/`borderless` mode are validated and applied before window creation; UI and text scales are independently configurable; status panels remain within viewport bounds; red hull and blue shield retain their colors; no visible segment gap is introduced; screwless panel art is loaded; headless validation remains available.
- **Verification:** `python -B -m unittest discover -s tests -v` and `python -B main.py --validate`; automated layout cases cover 16:9, 16:10, 4:3 and narrow aspect ratios at several UI scales.
- **Definition of done:** Automated checks pass, the actual commands/results and any unverified visual checks are reported, and this package is reviewed/closed independently of the previously closed P7 prototype slice.

## P14 - Compact player status and conditional target display
- **Status:** Implemented; 9 focused HUD tests and all 91 repository tests pass, and `python -B main.py --validate` succeeds. Round 1's documentation mismatch was corrected and accepted in round 2; formal review counter: 2/3. Visible desktop review remains outstanding.
- **Goal:** Redesign the existing HUD into a bottom-center player status/speed group and a compact conditional upper-right target display.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [HUD and GUI](hud-and-gui.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md), [Debugging and Settings](debugging-and-settings.md).
- **Affected systems/files:** DirectGUI presentation in `game/hud.py`, read-only velocity forwarding in `game/runtime.py`, `tests/test_hud.py`, and this HUD documentation.
- **Dependencies:** Existing damage and target state, `FlightState`, and responsive viewport/display configuration from P13.
- **Acceptance criteria:** Player block is bottom-center, approximately one-sixth viewport width, and contains only shield-above-hull bars; integer-only actual speed is immediately to its right. Target name and shield/hull are compact at upper right and the whole panel is hidden without a selected active target. General HUD text is twice the prior baseline independent of `text_scale`, with existing viewport width clamping. Preserve read-only data, blue shield/red hull, screwless panel, resize/config behavior, and headless cleanup; do not change gameplay or input behavior.
- **Verification:** Focused HUD/config tests, full unittest discovery, and `python -B main.py --validate`; layout tests cover supported and narrow aspect ratios plus UI/text scale variants. Visible desktop review is reported separately and only if performed.
- **Definition of done:** Handoff names changed files, exact checks/results and limitations; no more than three formal review rounds (counter maintained per package). P7 and P13 remain independently closed.

## P15 - Tiled compact status and configurable panels
- **Status:** Implemented; 15 focused HUD/config tests and all 93 repository tests pass; `python -B main.py --validate` succeeds. Formal review counter: 0/3; visible desktop inspection not performed.
- **Goal:** Compact player status rows into pixel-sized shield/hull tiles, give actual speed a dedicated adjacent panel, and configure HUD panel opacity.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [HUD and GUI](hud-and-gui.md), [Debugging and Settings](debugging-and-settings.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected files:** `game/hud.py`, `game/runtime.py`, `game/user_config.py`, root `userconfig.json`, `tests/test_hud.py`, `tests/test_user_config.py`.
- **Dependencies:** P14 player/target display, `DamageSystem`, `FlightState`, and P13 responsive display config.
- **Acceptance:** Player rows are text-free and use individually hideable 12x8 px blue/red tiles, with 2 px tile/panel/bottom gaps; visible count is viewport-proportional and correct at 0/partial/100%. Speed is in a separate adjacent same-height panel that fits at least three digits. Target rows are compact and remain upper-right. Validated `panel_opacity` in [0,1] controls every HUD panel background. Preserve state binding, P14 placement, 2x typography, responsive resize, headless operation and cleanup.
- **Verification:** Focused HUD/config tests, `python -B -m unittest discover -s tests -v`, and `python -B main.py --validate`; pixel layout assertions cover 16:9, 16:10, 4:3 and narrow windows.
- **Definition of done:** Report exact checks/results, limitations, and whether visible behavior was inspected; close within three formal review rounds.
