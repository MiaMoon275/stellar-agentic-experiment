# Ship and Module System

## Game asset definitions
Versionierte Spielasset-Definitionen liegen getrennt von Modellen und technischen Modelldaten:

| Asset-ID | Definition | Vorhandene Ressourcen |
|---|---|---|
| `interceptor_mk1` | `assets/ships/interceptor_mk1/ship.json` | Hull-OBJ/PNG und `models/ships/Interceptor-Mk1/Interceptor-Mk1.anchors.json` |
| `blaster_mk1` | `assets/ships/modules/blaster_mk1/module.json` | OBJ/PNG und `Blaster-Mk1.module.json` |
| `sentinel_mk1` | `assets/ships/modules/sentinel_mk1/module.json` | OBJ/PNG und `Sentinel-Mk1.module.json` |
| `booster_mk1` | `assets/ships/modules/booster_mk1/module.json` | OBJ/PNG und `Booster-Mk1.module.json` |

Das Schema v1 verlangt `id`, `name`, `asset_type`, Integer `schema_version`, `model`, nichtleere `textures`- und `materials`-Objekte sowie `configs`. Schiffe ergänzen `anchors` und `modules` (Zuordnungen aus `anchor_id`/`module_id`); Module ergänzen `module_type` und `mount_metadata`. Modell-, Textur-, Material-, Anker- und Metadatenpfade sind projekt-relativ. `materials.mtl` referenziert die vorhandene MTL-Datei explizit; die OBJ-, MTL-, PNG- sowie `.anchors.json`- und `.module.json`-Dateien wurden nicht verschoben. Die technischen `.module.json`-Dateien behalten ihr vorhandenes `modelweaver.module.v1`-Format und bleiben vom Viewer verwendbar.

`game/asset_loader.py` lädt nach stabiler ID, prüft JSON, Pflicht- und unbekannte Felder, Typ und Schema-Version sowie alle referenzierten Dateien. Absolute Pfade, Traversal außerhalb des Projekts und fehlende Ressourcen werden verständlich abgewiesen. Geladene Definitionen und Konfigurationen sind unveränderlich. `game/ship_assembly.py` validiert anschließend Flugwerte, Anker, Modulkompatibilität und Mount-Geometrie. `game/runtime.py` konsumiert die aufgelösten Model- und Texturpfade; veränderlicher Zustand bleibt in den Runtime-Instanzen.

Die tatsächlich verwendeten Beispiele sind [Interceptor-Schiff](../assets/ships/interceptor_mk1/ship.json), [Blaster](../assets/ships/modules/blaster_mk1/module.json), [Sentinel](../assets/ships/modules/sentinel_mk1/module.json) und [Booster](../assets/ships/modules/booster_mk1/module.json). Waffen-`configs` enthalten `effect.type`, `fire_rate` (positive Schüsse/s), `damage` (positiv), `damage_type` (Text), `projectile_speed`, `range` und `projectile_lifetime` (jeweils positiv), `firing_cone_angle` (0 bis 180 Grad), optional `energy_cost` (nichtnegativ) und optional `muzzle_offset` (endlicher 3D-Vektor). Effektdefinitionen enthalten nur Daten, keinen ausführbaren Code. `fire_rate` und `firing_cone_angle` sind unabhängige Größen. Die vorhandenen Mündungsversätze sind im jeweiligen lokalen Modellkoordinatensystem definiert und anhand der Modellaustritte ausgerichtet.

Die Blaster- und Sentinel-Werte in den JSON-Definitionen sind explizite, vorläufige Prototyp-Tunings aus dem konzeptionellen Schema-Beispiel, keine verifizierte Balance. `firing_cone_angle` bezeichnet den maximalen Winkel zwischen Waffenachse und Schussrichtung (Halbwinkel). `muzzle_offset` ist im lokalen Modellkoordinatensystem angegeben. Die vorhandenen Offsets liegen 4 cm vor den vermessenen `+Y`-Modellspitzen; sie sind keine zusätzlichen globalen Slotkoordinaten. `energy_projectile` ist der derzeit akzeptierte Effekt-Typ. Engine-Configs bleiben leer, solange keine belastbaren moduleigenen Werte vorliegen.

## Existing assets
The repository contains one ship and three module types. Read measurements and orientations from the JSON files; do not duplicate slot data in another configuration.

| Asset | Format and verified metadata |
|---|---|
| `models/ships/Interceptor-Mk1/Interceptor-Mk1.obj` | OBJ hull with matching MTL and PNG files |
| `models/ships/Interceptor-Mk1/Interceptor-Mk1.anchors.json` | `modelweaver.anchors.v1`, meters, forward `+Y`, five anchors |
| `assets/ships/interceptor_mk1/ship.json` | Projekt-relative Hull-, Textur- und Ankerreferenzen, Loadout und Flugtuning (Asset-Schema v1) |
| `models/ships/modules/Blaster-Mk1/Blaster-Mk1.obj` and `.module.json` | `weapon_forward`, class S, `modelweaver.module.v1` |
| `models/ships/modules/Sentinel-Mk1/Sentinel-Mk1.obj` and `.module.json` | `weapon_turret`, class S |
| `models/ships/modules/Booster-Mk1/Booster-Mk1.obj` and `.module.json` | `engine`, class M |

Each model group also has an MTL reference to its PNG texture. JSON metadata includes pivot, forward, up, mount face and envelope; the Sentinel additionally specifies `swept_radius`.

## Required starting loadout
The player ship starts with all five anchors occupied:

| Anchor | Module |
|---|---|
| `weapon_forward_01_S` | `Blaster-Mk1` |
| `weapon_forward_02_S` | `Blaster-Mk1` |
| `weapon_turret_01_S` | `Sentinel-Mk1` |
| `engine_01_M` | `Booster-Mk1` |
| `engine_02_M` | `Booster-Mk1` |

This mapping follows the existing type/class pairs and requires no new slot data. Give each module instance a unique anchor ID even when multiple instances share one model file.

Each ship has a `ship.json` in `assets/ships/<id>/`, separate from model files. Keep model, texture and anchor paths project-relative; the definition selects the hull texture explicitly. Normal/travel speed, acceleration/deceleration, emergency-stop time and RCS response are stored in `configs.flight`, not global runtime constants. Asset-based damageable ships define `configs.damage.maximum_shield` and `maximum_hull`; these initialize each runtime instance and are never written back to the shared asset.

## Assembly and coordinates
1. Load and validate anchor/module JSON schemas, types, numeric values and vector dimensions.
2. Load each OBJ and referenced texture; report errors with the full resource context.
3. Parent the hull under a shared ship root. Apply geometry centering and anchor-coordinate offsets exactly once.
4. Create a separate child node for each module. Position it at the anchor relative to the model origin; orient module forward/up to anchor forward/up.
5. Keep scale at 1 unless metadata defines another value. All current pivots are `[0,0,0]`; do not add an unverified pivot offset.
6. Register each instance by anchor ID. An anchor may have at most one module.

The viewer already uses Panda3D `lookAt` for forward/up orientation. Runtime assembly must account for the shared parent's coordinate space and verify local versus world orientation with a visible axis reference.

## Renderer reference and limits
The viewer parses `v`, `vt` and `f`, triangulates polygons, generates smoothed normals with a 50-degree crease rule and projects missing UVs. It looks up `map_Kd` in MTL, but does not implement full MTL semantics. See [Test World and Rendering](test-world-and-rendering.md) for loading-pipeline constraints.

## Validation
- Anchor and module schemas must be recognized; required fields and vectors must be finite and correctly dimensioned.
- Module type/class must match the anchor. Validate mount face, orientation, clearance and envelope using the viewer's rule or an equivalent regression test.
- Missing OBJ/MTL/texture files and invalid anchors must produce actionable errors. A placeholder must not be reported as a successfully loaded original.
- Verify all five slot positions and orientations with debug axes. Module positions must be within 0.01 m and orientations within 1 degree of expected transforms.
- After repeated scene construction, exactly five module child nodes and five distinct occupied anchor IDs remain; there is one instance per anchor.
- Visible modules must map to the correct asset paths; duplicate geometry or duplicate registration is an error.

Runtime equipment swapping is not required. If requested later, extend compatibility validation as a deliberate assembly action.
