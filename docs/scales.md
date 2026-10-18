# Scale Guide

This is the game's single source of truth for object dimensions, size classes, collision/equipment envelopes, openings, and clearances. The separate 3D Designer project maintains its own scale definitions; game-side behavior and acceptance use the values in this guide. Do not infer or invent a final size when a required game input is unspecified; record it as unresolved.

## Units and Measurement

- Lengths use Model Units (ME), where `1 ME = 1 m`.
- Ship envelope dimensions are depth (Y) × width (X) × height (Z), centered on the origin.
- Unless a table says otherwise, dimensions are axis-aligned and listed in the order stated in the column heading.

## Ship Size Classes

Ships establish the project's scale reference. Each envelope is the authoritative maximum game collision/clearance envelope, not a required visible hull size; the rendered hull may be smaller. The standard configuration includes its fixed hull, specified equipment, and full motion range of moving parts. Transient beams and other effects are excluded.

| Class | Maximum envelope (depth Y × width X × height Z) | Centered coordinate bounds (Y, X, Z) |
|---|---:|---|
| S | `8 × 7 × 3 ME` | `Y=-4..+4`, `X=-3.5..+3.5`, `Z=-1.5..+1.5` |
| M | `13 × 12 × 6 ME` | `Y=-6.5..+6.5`, `X=-6..+6`, `Z=-3..+3` |
| L | `42 × 14 × 14 ME` | `Y=-21..+21`, `X=-7..+7`, `Z=-7..+7` |

The standard ship configuration MUST fit its envelope. If a declared equipment combination exceeds the envelope, report its overall dimensions as a special size and provide a suitably sized bay. Class S and M ships fit a standard bay; class L and oversized configurations need appropriately sized bays.

## Asset Size Classes

| Asset type | Available sizes | Dimension rule |
|---|---|---|
| Spaceship | S, M, L | Use the class maximum envelope above; the actual hull may be smaller. |
| Asteroid | S, M, L | Reference dimensions (depth Y × width X × height Z): S `2 × 2 × 3 ME`, M `6 × 6 × 8 ME`, L `20 × 20 × 24 ME`. |
| Station | S, M | Size follows function and docking bays. S stations have S bays only; M stations may have S and M bays. |
| Forward weapon module | S | Fits an S ship slot exactly. |
| Module slots | S, M, L | Sized for the matching module class. |
| Turret module | S, M, L | Fits the matching ship slot exactly. |
| Rocket launcher module | S, M, L | Fits the matching ship slot exactly. |
| Engine module | S, M, L | Fits the matching ship slot exactly. |
| Stargate | M | Has an interior opening for travel between two star systems; opening size is specified below. |
| Highway Gate | M, dimensions parametric | A visible, reusable portal structure with a circular, passable opening; use the collision-envelope rule below. |

Stations, planets, and large structures have no fixed minimum size; their dimensions are determined by game function and scene requirements.

## Equipment Envelopes and Mounts

Turrets, rocket launchers, and engines use classes S, M, and L. Forward weapons are class S only. A class defines its connection geometry and maximum module clearance, not gameplay strength. An anchor accepts exactly its declared class unless an explicitly standardized adapter is defined.

Connection surfaces and module envelopes are fixed technical dimensions, not percentages of the carrier hull.

| Class | Connection surface (X × Z) for launcher/engine; (X × Y) for turret | Max. forward-weapon envelope (X × Y × Z) | Max. rocket-launcher envelope before mounting surface (X × Y × Z) | Max. turret envelope above pivot (X × Y × Z) | Max. engine envelope behind mounting surface (X × Y × Z) |
|---|---:|---:|---:|---:|---:|
| S | `0.5 × 0.5 ME` | `0.8 × 1.6 × 0.7 ME` | `0.8 × 1.8 × 0.8 ME` | `1.0 × 1.0 × 0.8 ME` | `1.0 × 1.4 × 1.0 ME` |
| M | `0.8 × 0.8 ME` | Not available (S only) | `1.3 × 2.8 × 1.3 ME` | `1.6 × 1.6 × 1.3 ME` | `1.6 × 2.2 × 1.5 ME` |
| L | `1.2 × 1.2 ME` | Not available (S only) | `2.0 × 4.3 × 2.0 ME` | `2.4 × 2.4 × 2.0 ME` | `2.4 × 3.2 × 2.2 ME` |

Connection surfaces are centered on their anchors. Module envelopes are the maximum permitted axis-aligned volumes in module coordinates. Forward weapons and rocket launchers extend along `+Y`, engines along `-Y`, and turrets above their `+Z` pivot. Allow clearance outside the envelope for mounting access and moving parts. Module spacing includes at least `0.1 ME` of structural clearance. These are nominal project standards and MUST be followed exactly.

## Bays and Berths

- A standard bay provides at least `16 ME` clear width (X), `7.5 ME` clear height (Z), and `18 ME` clear depth (Y). It fits the maximum M-class envelope with at least `2 ME` width clearance on each side, `0.75 ME` height clearance, and `2.5 ME` depth clearance on each side when centered. Align ship local Y with bay depth and `+Z` with the ceiling. Frames, rails, lights, and clamps remain outside the clear space.
- Open berths fit the target class envelope with at least `1 ME` clearance from every fixed station structure. Declare clear dimensions and clearances for class L ships and other oversized configurations.

## Stargate Opening

The stargate opening diameter is five times the maximum overall dimension of an M-class ship. The maximum overall dimension is the largest axis-aligned extent of the M ship envelope. Unless an approved brief specifies a different M-class maximum, use `13 ME`, yielding a default clear opening diameter of `65 ME`. This is the clear opening, not the outer structure; add supporting structure outside it.

## Highway Gate

A Highway Gate is a reusable, visible portal structure, not merely an invisible route marker. It must read as a constructed gate around a circular, clear passage. Its silhouette and opening must be legible, and the opening must be physically passable.

### Orientation and Origin

- Work in meters and use the project's Z-up world convention.
- Local `+Y` is the gate's forward direction and points along the highway route.
- The complete gate structure MUST have a total depth of no more than `3 ME` along local Y, measured from its foremost to its rearmost point.
- The circular opening lies perpendicular to local `+Y`. Its center is at the model origin. If a non-origin passage center is required, the game asset schema must define how that point is represented; do not assume the ship mount-anchor format applies to highway gates.
- The route passes through the opening center. Map rotation aligns the gate's local forward axis with the route.

### Passage Clearance

The opening must pass three maximum-size Medium ships side by side. Use the class maximum envelope in the Ship Size Classes table as the game's collision envelope, not the smaller visible model bounds. Let `D_M` be its transverse width and `S` the minimum clearance between ship envelopes and between an outer ship and the opening edge. Set the clearance dynamically to one quarter of the Medium width, `S = D_M / 4`:

$$
passage\_radius \geq 1.5D_M + 2S = 2D_M
$$

This accounts for three ship widths and four clearances (two between ships and two to the opening edge); equivalently, the clear opening diameter is at least `4 * D_M`. With the current Medium width of `12 ME`, this gives a minimum radius of `24 ME` and diameter of `48 ME`. Derive the requirement from the class width rather than hardcoding these current values, so it scales if ship dimensions change. The opening's actual inner radius must be at least `passage_radius`. No struts, plates, or decoration may intrude into this required passage volume, and this usable width must remain clear along the route through the gate.

`passage_radius` describes physical passage space. `capture_radius` only describes how close a ship must get to the route to enter it. Neither value is the route's curve radius; these are independent concepts. Highway Gate and Jumpgate model metadata stores a positive top-level `passage_radius` in its `modelweaver.anchors.v1` file. Gate asset `configs.passage_radius` and `configs.capture_radius` are optional independent overrides; each defaults to the model metadata's `passage_radius` when omitted. The resolved usable `passage_radius` must not exceed the metadata value. Loader validation checks metadata and numbers, not mesh geometry; actual opening clearance is assessed separately during model/render acceptance.

The current Medium collision-envelope width is defined by the class maximum envelope above; the clearance is derived as `S = D_M / 4`. Keep the geometry and opening parameterized from these scale values rather than baking in a fixed radius.

