# Targeting and Interaction

## Central runtime objects
`TargetManager` is the single source of registered interactive instances and the current selection. The instance ID is unique; `asset_id` may be the same for multiple instances of the same asset. A `TargetObject` holds the display name, category, position, collision radius, interactivity, targetability, faction, active/destruction status, scene-node reference and optional runtime damage state. `interactive` remains in use for interaction and hit rules; `targetable` separately determines whether the instance can be acquired as a selected/locked target (default: `True`). The player's own ship is `targetable=False` but remains interactive. Test cubes are not registered.

Each placed Highway Gate is registered as a separate interactive, targetable world instance with a stable instance ID and category `highway_gate`. The shared TargetManager must be able to acquire it through 3D ray selection and direct ID selection. Route availability is a separate state: a damaged gate remains selectable even if it does not permit passage. Selection alone neither starts Highway entry nor grants interaction permission. A gate persistently hidden at zero hull remains a runtime instance; a future ID-based object list can still include it.

Shields and hull are runtime values in `DamageSystem`, not in the shared asset definition. For damage-capable objects, the target record references their state. The `configs.damage` maximum values for `interceptor_mk1` are loaded when the player instance is created; placeholder values are explicitly test data.

## 3D selection
`camera_world_ray` uses `camLens.extrude` with the actual mouse position and camera transform. The ray is checked against registered collision spheres; decorative cubes are not in this registry. Hits are evaluated by distance; only interactive, targetable, active and non-destroyed objects qualify. Non-targetable spheres are skipped by the selection ray, so a valid target behind them remains selectable.

The left mouse button is evaluated on release. Movement up to and including 4 pixels counts as a click at the release point; greater movement controls only the ship and does not trigger selection. The absolute pointer position is mapped to the lens ray in the viewport; it is neither bounded nor centered.

A click on empty space clears the selection. Removing a target also clears the selection. Selection changes neither firing permission nor shot direction.

## Object list (later GUI phase)
A future list row contains a target ID, not independent target state. Selecting a row must trigger the same `select_target(id)` action as a 3D hit. Stale rows must not be selectable; a double-click is not required. An object list is not currently implemented.

Filters change only the displayed rows, not the current selection. If a filter hides the selected target, its ID remains selected. The object list is not yet implemented; the compact HUD prototype already reads the same current target selection.

## Feedback
The runtime presents selection independently of selection rules using four tinted 2D corner pieces from `content/textures/ui/target_marker.png`. Camera and lens projection are relative to the actual camera, not the ship's orientation. The size follows the projection of the collision radius with a configurable minimum pixel size; lens projections outside the frustum retain their projected coordinates for size and direction calculations. The marker remains unchanged and may extend beyond the viewport. An edge-clamped directional indicator appears only when the full projected marker bounds no longer intersect the visible viewport. A partially off-screen marker continues to show only the normal marker; re-entry hides the directional indicator. The two displays are mutually exclusive. For the corner elements, the atlas/API convention is explicitly inverted relative to usual screen naming: `target_top_left`/`target_top_right` are below and `target_bottom_left`/`target_bottom_right` are above the projected center. Do not swap this mapping based on the names. `aspect2d` uses `[-aspect, +aspect]` horizontally, `[-1, +1]` vertically and positive Z upward; pixel distances are converted using `2 / viewport_height`. In Panda3D the camera looks along local `+Y`. For targets behind the camera, the display projects `(camera_x, -camera_y, camera_z)`, so only depth is mirrored and left/right/up/down retain their signs. Exactly backward (no X or Z component), the stable tie-break direction points right. The player reticle (`crosshair-162.png`) and directional indicator use sprites under `content/textures/ui/crosshairs/`. Player-reticle visibility does not depend on cooldown or readiness to fire; those remain solely the responsibility of weapon logic. Selection remains stored only in `TargetManager`.

A separate lead element (`crosshair-179.png`) accepts only an explicitly supplied world position through the UI component. The runtime currently calculates it only for a selected active asteroid target with known stationary motion (explicitly `(0, 0, 0)`) and active mounted weapons. A mount contributes if its intercept is within projectile lifetime and weapon range, the aim direction is valid and within the firing cone, and the shot path is clear of the firing ship's triangle geometry. Cooldown and energy availability are explicitly not considered for lead candidates; actual shots still depend on them. Disabled mounts do not contribute or fire. The lead is hidden when there is no valid candidate. The resource is actually under `crosshairs/` (not the occasionally misspelled `corsshairs/`). The compact HUD shows the name and shield/hull values at the top right while an active target is selected; at the bottom right, a weapon panel toggles the active state of each installed weapon mount.

When a selected object is removed, `TargetManager` clears the selection; the marker is hidden on the next runtime update. A future GUI must update the HUD and list from the same state.

## Extensibility and safety
Enemies, stations, gates and other objects use the same targeting protocol. Class behavior does not belong in GUI widgets. Targets are not automatically attackable; firing and selection are separate actions.

## Current runtime: independent weapon and target systems
`TargetManager` manages unique world instances and exactly one explicit target ID. The interaction adapter projects the click through the active Panda3D camera lens and selects the nearest interactive collision sphere; empty space clears the selection. The weapon system does not read this state.

The player's weapon crosshair uses `crosshair-162.png`, follows the current mouse position and uses the same screen coordinate as the camera ray. Its presentation is independent of reloading and firing permission; a visible crosshair does not confirm that a weapon is ready to fire. The OS pointer remains absolute, unbounded and hidden; there is no additional joystick crosshair. The runtime determines the entry point along the camera ray of the nearest active, interactive registered collision-sphere target. If the ray hits no target, the aim point remains stable at 1000 m along the ray.

Holding the right mouse button sends a fire request to each active mounted weapon. Each weapon calculates its flight direction from its transformed muzzle to the shared world aim point; offset muzzles therefore converge instead of producing parallel mouse rays. Each weapon checks cooldown, energy, firing cone and own-ship obstruction against this actual direction. Selection does not start firing, steer projectiles or bind them to a target. On focus loss, held inputs are cleared and new fire requests are blocked. The weapon panel intercepts left and right mouse input within its bounds so HUD actions do not trigger target selection, flight controls or firing.

Each mounted weapon uses the anchor transform and the module-local `muzzle_offset`. `firing_cone_angle` is the maximum permitted angle (half-angle) between the weapon axis and the individual direction from the muzzle to the world aim point. Cooldowns apply per anchor for `1 / fire_rate` seconds. A request outside the cone or blocked by own-ship geometry rejects only that weapon's shot.

Before spawning, the individual muzzle-to-aim-point segment is checked against the transformed triangle meshes of the hull and mounted modules. An AABB pre-check and a BVH created during scene construction limit candidates; the final test remains a two-sided triangle ray test. The firing ship is not ignored wholesale. Projectiles move at configured speed and `dt` along their muzzle-to-aim direction fixed at launch, end at the first interactive sphere hit, maximum range or expiry of their lifetime, and produce exactly one damage event. `DamageSystem` consumes shields first, then hull. Test-world values are test data, not balance values.

Projectiles ignore their owner instance during hit checks. Their once-calculated direction remains unchanged after launch. The runtime renders a glowing core with a short trail; visual nodes are reused from a pool limited to 128 entries. The crosshair and aim point do not determine hits or damage: collision, range, lifetime and a confirmed damage event remain authoritative.

The renderer-independent components are in `game/target_system.py`, `game/interaction.py`, `game/weapons.py` and `game/damage.py`; `game/runtime.py` adapts camera rays, aim-point intersection, mount NodePaths, the crosshair and projectile visuals.

## Approved target behavior: main weapons and rockets
The rules below define the broader approved target behavior. P17's renderer-independent calculation, the P18 stationary-asteroid runtime provider and per-mount active controls are implemented; moving-target providers, rockets and guided missiles remain future work.

### Main weapons
Front weapons and turrets use one shared HUD lead point for the currently selected valid target. The renderer-independent intercept calculation is implemented in `game/targeting.py`. Current player runtime integration supplies only selected stationary asteroid snapshots; no moving-target velocity provider or NPC consumer exists. NPC intent, target priority, reaction time and deliberate inaccuracy remain separate from shared hit and projectile rules.

Compute a candidate intercept position per installed mount using target position and velocity, muzzle position and orientation, projectile parameters, and the launch-time world velocity of the shooter. Projectiles inherit the ship's world velocity at launch and then keep their fixed trajectory. This is the approved future motion model; current projectiles use configured speed in a fixed world direction and do not inherit ship motion.

Only active main weapon mounts contribute; cooldown and energy availability are deliberately not lead-eligibility conditions. Exclude a mount if its target direction is invalid or outside its firing cone, the shot path is blocked by the firing ship, range or projectile lifetime is insufficient, or it has no valid intercept solution. Apply mount-specific firing geometry and projectile parameters before combining candidates. The shared point is the arithmetic mean of the remaining **world-space intercept positions**, never a mean of projectile speeds. If no eligible active mount remains, hide/mark the main-weapon lead as unavailable; do not display a stale valid point. If user-visible presentation must distinguish unavailable from hidden, that is HUD design, not a fabricated aim solution.

The HUD exposes manual enable/disable controls for installed main weapon mounts in the lower-right panel. Right mouse requests firing from active front weapons and turrets; actual firing still requires cooldown completion, enough energy, valid cone and unobstructed own-ship geometry. Projectile collision, range/lifetime and confirmed damage remain authoritative. The panel currently controls active state but does not display cooldown or energy readiness.

The shared point is a lead aid, not auto-aim. The player manually moves the screen-wide mouse cursor onto the displayed point. Do not move the cursor, rotate the ship automatically toward the point, or silently redirect a shot to the selected target. A shot follows the actual cursor/fire ray and mount rules. Its hit remains dependent on movement, projectile parameters, weapon alignment and collision.

An arithmetic mean is the approved initial combination. It may be a compromise point rather than an exact intercept for each weapon. If representative test cases show it is unusable for substantially different weapons, propose an alternative candidate-combination rule in a separate change proposal; do not silently replace the required shared visible point.

### Unguided rockets
Unguided rockets do not home after launch and do not change their direction to follow target motion. They use the shared target selection and a distinct rocket lead calculation/crosshair, shown only if at least one suitable enabled unguided-rocket mount is available. Their calculation uses the rocket's own launch and projectile parameters and the approved shooter-velocity model. Space is the default fire key; the binding is configurable.

### Guided missiles
Guided missiles use the same selected target ID but have separate lock-on/acquisition state and steering after launch. Their fire key defaults to `R` and is configurable. The detailed acquisition conditions, lock state/loss, range and post-launch guidance behavior remain open and must be agreed before implementation. The common targeting module may supply reusable target/intercept data where useful; it does not replace missile-specific guidance.

The existing project configuration is `userconfig.json` with `game/user_config.py`; no independent `keyconfig` exists. The proposed key bindings should extend the established configuration unless a separate key-configuration boundary is explicitly approved.

### Invalid and unsupported solutions
Only a mathematically valid candidate may enter the main-weapon mean or be shown as a valid unguided-rocket lead. No active, geometry-compatible mount or no valid candidate means no valid point for that weapon group. Cooldown and energy do not hide the lead; they continue to gate spawning a shot. Mathematical intercept does not guarantee a collision: projectile world motion, flight controls, finite collision shapes, occlusion, range, lifetime and timing remain decisive. Guided-missile lock/steering is separate from this unguided solution.

### P17 renderer-independent calculation contract
`game/targeting.py` implements the calculation without Panda3D, scene nodes, widgets or input polling. Callers provide immutable snapshots using finite world-space 3D tuples in meters and meters/second:

- `TargetMotionSnapshot(target_id, position, velocity)` supplies one target's current position and velocity.
- `ShooterLaunchState(world_velocity)` supplies the firing ship's world velocity at launch.
- `MountInterceptInput` supplies a unique mount ID, world muzzle position, forward axis, projectile speed, maximum range, lifetime and firing-cone half-angle. Its `active`, `enabled`, `ready` and `blocked` booleans are the caller's authoritative candidate facts; all must permit firing.

`WeaponSystem` keeps cooldowns private. Actual fire requests use its active/cooldown/energy checks and the mount-specific cone/obstruction check. Runtime lead candidates use the same geometry/obstruction check without cooldown or energy readiness; active state is supplied from the HUD-controlled runtime mount state. Runtime supplies verified motion only for explicitly stationary asteroids; it does not assume velocities for other categories.

For muzzle position `m`, target position `p`, target velocity `v_t`, shooter launch velocity `v_s`, configured muzzle-relative launch speed `s`, and positive flight time `t`, the solver finds roots of `|p - m + (v_t - v_s)t| = st`. The launch direction is the normalized relative displacement at that time; projectile world velocity is `v_s + s * direction`. The earliest positive real solution is used. The returned intercept is the target's world position `p + v_t t`, not a velocity or displacement average. Configured lifetime bounds `t`; maximum range bounds travel along the resulting world-velocity vector. Degenerate/non-finite inputs, no positive real root, out-of-cone aim, blocked/ineligible mounts, and solutions beyond either bound return no candidate.

`calculate_mount_intercept` returns an `InterceptSolution` or `None`. `calculate_shared_lead` applies it per supplied mount and returns `SharedLead`, whose position is the component-wise arithmetic mean of only valid world intercept positions and whose count reports contributors; an empty candidate set returns `None`. Runtime activates this calculation for its verified stationary asteroid snapshots and passes valid world intercepts to the lead sprite. An unguided rocket can use the same per-mount calculation with its own launch parameters, but rocket firing and guidance are not implemented.

## Future implementation boundary
The full-screen cursor contract is specified in [Flight Controls and Camera](flight-controls-and-camera.md). Main-weapon and rocket lead are presentation of renderer-independent calculation results; they do not own target selection, ship rotation, cursor movement or damage. Active mount state is shared between the HUD, firing and lead selection, while cooldown and energy gate firing only. Rocket integration remains unimplemented.

## Acceptance criteria
- Clicking an interactive test object selects its unique instance ID; asset ID and instance ID remain separate.
- 3D click selection and firing are independent; selection does not aim projectiles.
- Noninteractive objects are not selected; a click on empty space clears the selection.
- The player's own ship is not targetable and cannot be selected/locked directly or by ray; its sphere does not block a valid target behind it. `interactive` and fire/hit rules remain independent of this.
- For overlapping hits, the nearest interactive target wins.
- A click with at most 4 pixels of mouse movement is evaluated; a drag remains flight control.
- Player position, scene node and damage state agree with the registered runtime object; scale cubes are not registered.
- Destruction removes the target and damage state; a destroyed player ship stops accepting input and is hidden from the scene.
- Automated checks: `python -B -m unittest discover -s tests -v` and `python -B main.py --validate`. Visible mouse, focus and projectile checks require a desktop run.
- Object-list and filter acceptance criteria apply only after the corresponding GUI work packages are implemented. The current compact HUD prototype shows the selected target's status; acceptance criteria for the full HUD continue to apply only after completion of that GUI work package.
