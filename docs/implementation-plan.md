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
- **Status:** The deterministic test-world builder and independent flight-constraint tests remain available for isolated checks. Startup loads the unbounded `sol` map, which now includes one map-authored highway loop; it does not add test-world objects, bounds or collision constraints.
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
- **Status:** The camera-ray reticle/exhaust implementation and its historical automated checks are complete; visible desktop review remains pending. This is the current prototype aim behavior, not the subsequently approved predictive lead system in P17/P18. Formal review rounds: 0.
- **Goal:** Make the visible weapon reticle define a shared world aim point for every mounted weapon, and add a profile-driven, throttle-responsive exhaust volume without changing authoritative flight or hit rules.
- **Owner:** Current task owner; one implementation owner for the runtime and effect assets.
- **Relevant documents:** [Targeting and Interaction](targeting-and-interaction.md), [Asset Systems](asset-system.md), [Quality and Acceptance](quality-and-acceptance.md), [Architecture](architecture.md).
- **Affected systems/files:** `game/runtime.py`, `game/weapons.py`, `game/engine_effects.py`, `game/asset_loader.py`, `game/vfx.py`, the affected weapon/engine tests and their JSON/documentation profiles.
- **Dependencies:** P4 flight/camera, P6 weapon/projectile simulation, existing module anchors and the current JSON asset loader.
- **Acceptance criteria:** The reticle uses the same screen coordinate as the firing ray; each muzzle aims at the common ray hit point or stable 1000 m fallback; projectile collision, range, cooldown, cone and confirmed damage remain authoritative; the optional engine plume is aligned to its module, varies smoothly with commanded throttle, stops births at zero and preserves old profiles without the optional field.
- **Planned tests:** Focused weapon, engine-effect, runtime-VFX and loader tests; `python -B -m unittest discover -s tests -v`; `python -B main.py --validate`; visible desktop checks of reticle alignment, plume scaling, rotation and module cleanup.
- **Definition of done:** Automated checks and headless validation pass, visible behavior is reviewed, docs state any remaining unsupported effect families, and the package is closed by review round 3 at the latest. This package does not claim beam, kinetic, rocket, shield-surface or explosion gameplay absent authoritative events and corresponding schemas.

## P12 - Content root and starting map
- **Status:** Implemented; the later P19 geometry test advanced `sol` to schema v3 and added one highway loop. Project models, sounds and textures are under `content/`; startup still loads the map asset and configured skybox.
- **Goal:** Start the player in an unbounded map at galaxy position `(0, 0, 0)`.
- **Systems:** Map asset loading, startup scene construction, resource paths and skybox rendering.
- **Acceptance:** The map is unowned; the player ship and gameplay systems remain; startup adds no test-world collisions or bounds; map and skybox paths are validated. Map content is staged separately by later packages.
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
- **Status:** Implemented and accepted in formal review round 2/3. The prior resize/tile-edge finding is corrected; the yellow energy row is explicitly unavailable (no energy-state simulation exists), and the adjacent speed/status panels share content-sized height with padding. Focused HUD tests: 12 passed; full suite: 121 passed; `python -B main.py --validate` succeeds. Visible desktop inspection remains outstanding.
- **Goal:** Compact player status rows into pixel-sized shield/hull tiles, give actual speed a dedicated adjacent panel, and configure HUD panel opacity.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [HUD and GUI](hud-and-gui.md), [Debugging and Settings](debugging-and-settings.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected files:** `game/hud.py`, `game/runtime.py`, `game/user_config.py`, root `userconfig.json`, `tests/test_hud.py`, `tests/test_user_config.py`.
- **Dependencies:** P14 player/target display, `DamageSystem`, `FlightState`, and P13 responsive display config.
- **Acceptance:** Player status shows unavailable energy distinctly from known zero, then shield/hull with individually hideable 12x8 px blue/red tiles, 2 px tile/panel/bottom gaps; visible count is viewport-proportional and correct at 0/partial/100%. Speed is in a padded separate adjacent same-height panel that fits at least three digits. Target rows are compact and remain upper-right. Validated `panel_opacity` in [0,1] controls every HUD panel background. Preserve state binding, P14 placement, 2x typography, responsive resize, headless operation and cleanup.
- **Verification:** Focused HUD/config tests, `python -B -m unittest discover -s tests -v`, and `python -B main.py --validate`; pixel layout assertions cover 16:9, 16:10, 4:3 and narrow windows.
- **Definition of done:** Report exact checks/results, limitations, and whether visible behavior was inspected; close within three formal review rounds.

## P16 - Combat attributes and damage rules
- **Status:** Implemented and formally accepted in review round 1/3. Ship and weapon assets migrated to schema v2; engine-module and visual-effect definitions remain v1. Focused loader/assembly/weapons/runtime-VFX tests pass (32 total), and `python -B main.py --validate` passes. Latest full discovery: 103/104 tests pass; `test_player_tiles_pixel_spacing_speed_panel_and_opacity` still fails its HUD pixel-spacing assertion (`tests/test_hud.py:307`), outside P16's combat behavior. Combat numbers remain provisional. No energy or cargo simulation, modifier providers, or NPC runtime exists.
- **Goal:** Add weapon level, separate shield/hull damage, ship energy/cargo capacities, effective attribute calculation and the approved shield-state hit rule.
- **Owner:** Ship & Gameplay Systems Engineer.
- **Relevant documents:** [Combat and Balancing](combat-and-balancing.md), [Ship and Module System](ship-and-module-system.md), [Asset Systems](asset-system.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** Existing `game/asset_loader.py`, `game/ship_assembly.py`, `game/weapons.py`, `game/damage.py`, ship/module JSON assets and focused tests; introduce a renderer-independent combat module only if implementation reveals meaningful shared calculation.
- **Dependencies:** Shield/hull hit semantics are approved. P16 selected schema v2, energy units per shot as the demand field, and additive modifier deltas for the current calculation; energy use/regeneration and multiplicative stacking remain open.
- **Acceptance criteria:** Base values stay immutable; modifiers are applied once; shield-at-hit-start selects the damage component; depletion hit does not damage hull; subsequent hit applies full hull damage; destruction remains instance-local and deterministic.
- **Planned tests:** Asset validation/migration, modifier application/idempotence, shield nondepletion/depletion/zero-shield cases, hull destruction and existing projectile-to-damage integration.
- **Definition of done:** Shared renderer-independent damage rules and deterministic attribute calculation are implemented and tested; schema migration and limitations are documented. NPCs can reuse the boundary, but no NPC runtime exists; package accepted at review round 1/3.

## P17 - Shared target calculation
- **Status:** The renderer-independent snapshot contract and deterministic intercept/shared-lead calculations are implemented and accepted at formal review round 2/3. Current runtime integration adds stationary-asteroid lead display and a lower-right per-mount active panel. Active state, cone, obstruction, range and projectile lifetime determine lead candidates; cooldown and energy do not. Moving-target providers, rockets and guided missiles remain future work.
- **Goal:** Implement reusable renderer-independent intercept calculations for enabled front weapons/turrets and unguided rockets using the approved launch-velocity model.
- **Owner:** Ship & Gameplay Systems Engineer.
- **Relevant documents:** [Targeting and Interaction](targeting-and-interaction.md), [Combat and Balancing](combat-and-balancing.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** New `game/targeting.py` and `tests/test_targeting.py`; consumes caller-provided mount/configuration and target snapshots without changing `game/weapons.py`, `game/target_system.py` or presentation/input files.
- **Dependencies:** P16 weapon configuration contract is available. P17 defines the velocity-bearing target snapshot and launch-state interface; callers supply mount eligibility and geometry facts. The current player runtime provides stationary asteroid snapshots and active mount state, while moving-target providers and guided-missile lock/guidance remain excluded.
- **Acceptance criteria:** The pure calculation honors caller-supplied active/enabled/ready/blocked eligibility, cone and valid-solution facts; combine valid world intercept positions, not speeds; no candidates means no valid lead; calculation matches fixed projectile motion including launch-time ship velocity; NPC consumers can reuse the same pure calculation. The current player runtime supplies active state and geometry but deliberately does not map cooldown or energy availability to lead readiness.
- **Planned tests:** Intercept solutions/no-solution, relative motion and inherited launch velocity; mount cone/obstruction/readiness filtering; multi-speed world-point mean and no valid candidate; range/lifetime limits and numerical edge cases.
- **Definition of done:** Pure targeting contract and deterministic tests pass; no HUD/cursor or flight-control behavior is changed; package accepted in review round 2/3. Runtime integration remains P18/future work.

## P18 - Full-screen mouse aim integration
- **Status:** Implemented; prior repository checks passed and `python -B main.py --validate` succeeds. Focused coverage includes viewport mapping/resizing, click-vs-drag, focus loss/regain, cursor-ray fire independence and lead eligibility independent of cooldown/energy. The weapon panel adds per-mount active toggles and GUI pointer capture. Visible desktop acceptance remains outstanding; formal review counter: 0/3.
- **Goal:** Replace the small virtual-stick target with screen-wide manual cursor aim, integrating flight direction, lead display, selection and firing without automatic correction.
- **Owner:** Flight & Camera Engineer.
- **Relevant documents:** [Flight Controls and Camera](flight-controls-and-camera.md), [Targeting and Interaction](targeting-and-interaction.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** Existing `game/runtime.py`, `game/flight.py`, `game/hud.py`, `game/user_config.py`, root `userconfig.json`, and focused tests; consume the P17 calculation contract without redesigning it.
- **Dependencies:** P17 stable target-result contract; left-button drag/click mapping and absolute visible-reticle behavior are implemented and automated. Visible desktop confirmation remains outstanding.
- **Acceptance criteria:** Cursor travels across the full screen; the player manually places it on the lead aid; no automatic cursor move, ship turn or shot redirection; existing Z-up/+Y flight, time-based movement and zero-propulsion rules remain; selection and fire do not duplicate or block input.
- **Planned tests:** Input-state/layout tests, cursor-to-ray mapping, focus loss, click-vs-steer selection, visible full-screen reach and lead placement checks.
- **Definition of done:** Flight steering, cursor, HUD and P17 target results agree in automated and visible checks; report any desktop-only limitations; close by review round 3.

## P19 - Multi-system assets and pathfinding
- **Status:** Highway geometry and gate-integrity steps implemented: schema-v3 gate assets/instances and deterministic route samples, plus independent gate shield/hull state, weapon-only damage through shared rules, dt-based recovery, visible persistent gates and non-persistent removal with explicit external reactivation. Focused loader, damage, runtime and highway checks pass; map geometry is unchanged. Player traversal is implemented as the next P20 slice; multi-system path planning remains planned; formal P19 review counter: 0/3.
- **Goal:** Add versioned system content and estimated-travel-time route planning across gates/highways with intermediate stops and obstacle-aware flyable routes.
- **Owner:** Panda3D Architecture & Integration Engineer; agree the world-rule data contract with Ship & Gameplay before implementation.
- **Relevant documents:** [Asset Systems](asset-system.md), [Navigation and Autopilot](navigation-and-autopilot.md), [Architecture](architecture.md), [Test World and Rendering](test-world-and-rendering.md).
- **Affected systems/files:** Existing `game/asset_loader.py`, `assets/sols/sol/map.json`; proposed `game/navigation.py`, additional map/gate/highway/station definitions and focused asset/navigation tests. The proposed module and content do not exist.
- **Dependencies:** Stargate schema migration and a numeric transition-time estimate for route ranking remain prerequisites/open tuning. Graph node identity is `(map_id, map_local_object_id)`; highways and stargates are directed, with reciprocal Stargate targets authored as a validated pair. Highway pathfinding supports deterministic virtual entry/exit points along the route. Obstacle planning uses explicit configured envelopes plus authored clearances; tie-break equal-time paths by canonical directed-link ID sequence using a centralized comparison tolerance. Initial network-route cost is estimated travel time: free flight uses ship maximum travel speed; highway traversal uses highway `max_speed`, even above the ship's free-flight speed. Initially compare constant-speed travel-time estimates, then include acceleration/convergence time when planner inputs support it.
- **Acceptance criteria:** Route result distinguishes open-space distance, network route and flyable route; supports multiple systems/stops; validates the gate asset's anchor reference and `highway_gate` metadata type, positive finite model `passage_radius`, independent optional radius overrides and fallback resolution; rejects effective `passage_radius` above the metadata value without inspecting mesh geometry; validates access policy and denies highway entry if required type/class data is absent or unmatched; validates effective passage values against the Scale Guide Medium envelope and dynamic clearance `S = D_M / 4` (`passage_radius >= 2 * D_M`); validates persistence/recovery data and map references; registers every placed gate as an independently selectable target under a unique instance ID; keeps selection separate from route eligibility and traversal authorization; tracks each placed gate's health independently; keeps persistent zero-hull gates visible and route samples intact; removes non-persistent zero-hull gates without automatic respawn and supports explicit external reactivation; avoids relevant stationary objects unless approaching the intended destination; deterministic result; active startup behavior remains unchanged until content/runtime integration is separately accepted.
- **Planned tests:** Map/reference and gate-config validation, valid and invalid anchor references/types, missing/non-finite/non-positive model radii, independent model-radius fallback and explicit override cases, rejection when effective passage radius exceeds metadata radius, no mesh inspection in loader validation, missing/unmatched access type and ship-class cases that leave highway entry uninitialized, shared asset capture radius and passage-clearance calculation/validation from the Scale Guide dimensions, highway-gate target registration and selection by ray/ID, selection independent of gate route availability, independent gate-instance state, `persistent` default/true behavior and required positive hull regeneration, route geometry for the two-gate semicircular hairpin and three-gate vertical loop with Gate 2 inverted (sampled shape, interpolation, tangents, direction, gate-roll alignment and frame continuity), directed stargate and highway edges, partial highway entry/exit arc-length costs, time-based route choice where longer/faster highways beat shorter/slower free-flight routes, configured obstacle-envelope avoidance, stable equal-time route selection independent of JSON order, intermediate stops, invalid/blocked paths.
- **Definition of done:** Loader and pure route planning have documented contracts and reproducible tests; no change to flight physics; close by review round 3.

## P20 - Shared autopilot and world interactions
- **Status:** In progress. The player Highway MVP is implemented on the single `sol` route: capture-radius entry only when aligned within 45 degrees of the local route tangent, route following and frame alignment, immediate mouse-look/endgate control handoff, emergency-stop-profile speed correction, damaged-gate ejection and re-entry blocking. The shared renderer-independent controller is reusable by a future NPC, but no NPC, path planning, multi-system autopilot or general interaction authorization exists. Automated tests pass; visible straight-route/loop acceptance remains outstanding. Review counter: 0/3.
- **Goal:** Follow pathfinding routes and request authorized docking, gate and highway interactions through shared systems.
- **Owner:** Flight & Camera Engineer; agree the interaction request contract with Architecture & Integration before implementation.
- **Relevant documents:** [Navigation and Autopilot](navigation-and-autopilot.md), [Flight Controls and Camera](flight-controls-and-camera.md), [Targeting and Interaction](targeting-and-interaction.md), [Architecture](architecture.md).
- **Affected systems/files:** Implemented `game/highway_traversal.py` and player integration in `game/runtime.py`; existing `game/flight.py`, `game/interaction.py`, plus focused traversal/runtime tests. A future `game/autopilot.py` remains proposed. Existing `interaction.py` owns click-ray target selection only.
- **Dependencies:** P19 route contract; authorized interaction preconditions and player manual override/pause-resume rules. The first playable step implements asset-radius entry while mouse-look is inactive and the ship faces within 45 degrees of the local route tangent, mouse-look-activation exit, no-teleport entry with tangential velocity preserved and lateral offset removed over 3 seconds, relative-orientation alignment over 3 seconds, speed convergence to highway `max_speed` on entry (linear 3-second deceleration if above, configured acceleration if below), and immediate flight-control recovery on exit/ejection. Overspeed is corrected to the active ship maximum using its `emergency_stop_seconds` deceleration scale, not a fixed input lock. It requires no leave/re-enter cycle and adds no voluntary re-entry hysteresis/cooldown. General route-following autopilot and multi-system interactions remain separate work.
- **Acceptance criteria:** Highway MVP implemented: route orientation uses a rotation-minimizing frame with interpolated gate roll; mouse-look state, not click events, controls player highway entry/exit; entry requires facing within 45 degrees of the local route tangent, projects onto the nearest route point without teleporting and preserves tangential velocity; exit/ejection/end-gate arrival continues along the tangent and restores flight controls immediately, correcting only speed above the active ship maximum with the ship's `emergency_stop_seconds` profile; damaged gates eject one ship-collision radius past the preceding fully repaired gate (capped at half the next-gate spacing), use a deterministic fallback when none exists, and preserve route geometry; only direct weapon hits damage gates; persistent zero-hull gates remain visible, regenerate and stay unavailable until fully repaired; non-persistent gates return only after explicit external activation. Still planned: general route-leg autopilot, arrival/stop handling, route choice/pathfinding, NPC integration and generic interaction authorization; the player/NPC-compatible movement boundary exists, but no NPC consumer does.
- **Verification to date:** `python -B -m unittest tests.test_highway_traversal -v` (14 passed, including 45-degree/steep-route entry, immediate manual/endgate exit, below-limit no-acceleration, and continuous entry before the first sample); all 12 player Mouse-Look runtime tests pass; final full discovery passes (176 tests); `python -B main.py --validate` succeeds. Gate-integrity, explicit activation, loader and route-retention regressions are covered by existing tests. Visible route acceptance is still required.
- **Remaining tests:** Route-frame continuity through steep curves/loops in motion, route following to endpoint, arrival/stop, blocked route response, weapon-only gate damage, collision/environment non-damage, persistent zero-hull visibility/recovery, non-persistent explicit activation and generic interaction authorization/rejection.
- **Definition of done:** Shared route-execution and interaction contracts work in deterministic tests; visible flight checks and limitations are reported; close by review round 3.

### Next implementation sequence: Highway system
Implement this Highway slice sequentially within P19 and P20; these are ordered work steps, not additional package IDs. Keep the first playable slice to one map, one one-way Highway and the player ship. NPCs can consume the shared traversal behavior after the player path is accepted.

1. **Gate assets and route geometry (P19, implemented):** Schema-v3 highway instances and highway-gate asset loading/validation use model-anchor metadata, independent radius fallbacks, damage/recovery configuration and access policy. The loader validates references/numeric values and derives Medium-envelope clearance without inspecting mesh geometry. Placed gates register as independently selectable targets; pure deterministic curves use transformed `+Y` tangents, exact semicircles for the documented opposed-tangent cases, Hermite segments otherwise, and parallel-transport frames with smoothly interpolated roll. Test/debug presentation draws every sample as one continuous centerline. Focused loader, hairpin, inverted vertical-loop, target and headless runtime tests cover this step. Actual frame/support clearance remains a separate visual/model acceptance requirement; highway traversal remains unimplemented.
2. **Gate integrity (P19, implemented):** Each placed gate has independent shield/hull state initialized from asset maxima and recovery/persistence settings. Direct projectile hits use `DamageSystem` and confirmed-hit VFX; collisions/environment have no gate damage source. Shield delay, capped dt-based shield/hull recovery, persistent gates that remain visible and registered at zero hull, and non-persistent removal are covered. Non-persistent gates never respawn automatically; an external call to `GameRuntime.activate_highway_gate(instance_id)` recreates the declared map instance at asset maximum shield/hull without rebuilding route samples. Gate removal/activation does not alter route geometry or affect other gates. Traversal eligibility may be determined from hull state, but traversal, ejection, autopilot and path planning are not implemented. Focused asset, damage and runtime tests pass; visible presentation has not been re-reviewed for this step.
3. **Player Highway traversal (P20, implemented; visible acceptance pending):** Enter within the asset capture radius when forward is within 45 degrees of the local route tangent; project onto the nearest route point without teleportation, preserve tangential velocity and remove lateral offset. Bind entry/exit to mouse-look state, align orientation over 3 seconds, reduce entry overspeed linearly over 3 seconds, and immediately restore free-flight input on mouse-look exit while correcting overspeed using the ship's emergency-stop time profile. Tests cover repeatable toggling inside capture radius with click separation and no hysteresis.
4. **Damaged-gate interruption and acceptance (P20, automated rules implemented; visual acceptance pending):** Eject shortly after the last fully repaired gate, at one ship-collision radius along the route capped at half the next-gate spacing. If no preceding gate is fully repaired, eject one collision radius before the first route sample. Reject re-entry until the next downstream full-hull gate or until re-entry locally at the repaired gate. Persistent zero-hull gates remain present and regenerate; non-persistent gates require explicit external activation. Route geometry is not rebuilt. Complete visible acceptance for a straight route and a loop.

Entry above the Highway's `max_speed` decreases linearly from the entry tangential speed to `max_speed` over exactly 3 seconds. This deterministic time-based profile is the selected P20 prototype rule and is covered by tests; it is not a final balance decision.

## P21 - Persistent NPC and background simulation
- **Status:** Planned; no NPC state, persistence adapter or background event processor exists. Review counter: 0/3.
- **Goal:** Persist actor identity/state and advance inactive NPC routes/economy time without simulating every NPC continuously; activate detailed simulation consistently.
- **Owner:** Assign one domain/persistence owner before this package starts; implementation must not proceed with split state authority.
- **Relevant documents:** [NPC and World Simulation](npc-and-world-simulation.md), [Multiplayer Architecture](multiplayer-architecture.md), [Navigation and Autopilot](navigation-and-autopilot.md), [Architecture](architecture.md).
- **Affected systems/files:** Proposed `game/npc_state.py`, `game/npc_simulation.py`, persistence adapter and NPC simulation tests; current `state/` is empty. Proposed paths are not existing files.
- **Dependencies:** P19 multi-system routes; select system of record, time semantics, stable event identity/idempotency and active/background transition ownership.
- **Acceptance criteria:** Route/time-based reconstruction is reproducible; only relevant NPCs activate; identity, mission, damage, cargo, route and resolved events survive transitions; no duplicated actors or event outcomes; observed encounters cannot also resolve abstract losses.
- **Planned tests:** Time advancement, route reconstruction, system entry, activation triggers, transition round-trip, retries/idempotency, downtime catch-up and no double-resolution.
- **Definition of done:** Persistent state contract and one end-to-end inactive-to-active journey pass focused checks; no storage technology or multi-host topology assumed without approval; close by review round 3.

## P22 - NPC roles, combat and orders
- **Status:** Planned; no NPC AI or mission/order runtime exists. Review counter: 0/3.
- **Goal:** Implement staged NPC roles using shared flight, targeting, weapons, navigation, autopilot and interaction rules.
- **Owner:** Ship & Gameplay Systems Engineer.
- **Relevant documents:** [NPC and World Simulation](npc-and-world-simulation.md), [Targeting and Interaction](targeting-and-interaction.md), [Navigation and Autopilot](navigation-and-autopilot.md), [Combat and Balancing](combat-and-balancing.md), [Economy and Quests](economy-and-quests.md).
- **Affected systems/files:** Proposed NPC role/decision modules and order state; existing `game/flight.py`, `game/weapons.py`, `game/target_system.py`, `game/damage.py`, proposed `game/targeting.py` and `game/autopilot.py`; focused AI tests. New paths must be located/created only when package begins.
- **Dependencies:** P16 shared combat; P17 target calculation; P20 autopilot/interactions; P21 persistent actor/order state. Define a minimal first role scenario before broadening activity.
- **Acceptance criteria:** NPCs maneuver under shared movement/hit rules; can choose/interrupt/resume orders; combat/retreat decisions use role/context without changing common hit physics; no NPC-only navigation or interaction implementation.
- **Planned tests:** Deterministic intent/state transitions, firing eligibility, combat interruption/resume, retreat, faction hostility and role-specific behavior with seeded/reproducible inputs.
- **Definition of done:** One agreed vertical NPC scenario passes acceptance before adding more roles; actual behavior and limitations reported; close by review round 3.

## P23 - Economy and mission foundations
- **Status:** Planned; no goods, inventory, market, mining, missions or order runtime exists. Review counter: 0/3.
- **Goal:** Provide a small functional trade/mining/refining and mission/order foundation that gives persistent NPC roles meaningful activity.
- **Owner:** Ship & Gameplay Systems Engineer.
- **Relevant documents:** [Economy and Quests](economy-and-quests.md), [NPC and World Simulation](npc-and-world-simulation.md), [Combat and Balancing](combat-and-balancing.md), [Asset Systems](asset-system.md).
- **Affected systems/files:** Proposed economy/order models and rule modules; later ship/cargo and station/field assets; persistence adapters and focused tests. No corresponding implementation files currently exist.
- **Dependencies:** P16 cargo capacity/data contract; P19 stations/fields/routes; P21 persistence/time advancement; P22 NPC order lifecycle. Prices, goods, yields and mission outcomes require scoped design.
- **Acceptance criteria:** At least one traceable order loop completes and persists; cargo/market state remains consistent across background and active simulation; trade is motivated by explicit data, not random movement; no complete economy is implied.
- **Planned tests:** Capacity constraints, stock/transaction consistency, route/order completion, time-based updates, interruption/resumption, persistence and deterministic mining/trade cases.
- **Definition of done:** A minimal end-to-end economic/mission scenario passes, domain assumptions are recorded, and broader content remains staged; close by review round 3.

## P24 - Multiplayer server foundation and scaling evidence
- **Status:** Planned; no network/backend/server code exists. Review counter: 0/3.
- **Goal:** Implement an authoritative Python Gameserver boundary with Django/backend and persistence integration, then measure staged scaling without claiming untested capacity.
- **Owner:** Assign a server/backend owner before package start; current role set has no dedicated multiplayer specialist.
- **Relevant documents:** [Multiplayer Architecture](multiplayer-architecture.md), [Architecture](architecture.md), [NPC and World Simulation](npc-and-world-simulation.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** Proposed new server and Django project boundaries, data contracts and load-test tooling; no concrete server path or dependency is selected or present.
- **Dependencies:** Domain contracts and shared rules from P16-P23; choose authority, transport, persistence, consistency and zone ownership through a separately approved design. Defer PvP policy questions until this server/PvP planning begins.
- **Acceptance criteria:** Authoritative server validation of consequential state; explicit persistence and transition ownership; measured workload for evenly distributed and single-system hotspot scenarios; metrics include tick time, latency, network, CPU/RAM and persistence; report observed capacity with environment and limitations only.
- **Planned tests:** Protocol/service contract tests, state-transition plausibility including authorized gates/highways, idempotent events, reconnect/failure cases, staged load tests and concentrated hotspot tests.
- **Definition of done:** No fixed player-count claim without measurements; architecture, workload, results and bottlenecks documented; PvP decisions remain open unless separately approved; close by review round 3.

## P25 - Targeting presentation sprites
- **Status:** Accepted at formal review 3/3. The six targeting-UI tests and four TargetManager tests pass; the runtime UI initialization smoke check and `python -B main.py --validate` pass. Round 2 found and corrected a missing `world_root` argument in the visible Runtime setup; round 3 confirmed the correction. The lead remains hidden because no intercept provider exists, and visible desktop inspection remains outstanding. A previous full-suite run had one unrelated HUD pixel-spacing failure; a separate weapon run also exposed one test whose expectation conflicts with the documented shield-depletion rule. Neither system was changed by P25.
- **Goal:** Present selected-target framing, off-screen direction, player reticle and a separately gated optional lead sprite in 2D DirectGUI.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [Targeting and Interaction](targeting-and-interaction.md), [HUD and GUI](hud-and-gui.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected files:** `game/targeting_ui.py`, `game/runtime.py`, `tests/test_targeting_ui.py`, and the targeting/HUD/architecture/acceptance documentation.
- **Dependencies:** `TargetManager` read-only target snapshot, `FollowCamera`/camera lens, `aspect2d`, and viewport resize.
- **Acceptance criteria:** Four independent tinted atlas corners follow projected target dimensions and a configurable pixel minimum; off-screen direction stays inside the viewport; the player reticle uses crosshair 162; lead uses crosshair 179 and is hidden absent an explicitly supplied world-space intercept. No selection, weapon simulation, aim ray or damage behavior changes.
- **Planned tests:** Atlas partition, independent tint/position/visibility, projected sizing/minimum, on/off-screen transition, resize bounds, and existing target/weapon regressions; full unittest suite and headless validation.
- **Definition of done:** Tests and actual results are reported, visible behavior is not claimed unless inspected, the lead remains non-operational without a provider, and formal QA closes within three rounds.

## Completed slice - Exclude the player ship from target selection
- **Status:** Accepted at formal review 2/3. Five TargetManager tests and three interaction tests pass; `python -B main.py --validate` succeeds. Round 1 caught and corrected a position-update regression for the non-targetable player ship; round 2 verified that movement updates, projectile target registration and ray selection through the player ship remain correct. The full suite was not run for this historical slice.
- **Goal:** Make the player's own ship impossible to acquire as the selected/locked target while allowing ray selection to continue through it.
- **Owner:** Ship & Gameplay Systems Engineer.
- **Relevant documents:** [Targeting and Interaction](targeting-and-interaction.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected files:** `game/target_system.py`, `game/interaction.py`, player registration in `game/runtime.py`, `tests/test_target_system.py`, `tests/test_interaction.py`, and targeting documentation.
- **Dependencies:** Existing `TargetManager` and ray selector; no weapon/intercept changes.
- **Acceptance criteria:** Direct API and ray selection reject the own ship; a ray skips its collision sphere and can select an eligible object behind it; other eligible targets and clearing selection retain current behavior. The own ship remains interactive for damage/projectile semantics.
- **Planned tests:** Direct selection of a non-targetable player ship; ray through the player ship to a farther target; existing interaction and target-manager tests.
- **Verification:** `python -B -m unittest tests.test_target_system tests.test_interaction -v` (8 tests passed); `python -B main.py --validate` passed.
- **Definition of done:** Focused tests pass; no weapon, projectile or damage rules change; actual test results and limitations are reported; close within three formal review rounds.

## P26 - Per-instance energy and optional recovery
- **Status:** Implemented and closed at formal review round 3/3. The full suite passes (129 tests), and `python -B main.py --validate` passes (5 modules, 6 hull/module textures). Round 1's zero-cost shot and documentation findings were corrected in round 2; round 3 confirmed the current Blaster cost of 5 units is charged by the player runtime (100 to 95 after one spawned shot). P29 presents live energy in the HUD. Non-critical limitation: a persistent test does not directly assert the Sentinel asset's current zero cost. No further review or correction is permitted for P26.
- **Goal:** Give each ship/damageable instance its own energy reserve, charge only spawned mounted-module projectiles, and support optional time-based energy/shield recovery with a three-second post-damage shield delay.
- **Owner:** Ship & Gameplay Systems Engineer.
- **Relevant documents:** [Combat and Balancing](combat-and-balancing.md), [Ship and Module System](ship-and-module-system.md), [Asset Systems](asset-system.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md), [Decisions and Open Questions](decisions-and-open-questions.md).
- **Affected files:** `game/damage.py`, `game/asset_loader.py`, `game/ship_assembly.py`, `game/weapons.py`, `game/runtime.py`, `assets/ships/interceptor_mk1/ship.json`, `assets/asteroids/asteroid_mk1/asteroid.json`, `tests/test_weapons.py`, `tests/test_asset_loader.py`, `tests/test_ship_assembly.py`, `tests/test_runtime_vfx.py`, and domain documentation.
- **Dependencies:** P16 immutable schema-v2 definitions and instance-local damage state, weapon actual-spawn result, and simulation update `dt`.
- **Acceptance criteria:** Independent ship energy starts at each maximum without asset mutation. Per-shot cost is gated after mount active/cooldown/cone/path checks and subtracted only for spawned projectiles. Optional finite nonnegative per-second rates use `dt`, cap independently at each maximum and skip destroyed instances; shield recovery alone waits three seconds after confirmed positive shield/hull damage, with each event resetting the delay. Optional asteroid energy capacity loads when present; absence remains unavailable. Player runtime connects spawned shots and recovery. Missing capacity/rates never become synthetic zero-valued data, and the existing hit-start shield rule is unchanged.
- **Verification:** `python -B -m unittest tests.test_weapons tests.test_runtime_vfx tests.test_asset_loader tests.test_ship_assembly -v` (42 passed); `python -B main.py --validate` passed (5 modules, 6 hull/module textures).
- **HUD handoff contract:** Read `DamageableState` from `runtime.damage_system.get("player_ship_01")` (also forwarded as `player_status` to the HUD update). Use `energy` and `maximum_energy` independently from `shield`/`maximum_shield` and `hull`/`maximum_hull`. Energy values are `float | None`; `None` means unavailable, while `0.0` is a known empty reserve. Recovery rates are available as `energy_regeneration_rate` and `shield_regeneration_rate`; presentation must not mutate this state. P26 established the contract; P29 implements the live energy display.
- **Definition of done:** P26 mechanics and documentation are implemented; focused checks and headless validation pass; handoff reports exact files, results and limitations. Closed at formal review round 3/3. HUD presentation is implemented and accepted separately under P29.

## P27 - Asteroid map targets
- **Status:** Implemented; accepted with no findings in formal review round 2. All 5 tests in `tests/test_runtime_vfx.py` and all 15 tests in `tests/test_asset_loader.py` pass; `python -B main.py --validate` succeeds. Formal review counter: 2/3. Visible desktop inspection remains outstanding.
- **Goal:** Instantiate ten deterministic asteroid targets declared by the starting map.
- **Owner:** Panda3D Architecture & Integration Engineer.
- **Relevant documents:** [Asset Systems](asset-system.md), [Architecture](architecture.md), [Targeting and Interaction](targeting-and-interaction.md), [Combat and Balancing](combat-and-balancing.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** `game/runtime.py`, `tests/test_runtime_vfx.py`, plus the existing asteroid asset/map data in `game/asset_loader.py`, `assets/asteroids/asteroid_mk1/asteroid.json` and `assets/sols/sol/map.json`.
- **Dependencies:** Versioned asteroid asset and map instance loader; current `TargetManager`, `DamageSystem` and OBJ pipeline.
- **Acceptance criteria:** All ten models load at the map positions; each instance has its own selectable target and zero-shield positive-hull damage state; confirmed destruction removes its node and runtime state; reconstruction restores stable IDs and positions; no test-world bounds/collisions are introduced.
- **Planned tests:** Headless checks for rendered model/texture resources, map-to-target data, state isolation, selection, damage, destruction cleanup and deterministic rebuild; `python -B main.py --validate`; visible desktop inspection of asteroid appearance and click selection.
- **Definition of done:** Focused tests and headless validation pass; desktop-only status is reported accurately; no more than three formal review rounds.

## P28 - Target-corner vertical alignment
- **Status:** Accepted at formal review 1/3. All six targeting UI tests pass, including vertical-order assertions for both left and right corners.
- **Goal:** Correct the vertical placement of the selected-target corner sprites.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [Targeting and Interaction](targeting-and-interaction.md), [HUD and GUI](hud-and-gui.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected files:** `game/targeting_ui.py` and `tests/test_targeting_ui.py`.
- **Dependencies:** P25 TargetingDisplay and its 2x2 target-marker atlas.
- **Acceptance criteria:** The two sprites named `target_top_left` and `target_top_right` are positioned below the corresponding bottom sprites; horizontal corner assignments and target bounds remain unchanged.
- **Planned tests:** Focused targeting UI tests assert vertical ordering for both left and right corners.
- **Definition of done:** Focused tests pass, QA verifies only the corner placement, and the package closes within three formal review rounds.

## P27 HUD follow-up - Unavailable energy tiles and speed alignment
- **Status:** The unavailable-energy tile/layout change is implemented. P26 now provides live instance energy; replacing the unavailable presentation with current energy is separately scoped to P29. This package's tests covered layout only; visible desktop inspection remains outstanding.
- **Goal:** Give unavailable energy the same full tile row and track width as shield/hull while retaining a muted unavailable appearance; center speed glyph bounds vertically in the speed panel.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [HUD and GUI](hud-and-gui.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md), [Combat and Balancing](combat-and-balancing.md).
- **Affected files:** `game/hud.py`, `tests/test_hud.py`, this plan, and the unavailable-energy description in [HUD and GUI](hud-and-gui.md).
- **Dependencies:** Closed P15 layout, P26's `DamageableState` contract, current unavailable-energy presentation and measured speed text glyphs.
- **Acceptance criteria:** Energy remains `ratio=None` and displays all muted yellow tiles over the same count/track width as shield/hull; speed glyph bounds center in equal-height panels for short/long values and viewport resize. No gameplay values or other HUD positions change.
- **Planned tests:** Focused HUD tests for tile count/visibility/appearance and speed glyph center for 0, 888 and a longer numeral at supported viewport sizes; full unittest suite and headless validation.
- **Definition of done:** Report changed files, exact checks/results, limitations and unverified visual checks; close within three formal review rounds.

## P29 - Live player energy HUD
**Status:** Implemented and accepted with no findings in formal review round 1/3. Energy tiles follow the forwarded per-instance `DamageableState`, distinguishing unavailable values from known zero. No Runtime wiring change was required. The 14 focused HUD tests and `python -B main.py --validate` pass; visible desktop inspection remains outstanding.

- **Goal:** Display the player's actual per-instance energy as a proportional yellow status row, retaining an explicit unavailable appearance when no energy capacity/state exists.
- **Owner:** Panda3D UI & Interaction Engineer.
- **Relevant documents:** [HUD and GUI](hud-and-gui.md), [Combat and Balancing](combat-and-balancing.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md), [Decisions and Open Questions](decisions-and-open-questions.md).
- **Affected systems and located files:** `game/hud.py`, `tests/test_hud.py`, and the player HUD data call in `game/runtime.py` only if the existing forwarded `DamageableState` is insufficient; update this plan and HUD documentation. P26's energy fields already arrive as `player_status`.
- **Dependencies:** P26 accepted at formal review round 2/3. The authoritative read-only contract is `DamageableState.energy` and `maximum_energy`: `None` means unavailable, while `0.0` is a known empty reserve. The HUD must not mutate gameplay state.
- **Acceptance criteria:** The energy row uses current/max energy to show the correct proportional tile prefix at full, partial and empty values; valid zero is distinct from unavailable; missing energy keeps the existing muted-yellow unavailable presentation; shield/hull rows, layout, tile sizing, speed display and target display remain unchanged; updates reflect runtime energy drain and regeneration through the existing state binding.
- **Planned tests:** Focused HUD tests for maximum, partial, zero and unavailable energy plus subsequent state changes; `python -B -m unittest tests.test_hud -v`; `python -B main.py --validate`; inspect visible desktop behavior if available and report it separately.
- **Definition of done:** Energy display follows live player state without owning it; focused tests and headless validation pass; handoff reports changed files, results and visual limitations; close within three formal review rounds.

## P30 - Map Editor v1
- **Status:** In progress; schema-v1 map data, shared repository/presentation APIs, editor state, standalone Tk/Panda application, and core Galaxy/map edit workflows are implemented. Desktop smoke checks pass; full visual acceptance remains outstanding. Review counter: 0/3.
- **Goal:** Deliver a standalone Galaxy and Map Editor that can create, edit, validate, save and delete maps using current implemented map content, while rendering through Panda3D and presenting controls through Tkinter.
- **Owner:** Panda3D Architecture & Integration Engineer; one owner for schema, data persistence, embedded rendering and editor workflow.
- **Relevant documents:** [Map Editor](map-editor.md), [Architecture](architecture.md), [Asset Systems](asset-system.md), [Test World and Rendering](test-world-and-rendering.md), [Quality and Acceptance](quality-and-acceptance.md), [Decisions and Open Questions](decisions-and-open-questions.md).
- **Affected systems/files:** `map-editor/editor.py` and `map-editor/editor_state.py`; shared `game/map_schema.py`, `game/map_repository.py` and `game/map_presentation.py`; `game/asset_loader.py`, `game/obj_pipeline.py`, `game/highway_geometry.py`, `game/runtime.py` and `game/test_world.py`; migrated map JSON under `assets/sols/`; focused shared-function/editor tests under `tests/`. Do not duplicate asset validation or Highway geometry. The existing `sol` map and loader fixtures now use schema v1.
- **Dependencies:** Existing Panda3D 1.10.16 runtime, project asset loader and OBJ pipeline; migrated schema-v1 map asteroid instances, skybox and Highway data with stable gate IDs; route geometry and gate instances. Editing must not alter player Highway traversal rules. The Tkinter/Panda embedding follows the verified `model-viewer.py` window-parenting, resize and `root.after` task-loop pattern. Stargate authoring and transit are a later package; the Galaxy schema and view support 3D positions from v1. Future multiplayer reuse is limited to suitable renderer-independent data/domain APIs; P30 does not select or implement server/network technology.
- **Implementation sequence:**
1. Identify the smallest reusable data/domain boundaries needed by the runtime and editor before implementing editor UI. Reuse existing renderer-independent functions such as `game/highway_geometry.py`; where a concrete need remains coupled to runtime orchestration or presentation, extract a narrow API with typed inputs/outputs and no Tkinter, `ShowBase`, `NodePath` or process-global state dependency. Keep file/resource I/O separate from deterministic calculations. Add focused tests and confirm current runtime behavior remains unchanged. Do not refactor unrelated systems or design speculative server abstractions.
2. Define the incompatible Map Editor map schema as `schema_version: 1`, retaining `galaxy_position` with integer `x`/`y`/`z` on one shared grid scale. Enforce unique occupied `(x, y)` cells regardless of z. Add explicit stable IDs for map-local Highway Gates, separate from route order. Replace legacy loader assumptions, migrate `sol`, and update loader fixtures/tests; do not retain v1-v3 compatibility or add a parallel legacy format.
3. Add map discovery, typed in-memory edit state, validation and safe persistence. Validate IDs, grid occupancy, supported asset references, finite transforms, Highway gate count/order and route geometry. Write through a temporary file and atomic replacement; block deletes that would leave known inbound references.
4. Build the standalone application under `map-editor/`, with `map-editor/editor.py` as its entry point, a Tkinter root and panels, and an undecorated Panda3D window embedded in a Tk frame. Tk owns the event loop; resize the Panda window with its frame, step Panda tasks through `root.after`, and close both cleanly. Import shared game functions directly; do not import or start gameplay, runtime systems or DirectGUI controls.
5. Implement the 2D-presented Galaxy grid and map create/edit/delete workflow, integer XYZ movement, XY-only occupancy feedback, visible/editable z, zoom/pan, map properties and per-map skybox selection/preview. Preserve Galaxy view and selection state while entering and leaving a map.
6. Implement the 3D map view for asteroid instances and Highways: hierarchy/selection, transforms, Highway properties, Highway create/delete, individual gate create/delete/reorder, and immediate route visualization. Keep shared Highway Gate assets immutable when editing instances.
7. Add a unified undo/redo history, dirty-state indication, validation/error display and explicit save/reload workflow across the supported Galaxy and map operations.
8. Run focused automated checks, headless scene construction where supported, and visible desktop acceptance for the Tk/Panda embedded viewport and responsive panels. Record visual-only limitations; do not count headless tests as rendering acceptance.
- **Acceptance criteria:** `python map-editor/editor.py` starts without launching the game simulation; all maps are discovered and the current `sol` content loads; maps can be created, edited, saved, reloaded and deleted; map names remain independent of stable IDs; `galaxy_position` accepts only integer XYZ grid cells with one scale and no duplicate XY occupancy regardless of z; Galaxy zoom/pan and selection persist across editor transitions; skybox choice is per-map, uses the game's equirectangular rendering path and does not mutate map objects; asteroid instances can be selected and transformed; Highways and their gates can be created, edited, reordered and deleted with stable gate IDs; all existing Highway configuration fields are editable and the displayed route matches `game/highway_geometry.py` immediately after edits; undo/redo and dirty state cover supported actions; invalid references or occupied XY cells block saves with actionable errors; failed writes do not leave partial JSON; supported data/rules are reused rather than duplicated; the server-facing shared APIs do not depend on editor UI or Panda3D presentation; unsupported game systems are not presented as editable; the game HUD remains DirectGUI and existing runtime/traversal behavior is unchanged.
- **Planned tests:** Shared API tests for deterministic inputs/outputs and runtime integration behavior; schema-v1 valid/invalid inputs, integer XYZ enforcement, duplicate map IDs and XY cells even with differing z, stable gate IDs across insert/delete/reorder, supported asset and skybox references, map create/edit/delete and save/reload, atomic-write failure behavior, Highway gate count/order/route recomputation, command history undo/redo and dirty-state transitions. Run focused editor/loader/Highway tests and `python -B main.py --validate` after migration; manually verify embedded rendering, Tk/Panda resize, close lifecycle, camera controls and representative edit/save/reload workflows.
- **Definition of done:** The v1 scope in [Map Editor](map-editor.md) is implemented against the migrated schema; focused tests and existing runtime validation pass; visible Tkinter/Panda rendering acceptance is reported separately; no unrelated gameplay feature is added; package closes within three formal review rounds.

## P31 - Stargate authoring and inter-map transit
- **Status:** Planned; no Stargate map instances, Map Editor Stargate controls, map preloader, transition controller or player save adapter exists. The renderer-independent orientation calculation is implemented in `game/stargate_geometry.py`; editor and runtime integration remain future work. Review counter: 0/3.
- **Goal:** Add separately owned Stargate content and editor authoring, then let the player transit between maps without a loading interruption.
- **Owner:** Panda3D Architecture & Integration Engineer for schema/editor/map lifecycle, with Flight & Camera Engineer owning the player transit controller; agree a single transition-state contract before implementation.
- **Relevant documents:** [Asset Systems](asset-system.md), [Map Editor](map-editor.md), [Navigation and Autopilot](navigation-and-autopilot.md), [Architecture](architecture.md), [NPC and World Simulation](npc-and-world-simulation.md), [Quality and Acceptance](quality-and-acceptance.md), [Decisions and Open Questions](decisions-and-open-questions.md).
- **Affected systems/files:** Next version of the migrated editor map schema and Stargate instance/asset definitions; `game/asset_loader.py`; standalone `map-editor/editor.py` and editor modules; `game/stargate_geometry.py`; a distinct Stargate transition controller and asynchronous map/scene lifecycle; future player persistence adapter; focused loader/editor/geometry/runtime tests. Do not add Stargates to `game/highway_traversal.py` or change Highway state/behavior.
- **Dependencies:** P30's migrated editor map schema and 3D galaxy grid; P20's established mouse-look state and time-based flight; a player save/load contract before implementing committed-transit recovery. P21/P22/P24 are dependencies only for later NPC/background simulation, NPC visual proxies and other-player visuals, not the player-only transit slice.
- **Implementation sequence:**
	1. Bump the migrated map schema deliberately. Add stable Stargate instance IDs, stored position/rotation and exactly one destination variant: another Stargate in another map or a free-space point in another map. Gate-to-gate editor linking writes reciprocal target references. Define and validate a finite positive jump-speed value in the reusable Stargate definition; validate destination references and reject invalid pairs.
	2. Integrate the implemented pure alignment calculation with the editor. Use integer XYZ galaxy deltas; align local `+Y` toward the destination; calculate roll from projected global `+Z`, with global `+X` fallback when `abs(dot(forward, +Z)) > 0.95`. Auto-alignment initializes rotation only; manual edits replace it and the final rotation is saved. No runtime auto-align setting is serialized.
	3. Implement player entry using the stored gate rotation and the Highway mouse-look rule, but in a distinct Stargate controller. Pull the ship straight through and accelerate; permit cancellation before 500 m; commit at 500 m and block ship steering while leaving HUD/UI active.
	4. Preload the destination map during approach. If loading is incomplete at commit, continue straight in the source system at the gate's configured jump speed. Keep the source map until its objects are outside visibility range; swap to a destination entry point far enough from the target/gate that local objects are initially invisible; transform the pose through the target gate frame or along the free-space inter-system vector; preserve velocity and continue straight toward the destination.
	5. Reduce speed toward the ship's maximum flight speed near arrival. Blend destination and source skyboxes over exactly two seconds, then unload the old skybox and release the old map when no longer visible/needed. On destination-load failure, save the ship beside the source gate, report the error and pause the game.
	6. Add save/load recovery during committed transit only after player persistence exists: saves made after commit identify the destination system and destination position, and reload as completed transit. Defer NPC/other-player glow proxies and inactive-map indirect simulation to their actor, persistence and multiplayer packages.
- **Acceptance criteria:** Two maps with non-equal XYZ positions load with XY-only cell uniqueness. Stargate auto-rotation uses all three coordinates and passes forward/up frame tests including near-vertical fallback; reciprocal gates point at one another; manual rotation survives save/reload and runtime uses that saved rotation. Gate targets are unique instances and only the two approved destination variants validate. Player input follows the mouse-look entry/cancel contract; transit commits at 500 m; UI remains usable while ship steering is blocked; preloading has no synchronous scene hitch; late readiness produces continuous straight flight at jump speed; target gate arrivals pass through the aperture; free-space arrivals begin outside object visibility range; speed remains continuous and converges to ship maximum; skybox blend lasts two seconds; failed loading restores/saves at source and pauses with an actionable error. Highway runtime behavior remains unchanged.
- **Planned tests:** XYZ integer schema and XY collision despite distinct z; destination variant/reference/pair validation; 3D auto-rotation heading/pitch/roll, global-up and near-vertical fallback, zero-distance rejection, manual override persistence; mouse-look entry/cancel/500 m commit; transition velocity continuity and target-frame passage; delayed/failed asynchronous load; map and skybox lifecycle; source-failure save/pause; later committed-save/reload round trip. Visible acceptance covers uninterrupted map transition, gate passage, object visibility and skybox crossfade separately from headless tests.
- **Definition of done:** Player-only transit, editor data and map lifecycle meet the accepted criteria without coupling Stargates to Highway traversal. Persistence, NPC proxies and indirect simulation are reported as later dependencies, not falsely marked implemented; close within three formal review rounds.

## P32 - Map Editor selection and workflow improvements
- **Status:** Planned; the current editor is single-select and exposes most commands as permanent toolbar buttons. Review counter: 0/3.
- **Goal:** Complete the Map Editor's expected multi-selection, contextual editing, menu/shortcut and viewport interaction workflows without changing map schema or gameplay rules.
- **Owner:** Panda3D Architecture & Integration Engineer; one owner for editor state, Tkinter controls and Panda3D viewport interaction.
- **Relevant documents:** [Map Editor](map-editor.md), [Architecture](architecture.md), [Quality and Acceptance](quality-and-acceptance.md).
- **Affected systems/files:** `map-editor/editor.py`, `map-editor/editor_state.py`, focused editor tests under `tests/`, and this plan. Reuse existing map schema, repository, asset discovery, history and route presentation APIs; no gameplay or map-schema changes are expected.
- **Dependencies:** P30's standalone editor, map data model and undo/redo baseline. Execute sequentially with any P31 work touching the same editor controls or schema; do not parallelize edits to the editor UI/selection files.
- **Acceptance criteria:** Explorer selection supports Ctrl toggling and Shift range selection from the last anchor. Galaxy and map viewports support drag-box selection from empty space; group movement and deletion affect the full selection, are validated as a whole and undo as one action. Galaxy drag preserves each selected map's Z and rejects occupied final XY cells. Double-click and Open Map open a single selected Galaxy map; Delete is view-sensitive. The Inspector shows the last selected object's properties and applies committed values on Enter/focus loss without an Apply button, retaining invalid input with an actionable error. Its heading shows the last selected object's name and `+ [Anzahl der ausgewählten Objekte]` for multiple selection. Gate Up/Down and Add Gate are Inspector actions; Add Gate inserts immediately after the selected gate. Contextual delete is available for objects in map view and maps only in Galaxy view. Skybox choices are discovered at startup/reload from renderer-supported image files in the skybox directory and use the current equirectangular preview. Menus and shortcuts match [Map Editor](map-editor.md); F2 opens the last map opened in the current session. View controls include Show Grid, Snap and Grid spacing, with Snap using the visible grid spacing. Gizmo handles take picking priority over models, stay visually stable across zoom/camera distance, and offer a two-visible-axis center drag in fixed views; a deliberate empty-space click clears object selection and restores map properties in the Inspector. Resolution/viewport resizing does not shift the map view. No runtime behavior or persistent schema changes.
- **Planned tests:** Focused state tests for selection anchor/range/toggle, group transforms/deletes, XY conflict handling, single-action undo/redo and per-map Z preservation; UI/controller tests for Inspector commit/error retention, menu command enablement and shortcut focus suppression, contextual gate insertion/deletion and skybox discovery refresh. Manually verify selection boxes, multi-drag, gizmo/model overlap, empty-space selection clearing, camera/zoom invariance, last-opened-map session behavior, viewport resizing at multiple resolutions, and save/reload. Run the focused editor tests and `python -B main.py --validate`; report visible desktop checks separately from headless results.
- **Definition of done:** All specified selection and workflow behaviors pass focused automated checks; visible Tkinter/Panda viewport acceptance includes resize and gizmo interaction; save/reload preserves authored data; runtime and map schema remain unchanged; close within three formal review rounds.
